from concurrent.futures import CancelledError
from threading import Event, Lock
from types import SimpleNamespace

from PIL import Image
import pytest

from core.image_analysis import whole_slide


def _slide(read_region):
    slide = whole_slide.WholeSlide.__new__(whole_slide.WholeSlide)
    slide.width, slide.height = 12, 10
    slide.mpp_x, slide.mpp_y = 0.25, 0.26
    slide.fluorescence = False
    slide.background = '#ffffff'
    slide._display_transform = None
    slide._lock = Lock()
    slide._slide = SimpleNamespace(read_region=read_region)
    return slide


def test_large_crop_preview_and_overlay_keep_original_pixels(tmp_path, monkeypatch):
    monkeypatch.setattr(whole_slide, 'MAX_REGION_PIXELS', 10)
    pixels = Image.frombytes('RGBA', (6, 5), bytes(range(120)))
    slide = _slide(lambda origin, level, size: pixels.crop((0, 0, *size)))
    original = tmp_path / 'crop.png'
    annotated = tmp_path / 'annotated.png'
    updates = []
    slide.export_region((2, 2, 6, 5), original, progress=lambda phase, value: updates.append((phase, value)))
    assert ('reading', 100) in updates
    assert updates[-1] == ('encoding', original.stat().st_size)

    whole_slide.write_crop_overlay(original, annotated, {'visible': True, 'length_um': 25})
    whole_slide.write_crop_overlay(annotated, annotated, {'visible': True, 'length_um': 50})
    preview, native_size, metadata = whole_slide.read_large_crop_preview(annotated)
    assert native_size == preview.size == pixels.size
    assert metadata['pixel_size_x_um'] == slide.mpp_x
    assert metadata['pixel_size_y_um'] == slide.mpp_y
    assert metadata['browser_scale_overlay'] == {'visible': True, 'length_um': 50}
    with Image.open(annotated) as image:
        assert image.tobytes() == pixels.tobytes()


def test_cancelled_crop_keeps_existing_destination(tmp_path):
    cancel = Event()

    def read_region(origin, level, size):
        cancel.set()
        return Image.new('RGBA', size)

    slide = _slide(read_region)
    original = tmp_path / 'crop.png'
    original.write_bytes(b'previous export')
    with pytest.raises(CancelledError):
        slide.export_region((2, 2, 6, 5), original, cancel=cancel)
    assert original.read_bytes() == b'previous export'
    assert list(tmp_path.iterdir()) == [original]
