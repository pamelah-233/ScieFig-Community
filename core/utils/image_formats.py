from __future__ import annotations

from configparser import ConfigParser, Error as ConfigError
from pathlib import Path


COMMON_RASTER_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}
COMMON_VECTOR_SUFFIXES = {".svg"}
COMMON_IMAGE_SUFFIXES = COMMON_RASTER_SUFFIXES | COMMON_VECTOR_SUFFIXES
WB_IMAGE_SUFFIXES = COMMON_RASTER_SUFFIXES
IHC_IMAGE_SUFFIXES = COMMON_RASTER_SUFFIXES | {".ome.tif", ".ome.tiff"}
BRIGHTFIELD_IMAGE_SUFFIXES = IHC_IMAGE_SUFFIXES
FLUORESCENCE_MICROSCOPY_SUFFIXES = {".ome.tif", ".ome.tiff", ".czi", ".nd2"}
WHOLE_SLIDE_SUFFIXES = {".svs", ".mrxs"}
FLUORESCENCE_IMAGE_SUFFIXES = COMMON_IMAGE_SUFFIXES | FLUORESCENCE_MICROSCOPY_SUFFIXES
COMPOSER_IMAGE_SUFFIXES = FLUORESCENCE_IMAGE_SUFFIXES | {".pdf"}


def compound_suffix(path: str | Path) -> str:
    name = Path(path).name.lower()
    for suffix in (".ome.tiff", ".ome.tif"):
        if name.endswith(suffix):
            return suffix
    return Path(path).suffix.lower()


def mirax_has_slide_data(path: Path) -> bool:
    """Check the companion index and data files without decoding a slide."""
    companion = path.with_suffix('')
    metadata = ConfigParser(interpolation=None, strict=False)
    try:
        with (companion / 'Slidedat.ini').open(encoding='utf-8-sig') as stream:
            metadata.read_file(stream)
        files = metadata['DATAFILE']
        count = files.getint('FILE_COUNT', fallback=0)
        if not 0 < count < len(files):
            return False
        names = [metadata['HIERARCHICAL']['INDEXFILE'], *(files[f'FILE_{i}'] for i in range(count))]
        return all(not name.drive and not name.root and '..' not in name.parts
                   and (companion / name).is_file() for name in map(Path, names))
    except (OSError, ConfigError, KeyError, ValueError):
        return False


def image_filter(label: str, suffixes: set[str]) -> str:
    ordered = sorted(suffixes, key=lambda item: (item.count("."), item))
    return f"{label} ({' '.join('*' + suffix for suffix in ordered)})"


def dropped_image_paths(mime_data, suffixes: set[str]) -> list[str]:
    if not mime_data.hasUrls():
        return []
    paths = []
    for url in mime_data.urls():
        if not url.isLocalFile():
            continue
        path = Path(url.toLocalFile())
        if compound_suffix(path) in suffixes:
            paths.append(str(path))
    return paths
