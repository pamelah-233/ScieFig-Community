"""Inspect and preview the same file formats written by Composer's exporter."""

from functools import lru_cache
from math import hypot
from pathlib import Path
from tempfile import TemporaryDirectory

from PyQt6.QtCore import QByteArray, QSize, Qt
from PyQt6.QtGui import QImage, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

from core.composer_publication import PUBLICATION_RULES, inspect_output, pdf_page_contents
from core.models import ExternalImagePanel
from core.utils.i18n import get_language


def _message(items, severity, code, zh, en, ref_uid=None):
    items.append({'severity': severity, 'code': code, 'message': en if get_language() == 'en' else zh,
                  'object_uid': ref_uid})


@lru_cache(maxsize=24)
def _pdf_info(path, size, modified_ns):
    import pymupdf

    with pymupdf.open(path) as document:
        page = document[0]
        bounds = tuple(page.rect)
        rotation = page.rotation
        transform = page.rotation_matrix
        if rotation:
            page.set_rotation(0)
        spans, fonts = pdf_page_contents(document, page)
        if rotation:
            spans = [(points, family, tuple(pymupdf.Rect(rect) * transform)) for points, family, rect in spans]
        return bounds, spans, fonts


def external_pdf_text(canvas, ref, path, bounds=None, crop=None):
    import pymupdf

    stat = path.stat()
    source, spans, fonts = _pdf_info(str(path), stat.st_size, stat.st_mtime_ns)
    source = pymupdf.Rect(source)
    if bounds is None:
        aspect = source.width / source.height
        crop = canvas.visible_crop(ref, aspect)
        bounds = canvas.image_target(canvas._reference_rect(ref), crop, aspect)
    clip = pymupdf.Rect(source.x0 + source.width * crop[0], source.y0 + source.height * crop[1],
                        source.x0 + source.width * (crop[0] + crop[2]), source.y0 + source.height * (crop[1] + crop[3]))
    scale = bounds.width() * canvas._export_painter_scale(72) / clip.width
    points = [size * scale for size, _, bbox in spans if clip.intersects(pymupdf.Rect(bbox))]
    return min(points, default=None), fonts


def composite_text_size(ref):
    from core.composer_panel_layout import PanelLayout
    model=PanelLayout.from_dict(ref.internal_layout)
    sizes=[float(x.get('pt',model.pt)) for x in model.rows+model.columns+model.groups+model.matrix+model.texts
           if x.get('text') or x.get('mass') or x.get('name')]
    if model.mode!='wb' and model.scale_mode!='none':
        for row in model.cells:
            for cell in row:
                settings={**model.scale,**cell.scale}
                if cell.asset and cell.width_um and settings.get('number',True):
                    sizes.append(float(settings.get('pt',model.pt)))
    if sizes:
        from ui.widgets.composer_canvas import ComposerCanvas
        return min(sizes)*ComposerCanvas.internal_scale(ref,model)
    return None


def panel_typography(canvas, ref, journal):
    from ui.labels import label

    panel = canvas.project.get_panel(ref.panel_uid)
    if panel is None:
        return None
    if ref.internal_layout:
        size=composite_text_size(ref)
        if size is not None:
            return f'{size:.1f} pt',size>=PUBLICATION_RULES[journal].min_size_pt
        return None
    if source := canvas._external_pdf_path(ref):
        try:
            size, _ = external_pdf_text(canvas, ref, source)
        except (OSError, RuntimeError, ValueError):
            size = None
        if size is not None:
            return f'PDF {size:.1f} pt', size >= PUBLICATION_RULES[journal].min_size_pt
        return label('PDF 字号未测得', 'PDF text size unavailable'), None
    style = ref.print_typography or canvas.current_figure().global_style.get('print_typography')
    if style and not style.get('charts_only') and panel and panel.data.get('export_item_key')=='wb_layout':
        size=style['label_pt']
        return f'WB {size:g} pt',size>=PUBLICATION_RULES[journal].min_size_pt
    if style and canvas._plot_payload_for_ref(panel, ref) is not None:
        return (f"{style['axis_pt']:g} / {style['tick_pt']:g} / {style['legend_pt']:g} pt",
                min(style['axis_pt'], style['tick_pt'], style['legend_pt']) >= PUBLICATION_RULES[journal].min_size_pt)
    if isinstance(panel, ExternalImagePanel):
        metadata = {**panel.data, **(panel.data.get('source_metadata') or {})}
        source_pt, source_dpi = metadata.get('minimum_font_pt'), metadata.get('source_dpi')
        source = canvas._external_source_path(panel)
        try:
            if source and source.is_file() and float(source_pt) > 0 and float(source_dpi) > 0:
                width, height = canvas._source_pixel_size(source)
                if width>0 and height>0:
                    crop = canvas.visible_crop(ref,width/height)
                    box = canvas.image_target(canvas._reference_rect(ref),crop,width/height)
                    points = box.width()*canvas._export_painter_scale(72)
                    size = float(source_pt)*points/(width*crop[2]*72/float(source_dpi))
                    return f'{size:.1f} pt',size>=PUBLICATION_RULES[journal].min_size_pt
        except (TypeError,ValueError,OSError):
            pass
        return label('字号未测得', 'Text size unavailable'), None
    return None


def _target_uid(canvas, bbox):
    from PyQt6.QtCore import QPointF

    unit = canvas._export_painter_scale(72)
    center = QPointF((bbox[0] + bbox[2]) / (2 * unit), (bbox[1] + bbox[3]) / (2 * unit))
    refs = (ref for ref in canvas.current_figure().panel_refs if ref.visible and canvas._reference_rect(ref).contains(center))
    ref = max(refs, key=lambda item: item.layer_index, default=None)
    return ref.ref_uid if ref is not None else None


def publication_diagnostics(canvas, data, journal, output_format):
    rule = PUBLICATION_RULES[journal]
    notes = []
    width, height = data['width_mm'], data['height_mm']
    dimensions = f'{width:.1f} × {height:.1f} mm'
    if not width or not height:
        _message(notes, 'warning', 'page_size_unknown', '无法从文件读取实际页面尺寸。', 'The file does not declare a measurable page size.')
    elif (width > rule.max_width_mm + .15 or width < rule.min_width_mm - .15
          or (rule.max_height_mm is not None and height > rule.max_height_mm + .15)):
        _message(notes, 'error', 'page_size', f'实际文件 {dimensions}，超出 {journal} 图件尺寸范围。',
                 f'Actual file size {dimensions} is outside the {journal} figure limits.')
    else:
        _message(notes, 'info', 'page_size', f'实际文件尺寸 {dimensions}。', f'Actual file size is {dimensions}.')
    if output_format not in rule.formats:
        formats = ' / '.join(rule.formats).upper()
        _message(notes, 'warning', 'format', f'{journal} 的交稿格式为 {formats}。', f'{journal} submission formats: {formats}.')
    if rule.max_bytes and data['size_bytes'] >= rule.max_bytes:
        _message(notes, 'error', 'file_size', f'实际文件达到 {journal} 的大小上限。', f'The actual file reaches the {journal} size limit.')
    if data['raster_dpi'] is not None:
        actual = data['raster_dpi']
        above_max = rule.max_dpi is not None and actual > rule.max_dpi + 1
        _message(notes, 'warning' if actual < rule.min_dpi - 1 or above_max else 'info', 'raster_dpi',
                 f'文件记录的分辨率为 {actual:.0f} DPI。', f'The file reports {actual:.0f} DPI.')

    figure = canvas.current_figure()
    for ref in figure.panel_refs:
        if not ref.visible:
            continue
        sources = canvas.internal_pdf_sources(ref)
        if source := canvas._external_pdf_path(ref):
            sources.append((source,None,None,None))
        for source, bounds, crop, position in sources:
            name = str(ref.figure_label or ref.panel_uid)
            if position is not None:
                name = f'{name} / {position[0]+1}×{position[1]+1}'
            try:
                size, fonts = external_pdf_text(canvas, ref, source, bounds, crop)
            except (OSError, RuntimeError, ValueError):
                _message(notes, 'warning', 'pdf_source_unreadable', f'无法检查子图 {name} 的外部 PDF。',
                         f'Cannot inspect the source PDF in panel {name}.', ref.ref_uid)
                continue
            if output_format != 'pdf':
                _message(notes, 'warning', 'pdf_rasterized', f'子图 {name} 的外部 PDF 在 {output_format.upper()} 中以位图输出。',
                         f'External PDF panel {name} is rasterized in {output_format.upper()}.', ref.ref_uid)
            else:
                _message(notes, 'info', 'pdf_vector_preserved', f'子图 {name} 的外部 PDF 页面按原格式嵌入。',
                         f'The external page in panel {name} is embedded as PDF.', ref.ref_uid)
            for family, embedded in fonts:
                if family and not embedded:
                    _message(notes, 'warning', 'source_font_unembedded', f'子图 {name} 的字体 {family} 未嵌入源 PDF。',
                             f'Font {family} in panel {name} is not embedded in the source PDF.', ref.ref_uid)
            if size is not None and size < rule.min_size_pt - .05:
                _message(notes, 'warning', 'placed_pdf_text', f'子图 {name} 最小成稿字号 {size:.1f} pt。',
                         f'Panel {name} has final text as small as {size:.1f} pt.', ref.ref_uid)
        panel = canvas.project.get_panel(ref.panel_uid)
        if not sources and not ref.internal_layout and isinstance(panel,ExternalImagePanel):
            if canvas._plot_payload_for_ref(panel,ref) is None:
                result = panel_typography(canvas,ref,journal)
                if result and result[1] is False:
                    _message(notes,'warning','placed_bitmap_text',
                             f'子图 {ref.figure_label} 的位图成稿字号约为 {result[0]}。',
                             f'Fixed text in panel {ref.figure_label} measures approximately {result[0]}.',ref.ref_uid)
        for annotation in figure.annotations:
            props = annotation.properties
            if annotation.visible and props.get('panel_ref_uid') == ref.ref_uid and props.get('needs_review'):
                _message(notes, 'warning', 'arrow_review', f'子图 {ref.figure_label} 的换图箭头待复核。',
                         f'An arrow on replaced panel {ref.figure_label} needs review.', annotation.annotation_uid)

    found_small = set()
    found_large = set()
    for size, family, bbox in data['text']:
        uid = _target_uid(canvas, bbox)
        if size < rule.min_size_pt - .1 and uid not in found_small:
            _message(notes, 'warning', 'output_text_small', f'实际导出文字 {size:.1f} pt，低于 {journal} 的 {rule.min_size_pt:g} pt。',
                     f'Exported text is {size:.1f} pt, below the {journal} minimum of {rule.min_size_pt:g} pt.', uid)
            found_small.add(uid)
        if journal == 'PLOS ONE' and size > rule.max_size_pt + .1 and uid not in found_large:
            _message(notes, 'warning', 'output_text_large', f'实际导出文字 {size:.1f} pt，高于 {journal} 的 {rule.max_size_pt:g} pt。',
                     f'Exported text is {size:.1f} pt, above the {journal} maximum of {rule.max_size_pt:g} pt.', uid)
            found_large.add(uid)
    found_image = set()
    for image in data.get('images', ()):
        a, b, c, d, _, _ = image['transform']
        width_pt, height_pt = hypot(a, b), hypot(c, d)
        if min(width_pt, height_pt) <= 0:
            continue
        actual = min(image['width'] * 72 / width_pt, image['height'] * 72 / height_pt)
        uid = _target_uid(canvas, image['bbox'])
        if actual < rule.min_dpi - 1 and uid not in found_image:
            _message(notes, 'warning', 'embedded_image_dpi', f'实际 PDF 位图的有效分辨率为 {actual:.0f} DPI。',
                     f'An embedded image in the actual PDF measures {actual:.0f} DPI.', uid)
            found_image.add(uid)
    for name, embedded in data['fonts']:
        if name and not embedded:
            _message(notes, 'warning', 'font_unembedded', f'实际 PDF 中的字体 {name} 未嵌入。',
                     f'Font {name} is not embedded in the exported PDF.')
        if name and not any(family in name.lower() for family in rule.families):
            _message(notes, 'warning', 'font_family', f'导出字体 {name} 不在 {journal} 的推荐字体中。',
                     f'Exported font {name} is outside the {journal} recommended families.')
    if output_format == 'pdf' and data['text']:
        minimum = min(record[0] for record in data['text'])
        _message(notes, 'info', 'measured_pdf_text', f'从实际 PDF 读取到可编辑文字，最小 {minimum:.1f} pt。',
                 f'The actual PDF contains editable text, with a minimum of {minimum:.1f} pt.')
    if output_format == 'pdf' and data['fonts'] and all(embedded for _, embedded in data['fonts']):
        _message(notes, 'info', 'fonts_embedded', '实际 PDF 中检测到的字体均已嵌入。', 'Fonts found in the actual PDF are embedded.')
    if output_format != 'pdf':
        if data['text']:
            minimum = min(record[0] for record in data['text'])
            _message(notes, 'info', 'measured_svg_text', f'实际 SVG 的可编辑文字最小 {minimum:.1f} pt。',
                     f'Editable text in the actual SVG measures as small as {minimum:.1f} pt.')
        _message(notes, 'info', 'font_measurement_unavailable', '可在 PDF 预检中核对字体嵌入状态。',
                 'PDF preflight can verify font embedding.')
    return notes


def inspect_candidate(canvas, journal, output_format, dpi):
    with TemporaryDirectory(prefix='ScieFig-preflight-') as folder:
        path = Path(folder) / f'figure.{output_format}'
        canvas.write_publication_file(path, dpi)
        content = path.read_bytes()
        measured = inspect_output(content, output_format)
        notes = publication_diagnostics(canvas, measured, journal, output_format)
        return notes, _preview(content, output_format)


def _preview(content, output_format):
    if output_format == 'pdf':
        import pymupdf

        with pymupdf.open(stream=content, filetype='pdf') as document:
            page = document[0]
            scale = min(640 / page.rect.width, 430 / page.rect.height)
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
            image = QImage.fromData(pixmap.tobytes('png'), 'PNG')
    elif output_format == 'svg':
        renderer = QSvgRenderer(QByteArray(content))
        size = renderer.defaultSize().scaled(QSize(640, 430), Qt.AspectRatioMode.KeepAspectRatio)
        image = QImage(size, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        renderer.render(painter)
        painter.end()
    else:
        image = QImage.fromData(content).scaled(640, 430, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation)
    return QPixmap.fromImage(image)
