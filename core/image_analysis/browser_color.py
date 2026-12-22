"""Presentation-only color and focus corrections for single brightfield images."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import cv2
import numpy as np
from PIL import Image, ImageOps

from core.plotting.histology_display import sample_white_balance
from core.utils.image_formats import COMMON_RASTER_SUFFIXES, compound_suffix


# Typical H&E directions only identify the two estimated stains.
_HE_DIRECTIONS = np.array(((0.65, 0.70, 0.29), (0.07, 0.99, 0.11)), dtype=np.float32)


class ColorCorrectionError(ValueError):
    """An image cannot be corrected reliably with the selected method."""


@dataclass(frozen=True)
class HEColorProfile:
    vectors: np.ndarray
    levels: np.ndarray
    chroma: np.ndarray | None


def load_rgb(path: Path, *, require_color: bool = True) -> np.ndarray:
    suffix = compound_suffix(path)
    unsupported = "color_unsupported" if require_color else "focus_unsupported"
    if suffix not in COMMON_RASTER_SUFFIXES:
        raise ColorCorrectionError(unsupported)
    if suffix in {".tif", ".tiff"}:
        import tifffile

        with tifffile.TiffFile(path) as tif:
            page = tif.pages[0]
            photometric = {2} if require_color else {1, 2}
            if len(tif.pages) != 1 or page.photometric not in photometric or page.dtype != np.uint8:
                raise ColorCorrectionError(unsupported)
            rgb = page.asarray()
            if page.axes == "SYX":
                rgb = np.moveaxis(rgb, 0, -1)
    else:
        with Image.open(path) as image:
            if image.mode == "P" and "transparency" not in image.info:
                image = image.convert("RGB")
            modes = {"RGB", "RGBA"} if require_color else {"L", "RGB", "RGBA"}
            if image.mode not in modes or getattr(image, "n_frames", 1) != 1:
                raise ColorCorrectionError(unsupported)
            rgb = np.asarray(ImageOps.exif_transpose(image))
    if not require_color and rgb.ndim == 2:
        rgb = cv2.cvtColor(rgb, cv2.COLOR_GRAY2RGB)
    if rgb.ndim != 3 or rgb.shape[2] not in {3, 4}:
        raise ColorCorrectionError(unsupported)
    if rgb.shape[2] == 4 and not np.all(rgb[..., 3] == 255):
        raise ColorCorrectionError(unsupported)
    rgb = np.ascontiguousarray(rgb[..., :3])
    if require_color and np.count_nonzero(np.ptp(_sample(rgb), axis=2) >= 4) < 32:
        raise ColorCorrectionError("color_no_signal")
    return rgb


def _sample(rgb: np.ndarray) -> np.ndarray:
    step = max(1, round((rgb.shape[0] * rgb.shape[1] / 100_000) ** 0.5))
    return np.ascontiguousarray(rgb[::step, ::step])


def _optical_density(rgb: np.ndarray) -> np.ndarray:
    return -np.log(np.maximum(rgb.astype(np.float32), 1) / 255)


def _lab(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)


def _he_stains(sample: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    density = _optical_density(sample).reshape(-1, 3)
    tissue = density[(np.linalg.norm(density, axis=1) > 0.22) & (np.max(density, axis=1) < 3.5)]
    if len(tissue) < 64:
        raise ColorCorrectionError("color_no_signal")
    values, axes = np.linalg.eigh(tissue.T @ tissue / len(tissue))
    if values[1] < max(1e-5, values[2] * 0.002):
        raise ColorCorrectionError("color_stains_unclear")
    plane = axes[:, [2, 1]]
    if plane[:, 0].sum() < 0:
        plane[:, 0] *= -1
    projected = tissue @ plane
    angles = np.arctan2(projected[:, 1], projected[:, 0])
    low, high = np.percentile(angles, (2, 98))
    vectors = np.stack((np.cos([low, high]), np.sin([low, high])), axis=1) @ plane.T
    vectors = np.maximum(vectors, 0)
    lengths = np.linalg.norm(vectors, axis=1)
    if np.min(lengths) < 0.1:
        raise ColorCorrectionError("color_stains_unclear")
    vectors = (vectors / lengths[:, None]).astype(np.float32)
    if float(vectors[0] @ vectors[1]) > 0.993:
        raise ColorCorrectionError("color_stains_unclear")
    scores = vectors @ (_HE_DIRECTIONS[0] - _HE_DIRECTIONS[1])
    vectors = vectors[np.argsort(scores)[::-1]]
    concentrations = np.maximum(tissue @ np.linalg.pinv(vectors), 0)
    levels = np.zeros(2, dtype=np.float32)
    for index in range(2):
        stain = concentrations[:, index]
        other = concentrations[:, 1 - index]
        informative = stain[(stain > 0.10) & (other < 1.4 * stain)]
        if informative.size >= max(64, 0.004 * len(tissue)):
            levels[index] = np.percentile(informative, 95)
    return vectors, levels


def _he_chroma_groups(rgb: np.ndarray, lab: np.ndarray) -> tuple[np.ndarray, ...]:
    pixels = lab.reshape(-1, 3)
    tissue = np.flatnonzero((pixels[:, 0] > 16) & (pixels[:, 0] < 91)
                            & (np.linalg.norm(pixels[:, 1:], axis=1) > 12))
    if tissue.size < 64:
        return ()
    # Heavily clipped RGB samples cannot reliably describe residual color.
    colors = rgb.reshape(-1, 3)[tissue]
    clipped = np.any((colors <= 2) | (colors >= 253), axis=1)
    if np.mean(clipped) > 0.60:
        return ()
    order = tissue[np.argsort(pixels[tissue, 0], kind="stable")]
    return tuple(np.split(order, (round(0.30 * len(order)), round(0.70 * len(order)))))


def _he_chroma(lab: np.ndarray, groups: tuple[np.ndarray, ...]) -> np.ndarray:
    pixels = lab.reshape(-1, 3)
    return np.array([np.median(pixels[group, 1:], axis=0) for group in groups])


def _correct_he(
    rgb: np.ndarray, coefficients: np.ndarray, stain_delta: np.ndarray, amount: float,
) -> np.ndarray:
    density = _optical_density(rgb)
    weights = np.maximum(density @ coefficients, 0)
    # Protect clear glass and lightly tinted background.
    coverage = np.clip((np.linalg.norm(density, axis=2) - 0.07) / 0.23, 0, 1)
    delta = weights @ stain_delta
    return np.clip(rgb * np.exp(np.clip(-delta * (amount * coverage[..., None]), -2, 2)), 0, 255)


def _he_adjustment(sample: np.ndarray, reference: HEColorProfile) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    vectors, levels = _he_stains(sample)
    coefficients = np.linalg.pinv(vectors)
    levels = np.divide(reference.levels, levels, out=np.ones(2, dtype=np.float32),
                       where=(levels > 0) & (reference.levels > 0))
    gains = np.clip(levels ** 0.75, 0.70, 1.40)
    stain_delta = reference.vectors * gains[:, None] - vectors
    lab = _lab(sample)
    groups = _he_chroma_groups(sample, lab)
    if reference.chroma is None or not groups:
        return coefficients, stain_delta, np.zeros(2, dtype=np.float32)

    original = _he_chroma(lab, groups)
    predicted = _he_chroma(_lab(_correct_he(sample, coefficients, stain_delta, 1.0)), groups)
    direction = reference.chroma - original
    shift = predicted - original
    starting_error = np.linalg.norm(direction)
    fraction = np.clip(np.sum(direction * shift) / (np.sum(shift * shift) + 1e-6), 0, 1)
    # Keep more of the stain-specific correction when the projected colors
    # already approach the reference across the three lightness groups.
    if np.linalg.norm(direction - shift) < starting_error + 0.75:
        fraction = (1 + fraction) / 2

    residual = np.median(direction - fraction * shift, axis=0)
    # Limit the remaining color shift and fade it out for already similar images.
    limit = 5 * np.clip((starting_error - 2.5) / 7, 0, 1)
    residual *= min(1, limit / max(1e-4, np.linalg.norm(residual)))
    return coefficients, fraction * stain_delta, residual


def _background_gains(sample: np.ndarray) -> np.ndarray:
    # At the edges, clear slide glass is less likely to be confused with pale
    # foreground regions or specular highlights.
    margin = max(1, min(sample.shape[:2]) // 20)
    edge = np.concatenate(tuple(region.reshape(-1, 3) for region in (
        sample[:margin], sample[-margin:], sample[margin:-margin, :margin], sample[margin:-margin, -margin:],
    )))
    for pixels in (edge, sample.reshape(-1, 3)):
        neutral = (pixels.min(axis=1) >= 165) & (np.ptp(pixels, axis=1) <= 0.25 * pixels.max(axis=1))
        if np.count_nonzero(neutral) < max(32, 0.06 * len(pixels)):
            continue
        try:
            settings = sample_white_balance(pixels[neutral].reshape(-1, 1, 3))
        except ValueError:
            continue
        return np.asarray(settings["gains"], dtype=np.float32)
    raise ColorCorrectionError("color_background_missing")


def color_profile(rgb: np.ndarray, mode: str) -> np.ndarray | HEColorProfile:
    sample = _sample(rgb)
    if mode == "he":
        vectors, levels = _he_stains(sample)
        lab = _lab(sample)
        groups = _he_chroma_groups(sample, lab)
        return HEColorProfile(vectors, levels, _he_chroma(lab, groups) if groups else None)
    if mode == "white":
        return _background_gains(sample)

    lab = _lab(sample)
    chroma = np.linalg.norm(lab[..., 1:], axis=2)
    tissue = lab[(lab[..., 0] > 15) & (lab[..., 0] < 92) & (chroma > 8), 1:]
    if len(tissue) < 64:
        raise ColorCorrectionError("color_no_signal")
    return np.median(tissue, axis=0)


def correct_rgb(
    rgb: np.ndarray, mode: str, strength: int, reference: np.ndarray | HEColorProfile | None = None,
    *, preview_size: int | None = None, focus_method: str = "adaptive",
    restormer_weights: Path | None = None,
) -> np.ndarray:
    if mode == "focus":
        return _preview_size(reduce_defocus(rgb, strength, focus_method, restormer_weights), preview_size)
    if mode != "white" and reference is None:
        raise ColorCorrectionError("color_reference_required")
    if not strength:
        return _preview_size(rgb, preview_size)
    amount = strength / 100
    if mode == "he":
        coefficients, stain_delta, residual = _he_adjustment(_sample(rgb), reference)
        chroma_shift = residual * amount
        has_chroma_shift = np.any(chroma_shift)
    else:
        source = color_profile(rgb, mode)
        if mode == "match":
            chroma_shift = np.clip(reference - source, -32, 32) * amount
        else:
            gains = 1 + (source - 1) * amount

    rgb = _preview_size(rgb, preview_size)
    result = np.empty_like(rgb)
    rows = max(1, 600_000 // rgb.shape[1])
    for start in range(0, rgb.shape[0], rows):
        block = rgb[start:start + rows]
        if mode == "he":
            adjusted = _correct_he(block, coefficients, stain_delta, amount)
            if has_chroma_shift:
                lab = _lab(adjusted)
                chroma = np.linalg.norm(lab[..., 1:], axis=2)
                coverage = np.clip((chroma - 8) / 15, 0, 1) * np.clip((97 - lab[..., 0]) / 14, 0, 1)
                lab[..., 1:] += coverage[..., None] * chroma_shift
                adjusted = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB) * 255
        elif mode == "match":
            lab = _lab(block)
            chroma = np.linalg.norm(lab[..., 1:], axis=2)
            coverage = np.clip((chroma - 3) / 13, 0, 1) * np.clip((98 - lab[..., 0]) / 13, 0, 1)
            lab[..., 1:] += coverage[..., None] * chroma_shift
            adjusted = cv2.cvtColor(lab, cv2.COLOR_LAB2RGB) * 255
        else:
            adjusted = block * gains
        result[start:start + rows] = np.rint(np.clip(adjusted, 0, 255)).astype(np.uint8)
    return result


def _estimate_defocus_sigma(rgb: np.ndarray) -> float:
    height, width = rgb.shape[:2]
    tile_height, tile_width = min(height, 320), min(width, 320)
    if min(tile_height, tile_width) < 16:
        return 1.28

    # Evaluate several fields at native resolution. Coherent edges that
    # retain their slope under coarser smoothing are already wider.
    positions = ((.25, .25), (.25, .75), (.5, .5), (.75, .25), (.75, .75))
    origins = {
        (
            min(height - tile_height, max(0, int(height * y) - tile_height // 2)),
            min(width - tile_width, max(0, int(width * x) - tile_width // 2)),
        )
        for y, x in positions
    }
    ratios = []
    for top, left in origins:
        tile = rgb[top:top + tile_height, left:left + tile_width]
        light = cv2.cvtColor(tile, cv2.COLOR_RGB2GRAY).astype(np.float32)
        gradients = []
        for size, sigma in ((5, .60), (9, 1.65)):
            smooth = cv2.GaussianBlur(light, (size, size), sigma)
            dx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3, scale=.125)
            dy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3, scale=.125)
            gradients.append((dx, dy, cv2.magnitude(dx, dy)))
        (fine_x, fine_y, fine), (coarse_x, coarse_y, coarse) = gradients
        threshold = max(4.0, np.percentile(coarse, 88))
        coherent = (fine_x * coarse_x + fine_y * coarse_y) > .96 * fine * coarse
        good = (coarse > threshold) & coherent
        selected = (slice(6, -6), slice(6, -6))
        good = good[selected]
        ratios.append(fine[selected][good] / coarse[selected][good])

    slopes = np.concatenate(ratios)
    if slopes.size < 80:
        return 1.28
    # Keep the previous correction in the middle, where edge widths alone
    # give a less reliable estimate of the amount of blur.
    return float(np.interp(
        np.median(slopes),
        (1.17, 1.22, 1.27, 1.30, 1.49, 1.59),
        (1.90, 1.72, 1.48, 1.28, 1.28, .83),
    ))


def _add_lightness(rgb: np.ndarray, offset: np.ndarray) -> np.ndarray:
    offset = np.clip(offset, -rgb.min(axis=2).astype(np.int16), 255 - rgb.max(axis=2))
    return (rgb.astype(np.int16) + offset[:, :, None]).astype(np.uint8)


def _run_restormer(rgb: np.ndarray, strength: int, weights: Path) -> np.ndarray:
    from core.image_analysis.cellpose_backend import cellpose_device_preference, worker_command, worker_root

    if sys.platform == "darwin":
        try:
            command = worker_command()
        except FileNotFoundError as exc:
            raise ColorCorrectionError("focus_worker_missing") from exc
    else:
        executable = worker_root() / "ScieFig_Cellpose.exe"
        if sys.platform != "win32" or not executable.is_file():
            raise ColorCorrectionError("focus_worker_missing")
        command = [str(executable)]
    device = ["--device", cellpose_device_preference()] if sys.platform == "darwin" else []
    with TemporaryDirectory(prefix="ScieFig-restormer-") as folder:
        source, target = Path(folder) / "source.npy", Path(folder) / "restored.npy"
        np.save(source, rgb, allow_pickle=False)
        process = subprocess.run(
            command + [str(source), str(target), "--restormer-weights", str(weights)] + device,
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if process.returncode or not target.is_file():
            message = (process.stderr or process.stdout).strip()
            if message == "focus_model_invalid" or "unrecognized arguments" in message:
                key = "focus_model_invalid" if message == "focus_model_invalid" else "focus_worker_missing"
                raise ColorCorrectionError(key)
            raise RuntimeError(message[-1200:] or "focus_worker_missing")
        restored = np.load(target, allow_pickle=False)
    if restored.shape != rgb.shape or restored.dtype != np.uint8:
        raise ValueError("focus_invalid_output")
    detail = cv2.cvtColor(restored, cv2.COLOR_RGB2GRAY).astype(np.float32)
    detail -= cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    detail -= cv2.GaussianBlur(detail, (0, 0), 2.0)
    offset = np.rint(np.clip(detail, -24, 24) * (strength / 100)).astype(np.int16)
    return _add_lightness(rgb, offset)


def reduce_defocus(
    rgb: np.ndarray, strength: int, method: str = "adaptive", restormer_weights: Path | None = None,
) -> np.ndarray:
    """Apply the selected defocus correction at native pixel scale."""
    if not strength:
        return rgb
    if method not in {"adaptive", "wiener", "restormer"}:
        raise ValueError(f"Unknown defocus method: {method}")
    sigma = _estimate_defocus_sigma(rgb)
    if method == "restormer":
        if restormer_weights is None or not restormer_weights.is_file():
            raise ColorCorrectionError("focus_model_required")
        if sigma > 1.28:
            return _run_restormer(rgb, strength, restormer_weights)
        method = "adaptive"
    result = np.empty_like(rgb)
    amount = strength / 100
    range_kernel = np.ones((5, 5), dtype=np.uint8)
    edge_kernel = np.ones((3, 3), dtype=np.uint8)
    broad = min(1.0, max(0.0, (sigma - 1.28) / .52))
    iterations = 8 + round(4 * broad)
    forward_radius = 4 if sigma > 1.36 else 3
    forward_size = 2 * forward_radius + 1
    update_sigma = .86 + .09 * broad

    if method == "wiener":
        from skimage.restoration import wiener

        radius = max(2, int(np.ceil(3 * sigma)))
        kernel = cv2.getGaussianKernel(2 * radius + 1, sigma, cv2.CV_32F).ravel()
        psf = np.outer(kernel, kernel)

    # Spatial iteration has a finite support. For Wiener–Hunt, reflection
    # and overlapping strip context reduce frequency-domain border effects.
    halo = 64 if method == "wiener" else iterations * (forward_radius + 3)
    rows = max(1, 600_000 // rgb.shape[1])
    for start in range(0, rgb.shape[0], rows):
        end = min(rgb.shape[0], start + rows)
        first = max(0, start - halo)
        last = min(rgb.shape[0], end + halo)
        block = rgb[first:last]
        light = cv2.cvtColor(block, cv2.COLOR_RGB2GRAY).astype(np.float32)
        if method == "wiener":
            padded = np.pad(light / 255, 24, mode="reflect")
            estimate = wiener(padded, psf, balance=.004, clip=False)[24:-24, 24:-24] * 255
        else:
            estimate = light.copy()
            for _ in range(iterations):
                residual = light - cv2.GaussianBlur(estimate, (forward_size, forward_size), sigma)
                residual = np.sign(residual) * np.maximum(np.abs(residual) - 1.2, 0)
                estimate += 0.90 * cv2.GaussianBlur(residual, (7, 7), update_sigma)

        # Require coherent edge contrast so smooth areas are barely changed.
        smoothed = cv2.GaussianBlur(light, (5, 5), 0.8)
        contrast = cv2.morphologyEx(smoothed, cv2.MORPH_GRADIENT, edge_kernel)
        edge_weight = np.clip((contrast - 3.25) / 8, 0, 1)

        # Constrain overshoot to the original local lightness range.
        lower = cv2.erode(light, range_kernel)
        upper = cv2.dilate(light, range_kernel)
        delta = np.clip(estimate, lower, upper) - light
        delta = np.rint(np.clip(delta, -31, 31) * edge_weight * amount).astype(np.int16)
        # Apply an equal offset to all channels, including near black and white.
        valid = slice(start - first, end - first)
        result[start:end] = _add_lightness(block[valid], delta[valid])
    return result


def _preview_size(rgb: np.ndarray, limit: int | None) -> np.ndarray:
    height, width = rgb.shape[:2]
    if limit is None or max(height, width) <= limit:
        return rgb
    scale = limit / max(height, width)
    return cv2.resize(rgb, (max(1, round(width * scale)), max(1, round(height * scale))), interpolation=cv2.INTER_AREA)


def write_corrected_png(
    rgb: np.ndarray, source: Path, folder: Path, *, focus: bool = False, focus_method: str = "adaptive",
) -> Path:
    label = "focus" if focus else "color"
    if focus and focus_method != "adaptive":
        label += f"_{focus_method}"
    base = f"{source.stem}_{label}"
    index = 1
    while True:
        suffix = "" if index == 1 else f"_{index}"
        path = folder / f"{base}{suffix}.png"
        try:
            stream = path.open("xb")
        except FileExistsError:
            index += 1
            continue
        try:
            with stream:
                Image.fromarray(rgb).save(stream, format="PNG")
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        return path
