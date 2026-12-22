"""Measurements read from Composer's actual submission files."""

from dataclasses import dataclass
from io import BytesIO
from math import hypot
import re
from xml.etree import ElementTree


@dataclass(frozen=True)
class PublicationRule:
    max_width_mm: float
    max_height_mm: float | None
    min_size_pt: float
    max_size_pt: float
    min_dpi: int
    formats: tuple[str, ...]
    families: tuple[str, ...]
    min_width_mm: float = 0
    max_dpi: int | None = None
    max_bytes: int | None = None


# Sizes are for a main figure at publication size. Raster figures also
# have content-specific requirements that cannot be inferred from a file.
PUBLICATION_RULES = {
    'Nature': PublicationRule(183, 170, 5, 7, 300, ('pdf', 'svg', 'eps', 'ai'), ('arial', 'helvetica', 'symbol', 'courier')),
    'PLOS ONE': PublicationRule(190.5, 222.3, 8, 12, 300, ('tiff', 'eps'), ('arial', 'times', 'symbol'), 66.8, 600, 10_000_000),
    # Check Cell's full-page production width and height.
    'Cell': PublicationRule(174, 200, 6, 8, 300, ('pdf', 'tiff', 'eps', 'png'), ('arial',), max_bytes=20_000_001),
}


def _pdf_fonts(document, page):
    seen = set()
    fonts = []
    for xref, _, font_type, raw_name, *_ in page.get_fonts(full=True):
        name = re.sub(r'^[A-Z]{6}\+', '', raw_name)
        key = (xref, name)
        if key not in seen:
            seen.add(key)
            embedded = font_type == 'Type3' or bool(xref and document.extract_font(xref)[3])
            fonts.append((name, embedded))
    return fonts


def pdf_page_contents(document, page, *, clip=None):
    # Honor Form XObject clipping and exclude invisible OCR text.
    import pymupdf

    blocks = page.get_text('dict', clip=clip, flags=pymupdf.TEXTFLAGS_TEXT)['blocks']
    text = [(float(span['size']), span['font'], tuple(span['bbox']))
            for block in blocks for line in block['lines'] for span in line['spans']
            if span['text'].strip() and span.get('char_flags', 16) & (16 | 32)]
    
    return text, _pdf_fonts(document, page)


def _dimension_mm(value, dpi=96):
    match = re.fullmatch(r'\s*([0-9.]+)\s*(mm|cm|in|pt|px)?\s*', value or '')
    if not match:
        return 0
    number, units = match.groups()
    return float(number) * {'mm': 1, 'cm': 10, 'in': 25.4, 'pt': 25.4 / 72, 'px': 25.4 / dpi, None: 25.4 / dpi}[units]


def _svg_text(root, width, height):
    try:
        left, top, view_width, view_height = map(float, root.get('viewBox', '').replace(',', ' ').split())
    except ValueError:
        return []
    if min(view_width, view_height, width, height) <= 0:
        return []
    px, py = width / view_width * 72 / 25.4, height / view_height * 72 / 25.4
    text = []

    def visit(element, before, size, family):
        a, b, c, d, x, y = before
        transform = element.get('transform', '').strip()
        if transform.startswith('matrix(') and transform.endswith(')'):
            try:
                e, f, g, h, dx, dy = map(float, re.split(r'[ ,]+', transform[7:-1].strip()))
            except ValueError:
                return
            a, b, c, d, x, y = (a * e + c * f, b * e + d * f, a * g + c * h, b * g + d * h,
                                a * dx + c * dy + x, b * dx + d * dy + y)
        elif transform:
            return
        size = element.get('font-size', size)
        family = element.get('font-family', family)
        tag = element.tag.rsplit('}', 1)[-1]
        if tag in {'text', 'tspan'} and (element.text or '').strip() and size:
            try:
                number = float(size.removesuffix('px'))
                tx, ty = float(element.get('x', '0')), float(element.get('y', '0'))
            except ValueError:
                return
            bx, by = (a * tx + c * ty + x - left) * px, (b * tx + d * ty + y - top) * py
            text.append((number * hypot(c * px, d * py), family, (bx, by, bx, by)))
        for child in element:
            visit(child, (a, b, c, d, x, y), size, family)

    visit(root, (1, 0, 0, 1, 0, 0), None, '')
    return text


def inspect_output(content, output_format):
    """Return measured page size, visible PDF text/font resources and raster metadata."""
    if output_format == 'pdf':
        import pymupdf

        with pymupdf.open(stream=content, filetype='pdf') as document:
            page = document[0]
            spans, fonts = pdf_page_contents(document, page, clip=page.rect)
            # Keep native DPI while locating only the visible part of embedded images.
            textpage = page.get_textpage(flags=pymupdf.TEXT_PRESERVE_IMAGES | pymupdf.TEXT_CLIP)
            visible_images = {block[5]: block[:4] for block in textpage.extractBLOCKS()
                              if block[6] == 1 and block[2] > block[0] and block[3] > block[1]}
            images = [{**image, 'bbox': visible_images[image['number']]} for image in textpage.extractIMGINFO()
                      if image['number'] in visible_images]
            
            return {'width_mm': page.rect.width * 25.4 / 72, 'height_mm': page.rect.height * 25.4 / 72,
                    'text': spans, 'fonts': fonts, 'raster_dpi': None, 'images': images,
                    'size_bytes': len(content)}
    if output_format == 'svg':
        root = ElementTree.fromstring(content)
        found_text = any(element.tag.rsplit('}', 1)[-1] == 'text' for element in root.iter())
        width, height = _dimension_mm(root.get('width')), _dimension_mm(root.get('height'))
        return {'width_mm': width, 'height_mm': height, 'text': _svg_text(root, width, height),
                'fonts': [], 'live_svg_text': found_text, 'raster_dpi': None, 'size_bytes': len(content)}

    from PIL import Image

    with Image.open(BytesIO(content)) as image:
        dpi = image.info.get('dpi')
        scale = float(min(dpi)) if isinstance(dpi, tuple) and all(value > 0 for value in dpi) else None
        return {'width_mm': image.width * 25.4 / dpi[0] if scale else 0,
                'height_mm': image.height * 25.4 / dpi[1] if scale else 0,
                'text': [], 'fonts': [], 'raster_dpi': scale, 'size_bytes': len(content)}
