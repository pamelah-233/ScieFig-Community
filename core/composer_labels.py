"""Panel captions are independent text annotations with optional image following."""
from core.models.composer import AnnotationObject
from core.composer_arrangement import DEFAULT_LABEL_PRESET, LABEL_PRESETS


def label_defaults(preset):
    x, y, color, background, _, _ = LABEL_PRESETS[preset]
    return {
        'offset_x_mm': x, 'offset_y_mm': y, 'color': color, 'background': background,
        'follow_panel': True,
    }


def label_for_reference(figure, ref_uid):
    return next((a for a in figure.annotations if a.properties.get('role')=='panel_label'
                 and a.properties.get('panel_ref_uid')==ref_uid),None)


def sync_panel_labels(figure, units_per_mm=4.0):
    for ref in figure.panel_refs:
        label=label_for_reference(figure,ref.ref_uid)
        if label is None:
            if not ref.label_visible:
                continue
            defaults = label_defaults(figure.canvas.get('label_preset', DEFAULT_LABEL_PRESET))
            if 'label_preset' not in figure.canvas:
                defaults.update(offset_x_mm=3/units_per_mm, offset_y_mm=0.0, background='none')
            label=AnnotationObject(type='text',x_mm=ref.x_mm,y_mm=ref.y_mm,
                layer_index=ref.layer_index+1,locked=ref.label_locked,
                properties={'role':'panel_label','panel_ref_uid':ref.ref_uid,'content':ref.figure_label,
                    'label_auto':ref.label_auto,'font_family':'Arial',
                    'font_size_pt':figure.global_style.get('print_typography', {}).get('label_pt', 10.5),
                    'font_bold':True,'width_mm':8.0,'height_mm':4.6, **defaults})
            figure.annotations.append(label)
        if label.properties.get('label_auto',False) and ref.label_auto:
            if label.properties.get('content')!=ref.figure_label:
                label.properties['content']=ref.figure_label
                rich=label.properties.get('text',{})
                rich.update(plain_text=ref.figure_label,html='')
        else:
            ref.figure_label=str(label.properties.get('content',''))
            ref.label_auto=False
        ref.label_visible=label.visible
        ref.label_locked=label.locked
        if label.properties.get('follow_panel',True):
            label.x_mm=ref.x_mm+float(label.properties.get('offset_x_mm',0))
            label.y_mm=ref.y_mm+float(label.properties.get('offset_y_mm',0))
        else:
            label.properties['offset_x_mm'] = label.x_mm - ref.x_mm
            label.properties['offset_y_mm'] = label.y_mm - ref.y_mm


    # Align displayed row tops without overwriting individual offsets.
    if figure.canvas.get('align_labels'):
        rows=[]
        for r in sorted((p for p in figure.panel_refs if p.visible),key=lambda p:p.y_mm):
            if not rows or r.y_mm-rows[-1][0].y_mm>1.5:
                rows.append([])
            rows[-1].append(r)
        for row in rows:
            labels=[label_for_reference(figure,r.ref_uid) for r in row]
            labels=[a for a in labels if a and a.visible and not a.locked and a.properties.get('follow_panel',True)]
            if labels:
                top=min(a.y_mm for a in labels)
                for a in labels:
                    a.y_mm=top
    


def label_is_visible(figure, annotation):
    if not annotation.visible:
        return False
    props=annotation.properties
    if props.get('role')!='panel_label' or not props.get('follow_panel',True):
        return True
    ref=next((r for r in figure.panel_refs if r.ref_uid==props.get('panel_ref_uid')),None)
    return ref is not None and ref.visible
