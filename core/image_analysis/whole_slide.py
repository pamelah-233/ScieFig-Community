"""Shared slide coordinates and bounded, read-only OpenSlide access."""
from math import ceil, floor, isfinite, log10
from base64 import b64decode, b64encode
from concurrent.futures import CancelledError
from io import BufferedWriter, BytesIO
import json
from mmap import ACCESS_READ, mmap
from pathlib import Path
from shutil import copyfileobj
from struct import Struct
from tempfile import NamedTemporaryFile, TemporaryFile
from threading import Lock

import numpy as np
from PIL import Image, ImageCms, PngImagePlugin

from core.utils.image_formats import mirax_has_slide_data


MAX_REGION_PIXELS = 32_000_000
REFERENCE_FIELD_NUMBER = 22
REFERENCE_CROP_MAGNIFICATION = 4
SLIDE_PIXEL_SIZE_TAGS = ('ScieFig.PixelSizeX_um', 'ScieFig.PixelSizeY_um')
NEUTRAL_SLIDE_TONE = ((0, 0, 0),) * 3
NEUTRAL_WHITE = (1.,) * 3
SCALE_OVERLAY_TAG = 'ScieFig.ScaleBar'
_CROP_PREVIEW_TAG = 'ScieFig.CropPreview'
_PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
_PNG_CHUNK_HEADER = Struct('>I4s')
_FLUORESCENCE_PREVIEW_LUT = [round(255 * (value / 255) ** 0.38) for value in range(256)] * 3


class _CropPngWriter(BufferedWriter):
    def __init__(self, stream, progress, cancel):
        super().__init__(stream)
        self.progress = progress
        self.cancel = cancel
        self.bytes_written = 0
        self.last_reported = 0

    def write(self, data):
        _check_crop_cancelled(self.cancel)
        written = super().write(data)
        self.bytes_written += written
        if self.progress is not None and self.bytes_written - self.last_reported >= 4 * 1024**2:
            self.last_reported = self.bytes_written
            self.progress('encoding', self.bytes_written)
        return written


def _check_crop_cancelled(cancel):
    if cancel is not None and cancel.is_set():
        raise CancelledError()


def _save_crop_png(image, destination, options, progress, cancel):
    _check_crop_cancelled(cancel)
    if progress is None and cancel is None:
        image.save(destination, format='PNG', **options)
        return
    if progress is not None:
        progress('encoding', 0)
    with _CropPngWriter(destination.open('wb', buffering=0), progress, cancel) as output:
        image.save(output, format='PNG', **options)
    if progress is not None:
        progress('encoding', output.bytes_written)


def _number(properties, name):
    try:
        value = float(properties.get(name, ''))
    except (TypeError, ValueError):
        return None
    return value if isfinite(value) and value > 0 else None


def apply_slide_tone(image, tone, *, fluorescence=False, white=NEUTRAL_WHITE):
    if tone == NEUTRAL_SLIDE_TONE and white == NEUTRAL_WHITE:
        return image
    lut = []
    for (brightness, contrast, black_point), white_gain in zip(tone, white):
        gain = 2 ** (brightness / 50) * white_gain
        slope = 2 ** (contrast / 50)
        for value in range(256):
            if value <= black_point:
                lut.append(0)
                continue
            level = (value - black_point) * 255 / (255 - black_point)
            if fluorescence:
                level = 255 * (level / 255) ** (1 / slope)
            else:
                level = (level - 127.5) * slope + 127.5
            level *= gain
            lut.append(max(0, min(255, round(level))))
    if image.mode == 'RGBA':
        lut.extend(range(256))
    return image.point(lut)


def crop_bounds(start, end, width, height, preset):
    """Convert a pointer gesture to a bounded, integer level-zero crop."""
    x, y = (max(0., min(float(limit), coord)) for coord, limit in zip(start, (width, height)))
    x1, y1 = (max(0., min(float(limit), coord)) for coord, limit in zip(end, (width, height)))
    if not preset:
        if x == x1 or y == y1:
            return None
        left, top = floor(min(x, x1)), floor(min(y, y1))
        return left, top, ceil(max(x, x1)) - left, ceil(max(y, y1)) - top
    kind, w, h = preset
    if kind == 'pixels':
        if w > width or h > height:
            return None
        return min(max(0, round(x1 - w / 2)), width - w), min(max(0, round(y1 - h / 2)), height - h), w, h
    x, y = round(x), round(y)
    capacity_x = width - x if x1 >= x else x
    capacity_y = height - y if y1 >= y else y
    units = min(floor(max(abs(x1 - x) / w, abs(y1 - y) / h)), capacity_x // w, capacity_y // h)
    if units <= 0:
        return None
    w, h = units * w, units * h
    return x if x1 >= x else x - w, y if y1 >= y else y - h, w, h


def crop_scale_parameters(width, height, mpp):
    if not mpp:
        return {'visible': False}
    large = width * height > MAX_REGION_PIXELS
    target = min(1000. if large else 100., width * mpp / 4)
    power = 10 ** floor(log10(target))
    length = max(unit * power for unit in (.5, 1, 2, 5) if unit * power <= target)
    state = {'visible': True, 'length_um': length, 'um_per_px': mpp,
             'center_x_px': .93 * width - length / mpp / 2, 'line_y_px': .90 * height}
    if large:
        state.update(font_size_px=min(1000, max(18, round(width * .018))),
                     line_thickness_px=min(100, max(4, round(width * .0035))))
    return state


def write_crop_overlay(source, save_to, overlay):
    """Serialize an editable scale bar alongside the untouched image pixels."""
    destination = Path(save_to)
    key = SCALE_OVERLAY_TAG.encode('ascii') + b'\x00'
    text = key + json.dumps(overlay, allow_nan=False).encode('ascii')
    with NamedTemporaryFile(dir=destination.parent, suffix='.png', delete=False) as temporary:
        staged = Path(temporary.name)
    try:
        with Path(source).open('rb') as png, staged.open('wb') as output:
            if png.read(len(_PNG_SIGNATURE)) != _PNG_SIGNATURE:
                raise ValueError('Expected a PNG crop')
            output.write(_PNG_SIGNATURE)
            while header := png.read(_PNG_CHUNK_HEADER.size):
                length, kind = _PNG_CHUNK_HEADER.unpack(header)
                if kind == b'IDAT':
                    PngImagePlugin.putchunk(output, b'tEXt', text)
                    output.write(header)
                    copyfileobj(png, output, length=1024 * 1024)
                    break
                if kind == b'tEXt' and length >= len(key):
                    if png.read(len(key)) == key:
                        png.seek(length - len(key) + 4, 1)
                        continue
                    png.seek(-len(key), 1)
                output.write(header)
                remaining = length + 4
                while remaining:
                    chunk = png.read(min(remaining, 1024 * 1024))
                    if not chunk:
                        raise ValueError('Incomplete PNG crop')
                    output.write(chunk)
                    remaining -= len(chunk)
            else:
                raise ValueError('Missing PNG image data')
        staged.replace(destination)
    finally:
        staged.unlink(missing_ok=True)


def read_crop_overlay(info):
    try:
        values = json.loads(info.get(SCALE_OVERLAY_TAG, 'null'))
    except (TypeError, ValueError):
        return None
    if not isinstance(values, dict):
        return None
    result = {}
    for key in ('length_um', 'line_thickness_px', 'font_size_px', 'center_x_px', 'line_y_px'):
        value = values.get(key)
        if type(value) in (int, float) and isfinite(value) and 0 <= value <= 100_000:
            if value or key in ('center_x_px', 'line_y_px'):
                result[key] = value
    for key in ('line_color', 'text_color', 'font_family'):
        if isinstance(values.get(key), str) and len(values[key]) <= 128:
            result[key] = values[key]
    for key in ('visible', 'bold', 'italic'):
        if isinstance(values.get(key), bool):
            result[key] = values[key]
    if values.get('text_position') in ('above', 'below'):
        result['text_position'] = values['text_position']
    return result


def _mirax_filter_channels(properties):
    """OpenSlide exposes FilterLevel_0, with MIRAX's BGR storage order."""
    hierarchy = 'mirax.HIERARCHICAL.'
    prefix = next((key.removesuffix('NAME') for key, value in properties.items()
                   if key.startswith(hierarchy + 'HIER_') and key.endswith('_NAME')
                   and value.casefold() == 'slide filter level'), '')
    if not prefix:
        return (), ()
    channels, unavailable = [], []
    count = min(len(properties), int(_number(properties, prefix + 'COUNT') or 0))
    for number in range(count):
        section = properties.get(f'{prefix}VAL_{number}_SECTION', '')
        base = f'mirax.{section}.'
        name = properties.get(base + 'FILTER_NAME') or f'#{number + 1}'
        storage = properties.get(base + 'STORING_CHANNEL_NUMBER')
        if properties.get(base + 'DATA_IN_THIS_FILTER_LEVEL') == 'FilterLevel_0' and storage in {'0', '1', '2'}:
            channels.append((name, 2 - int(storage)))
        else:
            unavailable.append(name)
    bands = [band for _, band in channels]
    available = []
    for name, band in channels:
        if bands.count(band) == 1:
            available.append((name, band))
        else:
            unavailable.append(name)
    return tuple(available), tuple(unavailable)


def slide_crop_calibration(info):
    return {key: value for tag, key in zip(SLIDE_PIXEL_SIZE_TAGS, ('pixel_size_x_um', 'pixel_size_y_um'))
            if (value := _number(info, tag)) is not None}


def read_large_crop_preview(path):
    """Read the embedded display image without decoding the native PNG pixels."""
    with Image.open(path, formats=['PNG']) as crop:
        encoded = crop.info.get(_CROP_PREVIEW_TAG)
        if not encoded:
            return None
        metadata = slide_crop_calibration(crop.info)
        overlay = read_crop_overlay(crop.info)
        if overlay is not None:
            metadata['browser_scale_overlay'] = overlay
        with Image.open(BytesIO(b64decode(encoded)), formats=['JPEG']) as preview:
            return preview.convert('RGB'), crop.size, metadata


class WholeSlide:
    def __init__(self, path):
        self.path = Path(path)
        if self.path.suffix.lower() == '.mrxs' and not mirax_has_slide_data(self.path):
            raise ValueError('viewer_slide_missing_mirax')
        try:
            import openslide
        except (ImportError, OSError) as exc:
            raise ValueError('viewer_slide_decoder_missing') from exc

        self._lock = Lock()
        self._slide = openslide.OpenSlide(self.path)
        self.width, self.height = self._slide.dimensions
        self.downsamples = self._slide.level_downsamples
        properties = self._slide.properties
        self.mpp_x = _number(properties, openslide.PROPERTY_NAME_MPP_X)
        self.mpp_y = _number(properties, openslide.PROPERTY_NAME_MPP_Y)
        self.objective = _number(properties, openslide.PROPERTY_NAME_OBJECTIVE_POWER)
        self.fluorescence = 'FLUORESCENCE' in properties.get('mirax.GENERAL.SLIDE_TYPE', '').upper()
        self.filter_channels, self.unavailable_channels = _mirax_filter_channels(properties) if self.fluorescence else ((), ())
        raw_background = properties.get(openslide.PROPERTY_NAME_BACKGROUND_COLOR, 'ffffff')
        self.background = '#000000' if self.fluorescence else '#' + raw_background
        self.bounds = (0, 0, self.width, self.height)
        try:
            left, top, width, height = (int(properties[f'openslide.bounds-{key}']) for key in ('x', 'y', 'width', 'height'))
            right, bottom = min(left + width, self.width), min(top + height, self.height)
            left, top = max(left, 0), max(top, 0)
            if right > left and bottom > top:
                self.bounds = (left, top, right - left, bottom - top)
        except (KeyError, ValueError):
            pass
        self._display_transform = None
        if self._slide.color_profile is not None:
            self._display_transform = ImageCms.buildTransform(
                self._slide.color_profile, ImageCms.createProfile('sRGB'), 'RGBA', 'RGBA',
            )

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self._slide.close()

    @property
    def crop_pixel_limit(self):
        x = self.mpp_x or self.mpp_y
        y = self.mpp_y or self.mpp_x
        if x is None:
            return MAX_REGION_PIXELS
        field_um = 1000 * REFERENCE_FIELD_NUMBER / REFERENCE_CROP_MAGNIFICATION
        return max(MAX_REGION_PIXELS, ceil(field_um / x) * ceil(field_um / y))

    def _composite(self, image):
        if self._display_transform is not None:
            ImageCms.applyTransform(image, self._display_transform, inPlace=True)
        background = Image.new('RGB', image.size, self.background)
        background.paste(image, mask=image.getchannel('A'))
        return background.point(_FLUORESCENCE_PREVIEW_LUT) if self.fluorescence else background

    def thumbnail(self, width=960, height=960):
        scale = max(self.width / width, self.height / height, 1.0)
        with self._lock:
            level = self._slide.get_best_level_for_downsample(scale)
            level_size = self._slide.level_dimensions[level]
            if level_size[0] * level_size[1] > MAX_REGION_PIXELS:
                level = self._slide.level_count - 1
                level_size = self._slide.level_dimensions[level]
            if level_size[0] * level_size[1] > MAX_REGION_PIXELS:
                raise ValueError('viewer_slide_pyramid_large')
            preview = self._composite(self._slide.read_region((0, 0), level, level_size))
        preview.thumbnail((width, height), Image.Resampling.LANCZOS)
        return preview

    def viewport_request(self, bounds, downsample):
        left, top, width, height = bounds
        level = self._slide.get_best_level_for_downsample(downsample)
        while level < len(self.downsamples):
            scale = self.downsamples[level]
            columns, rows = ceil(width / scale), ceil(height / scale)
            if columns * rows <= MAX_REGION_PIXELS:
                return left, top, level, columns, rows
            level += 1
        return None

    def display_region(self, request):
        return self.display_frames(request)[0]

    def sample_white(self, x, y):
        from core.plotting.histology_display import sample_white_balance

        left, top = max(0, x - 15), max(0, y - 15)
        width, height = min(31, self.width - left), min(31, self.height - top)
        with self._lock:
            raw = np.asarray(self._slide.read_region((left, top), 0, (width, height)))
        pixels = raw[..., :3][raw[..., 3] == 255]
        try:
            if len(pixels) < 4:
                raise ValueError
            return tuple(sample_white_balance(pixels.reshape(-1, 1, 3))['gains'])
        except ValueError as exc:
            raise ValueError('viewer_slide_white_invalid') from exc

    def display_frames(self, request, tone=NEUTRAL_SLIDE_TONE, white=NEUTRAL_WHITE):
        left, top, level, width, height = request
        with self._lock:
            image = self._slide.read_region((left, top), level, (width, height))
            adjusted = None if tone == NEUTRAL_SLIDE_TONE and white == NEUTRAL_WHITE else self._composite(
                apply_slide_tone(image, tone, fluorescence=self.fluorescence, white=white)
            )
            return self._composite(image), adjusted

    def export_region(self, bounds, destination, *, tone=NEUTRAL_SLIDE_TONE, white=NEUTRAL_WHITE, progress=None,
                      cancel=None):
        _check_crop_cancelled(cancel)
        left, top, width, height = bounds
        if (width <= 0 or height <= 0 or width * height > self.crop_pixel_limit or left < 0 or top < 0
                or left + width > self.width or top + height > self.height):
            raise ValueError('viewer_slide_roi_large')
        metadata = PngImagePlugin.PngInfo()
        for field, value in zip(SLIDE_PIXEL_SIZE_TAGS, (self.mpp_x, self.mpp_y)):
            if value is not None:
                metadata.add_text(field, str(value))
        options = {'pnginfo': metadata}
        if self.mpp_x and self.mpp_y:
            options['dpi'] = (25400 / self.mpp_x, 25400 / self.mpp_y)
        destination = Path(destination)
        with NamedTemporaryFile(dir=destination.parent, suffix='.png', delete=False) as temporary:
            staged = Path(temporary.name)
        try:
            if width * height > MAX_REGION_PIXELS:
                self._export_large_region(bounds, staged, tone, white, options, progress, cancel)
            else:
                if progress is not None:
                    progress('reading', None)
                with self._lock:
                    image = self._slide.read_region((left, top), 0, (width, height))
                options['icc_profile'] = image.info.get('icc_profile')
                image = apply_slide_tone(image, tone, fluorescence=self.fluorescence, white=white)
                _save_crop_png(image, staged, options, progress, cancel)
            _check_crop_cancelled(cancel)
            staged.replace(destination)
        finally:
            staged.unlink(missing_ok=True)

    def _export_large_region(self, bounds, destination, tone, white, options, progress, cancel):
        left, top, width, height = bounds
        factor = min(1, 2048 / max(width, height))
        preview_width, preview_height = max(1, round(width * factor)), max(1, round(height * factor))
        preview = np.empty((preview_height, preview_width, 4), dtype=np.uint8)
        sample_x = ((np.arange(preview_width) + .5) * width / preview_width).astype(int)
        sample_y = ((np.arange(preview_height) + .5) * height / preview_height).astype(int)
        strip_height = max(1, 2_000_000 // width)
        percent = 0
        if progress is not None:
            progress('reading', percent)
        with TemporaryFile(dir=destination.parent) as raw:
            for offset in range(0, height, strip_height):
                _check_crop_cancelled(cancel)
                rows = min(strip_height, height - offset)
                with self._lock:
                    strip = self._slide.read_region((left, top + offset), 0, (width, rows))
                if offset == 0:
                    options['icc_profile'] = strip.info.get('icc_profile')
                strip = apply_slide_tone(strip, tone, fluorescence=self.fluorescence, white=white)
                pixels = np.asarray(strip)
                raw.write(memoryview(pixels))
                first, end = sample_y.searchsorted((offset, offset + rows))
                preview[first:end] = pixels[sample_y[first:end, None] - offset, sample_x]
                next_percent = (offset + rows) * 100 // height
                if progress is not None and next_percent != percent:
                    percent = next_percent
                    progress('reading', percent)
            raw.flush()
            with BytesIO() as jpeg:
                self._composite(Image.fromarray(preview)).save(jpeg, format='JPEG', quality=90)
                options['pnginfo'].add_text(_CROP_PREVIEW_TAG, b64encode(jpeg.getvalue()).decode('ascii'))
            with mmap(raw.fileno(), 0, access=ACCESS_READ) as backing:
                image = Image.frombuffer('RGBA', (width, height), backing, 'raw', 'RGBA', 0, 1)
                try:
                    _save_crop_png(image, destination, dict(options, compress_level=3), progress, cancel)
                finally:
                    image.close()
