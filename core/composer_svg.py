"""Compose SVG source art without the Qt SVG writer's discarded clipping."""
from __future__ import annotations

import re
import uuid
import xml.etree.ElementTree as ET

NS='http://www.w3.org/2000/svg'
HREF='{http://www.w3.org/1999/xlink}href'
ET.register_namespace('',NS)
ET.register_namespace('xlink','http://www.w3.org/1999/xlink')
def tag(name):return f'{{{NS}}}{name}'
def local(name):return name.split('}',1)[-1]
def number(x):return f'{float(x):.10g}'
def fields(*values):return ' '.join(map(number,values))
def rect_attrs(rect):return dict(zip(('x','y','width','height'),map(number,rect.getRect())))
URL=re.compile(r"url\(\s*(['\"]?)([^'\")]+)\1\s*\)",re.I)
STYLE_BLOCK=re.compile(r'([^{}]+)\{([^{}]*)\}')
INLINE_RASTER=re.compile(r'^data:image/(?:png|jpe?g|gif|webp);base64,',re.I)


def _local_ref(value,ids):
    value=value.strip()
    if value.startswith('#'):
        key=value[1:]
        return '#'+ids.get(key,key)
    if INLINE_RASTER.match(value):
        return value
    raise ValueError('SVG contains a linked resource. Embed the source image or font before exporting its vector crop.')


def _css_values(value,ids):
    if '@import' in value.lower():
        raise ValueError('SVG has an external CSS import. Embed its styles before exporting.')
    return URL.sub(lambda match:f"url('{_local_ref(match[2],ids)}')",value)


def _scoped_styles(value,prefix,ids):
    value=re.sub(r'/\*.*?\*/','',value,flags=re.S)
    if not value.strip():return value
    if '@' in value:
        raise ValueError('This SVG has a dynamic stylesheet. Flatten styles to SVG attributes before exporting the crop.')
    out=[]
    position=0
    for match in STYLE_BLOCK.finditer(value):
        if value[position:match.start()].strip():break
        selectors,body=match.groups()
        selectors=re.sub(r'#([\w:.-]+)',lambda m:'#'+ids.get(m[1],m[1]),selectors.strip())
        out.append(f'#{prefix} :is({selectors})'+'{'+_css_values(body,ids)+'}')
        position=match.end()
    if value[position:].strip() or not out:
        raise ValueError('This SVG stylesheet could not be scoped safely; export the source with inline styles.')
    return ''.join(out)


def _clean_source(data,prefix):
    root=ET.fromstring(data)
    if root.tag!=tag('svg'):
        raise ValueError('Invalid SVG artwork.')
    prohibited={'script','foreignObject','animate','animateMotion','animateTransform','set'}
    ids={e.get('id'):f'{prefix}_{e.get("id")}' for e in root.iter() if e.get('id')}
    for element in root.iter():
        kind=local(element.tag)
        if kind in prohibited:
            raise ValueError('Animated or executable SVG content is not supported in a static crop.')
        if kind=='style':
            element.text=_scoped_styles(element.text or '',prefix,ids)
        for key,value in tuple(element.attrib.items()):
            name=local(key)
            if name.lower().startswith('on'):
                raise ValueError('Executable SVG event handlers are not supported in a static crop.')
            if name=='id':
                element.set(key,ids[value])
            elif name=='href':
                element.set(key,_local_ref(value,ids))
            else:
                element.set(key,_css_values(value,ids))
    return root


def needs_svg_mask_or_filter(data):
    """These effects are raster paint operations in the Qt PDF writer."""
    root=ET.fromstring(data)
    return any(node.tag in {tag('mask'),tag('filter')} for node in root.iter())


class SvgComposition:
    """Qt paints figure labels and rasters; source-vector placeholders are replaced in draw order."""
    def __init__(self):
        self.prefix='sf_'+uuid.uuid4().hex
        self.fragments={}

    def place(self,painter,data,source,target,crop):
        from PyQt6.QtCore import QPointF
        from PyQt6.QtGui import QColor
        if source.isEmpty() or target.isEmpty():
            return
        ix=len(self.fragments)
        prefix=f'{self.prefix}_{ix}'
        token=f'SCIEFIG_VECTOR_{self.prefix}_{ix}'
        source_root=_clean_source(data,prefix)
        transform=painter.worldTransform()
        target_clip=target.intersected(painter.clipBoundingRect()) if painter.hasClipping() else target
        if target_clip.isEmpty():
            return
        x,y,w,h=crop
        x0=source.x()+x*source.width();y0=source.y()+y*source.height()
        sx=target.width()/(w*source.width());sy=target.height()/(h*source.height())
        placement=ET.Element(tag('g'),transform='matrix('+fields(transform.m11(),transform.m12(),transform.m21(),
                                                                  transform.m22(),transform.dx(),transform.dy())+')')
        placement.set('opacity',number(painter.opacity()))
        if crop!=(0.,0.,1.,1.) or target_clip!=target:
            defs=ET.SubElement(placement,tag('defs'))
            clip=ET.SubElement(defs,tag('clipPath'),id=prefix+'_clip',clipPathUnits='userSpaceOnUse')
            ET.SubElement(clip,tag('rect'),rect_attrs(target_clip))
            # Qt's display SVG backend ignores clipPath; the equivalent mask
            # preserves the same boundary when this SVG is re-imported.
            mask=ET.SubElement(defs,tag('mask'),{**rect_attrs(target_clip),'id':prefix+'_mask',
                                  'maskUnits':'userSpaceOnUse','maskContentUnits':'userSpaceOnUse','mask-type':'luminance'})
            ET.SubElement(mask,tag('rect'),{**rect_attrs(target_clip),'fill':'white','stroke':'none'})
            clipped=ET.SubElement(placement,tag('g'),{'clip-path':f'url(#{prefix}_clip)','mask':f'url(#{prefix}_mask)'})
        else:
            clipped=placement
        inherited={'fill':'black','stroke':'none','color':'black','font-family':'sans-serif','font-size':'16'}
        skip={'id','viewBox','x','y','width','height','version','baseProfile','preserveAspectRatio','transform'}
        inherited.update({k:v for k,v in source_root.attrib.items() if local(k) not in skip})
        mapping=ET.SubElement(clipped,tag('g'),{'id':prefix,**inherited,
                      'transform':'matrix('+fields(sx,0,0,sy,target.x()-x0*sx,target.y()-y0*sy)+')'})
        if source_root.get('id') or source_root.get('transform'):
            style={}
            if source_root.get('id'):style['id']=source_root.get('id')
            if source_root.get('transform'):style['transform']=source_root.get('transform')
            payload=ET.SubElement(mapping,tag('g'),style)
        else:payload=mapping
        payload.extend(source_root)
        self.fragments[token]=placement
        painter.save()
        painter.resetTransform()
        painter.setClipping(False)
        painter.setOpacity(1.)
        painter.setPen(QColor('black'))
        painter.drawText(QPointF(1,12),token)
        painter.restore()

    def finish(self,qt_bytes,physical_size=None):
        root=ET.fromstring(qt_bytes)
        root.set('version','1.1')
        root.attrib.pop('baseProfile',None)
        used=set()
        for parent in root.iter():
            for index,child in enumerate(list(parent)):
                if child.tag==tag('text'):
                    label=''.join(child.itertext())
                    if label in self.fragments:
                        if label in used:raise RuntimeError('Repeated paint marker while composing SVG.')
                        used.add(label)
                        parent.remove(child)
                        parent.insert(index,self.fragments[label])
        if used!=self.fragments.keys():
            raise RuntimeError('A vector placement was not serialized. No SVG was written.')
        if physical_size is not None:
            width,height=physical_size
            root.set('width',f'{width:g}mm')
            root.set('height',f'{height:g}mm')
        return ET.tostring(root,encoding='utf-8',xml_declaration=True)
