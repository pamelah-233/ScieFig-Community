from base64 import b64encode
from copy import deepcopy
import re
from xml.etree import ElementTree as ET
from PyQt6.QtGui import QImage,QColor
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QLabel, QPushButton, QLineEdit, QHBoxLayout, QVBoxLayout,
                             QGridLayout, QFrame, QColorDialog)
from core.models import WesternBlotPanel,FluorescencePanel
from ui.labels import label as L

SVG='{http://www.w3.org/2000/svg}'


class Visual:
    def __init__(self,window,source,item,tmp,width):
        self.window,self.source,self.item,self.tmp,self.width=window,source,item,tmp,width
        self.hint=''
        if isinstance(source,WesternBlotPanel):
            from core.utils.hashing import sha256_file
            for strip in source.data.get('band_strips',[]):
                if strip.get('image_hash') and sha256_file(strip['image_path'])!=strip['image_hash']:
                    raise ValueError(L('条带原图已变化，请先核对来源。','A source strip changed. Verify the image first.'))

    def initial(self):
        draft={}
        if isinstance(self.source,WesternBlotPanel):
            layout=self.source.data['wb_layout']
            draft['bands']=[dict(protein=b.get('protein',''),mw_kda=b.get('mw_kda','')) for b in layout['bands']]
            order=layout.get('display_order',[])
            if sorted(order)!=list(range(len(draft['bands']))):order=list(range(len(draft['bands'])))
            draft['bands']=[dict(draft['bands'][n],source_index=n) for n in order]
            draft['show_kda']=layout.get('show_kda',layout.get('marker_label_side')!='none')
            draft['show_lanes']=layout.get('show_lanes',self.source.data.get('annotations',{}).get('show_lane_labels',True))
            draft['lanes']=[dict(lane=v) for v in layout.get('lane_labels',[])]
            draft['font']=layout.get('style',{}).get('tick_font_pt',6)
            draft['width_mm']=layout.get('result_width_mm',self.width)
            draft['gap']=layout.get('style',{}).get('strip_gap_px',25)
            draft['levels']=deepcopy(layout.get('lane_hierarchy',{}).get('levels',[]))
        elif isinstance(self.source,FluorescencePanel):
            if self.item.export_item_key.startswith('fluorescence_plot:'):
                from ui.controllers.result_editor import records
                row=dict(records(self.source))[self.item.export_item_key]
                draft={'profile':self.item.source_record_id}
                if row.get('plot_type')=='line_profile':
                    draft['profile_style']=deepcopy(row.get('style',{}))
                return draft
            img=self.source.active_image()
            from core.plotting.fluoro_render import RGB_COMPOSITE_MODE, rgb_interpretation_mode
            self.composite = rgb_interpretation_mode(img) == RGB_COMPOSITE_MODE
            draft['layout_mode']='merge_only' if self.composite else img.get('layout_mode','merge_split')
            draft['enabled']=any(b.get('enabled',True) for b in img.get('layout_scale_bars',[])) or bool(img.get('scale_bar',{}).get('enabled'))
            draft['manual']=float(img.get('scale_bar',{}).get('manual_um_per_px') or 0)
            draft['bars']=[dict(length=s.get('template',{}).get('label_length_um',img.get('layout_scale_bar_template',{}).get('label_length_um',50))) for s in img.get('layout_scale_bars',[])]
            draft['length']=img.get('scale_bar',{}).get('length_um',50)
        elif self.item.export_item_key in ('source_image','measurement_overlay'):
            key=self.item.export_item_key+':'+self.item.source_record_id
            measurement = self.source.measurement_by_uuid(self.item.source_record_id) if self.item.export_item_key=='measurement_overlay' else None
            self.image_uid = measurement['image_uid'] if measurement else self.item.source_record_id
            kind = 'ihc_layout' if 'ihc_images' in self.source.data else 'brightfield_layout'
            from core.layout_scale_bar import layout_scale_state_for_target
            legacy = layout_scale_state_for_target(self.source.data.get(kind,{}).get('scale_bars',[]),self.image_uid)
            draft['image_scale']=deepcopy(self.source.data.get('result_scales',{}).get(key) or legacy or {})
            draft['image_scale'].setdefault('target_id',self.image_uid)
            draft['image_scale'].setdefault('enabled',False)
            draft['image_scale'].setdefault('template',{})
            draft['image_result']=key
            draft['width_mm']=self.source.data.get('result_widths',{}).get(key,85)
        return draft

    def controls(self,d):
        s=d.state
        if 'bands' in s:
            # Card 1: WB bands & molecular weight (compact 1-row-per-band layout matching V2 reference)
            band_card, band_lay = d.make_card(
                L('WB 条带与分子量', 'WB bands & kDa'),
                L('按条带顺序','Strip order'),
                accent=True,
            )
            hdr = QHBoxLayout()
            hdr.setContentsMargins(24, 0, 0, 0)
            hdr.setSpacing(6)
            h1 = QLabel(L('蛋白名', 'Protein')); h1.setObjectName('ResultEditorFieldLabel')
            h2 = QLabel('kDa'); h2.setObjectName('ResultEditorFieldLabel'); h2.setFixedWidth(68)
            hdr.addWidget(h1, 1)
            hdr.addWidget(h2)
            band_lay.addLayout(hdr)
            for i, b in enumerate(s['bands'], 1):
                row = QHBoxLayout()
                row.setContentsMargins(0, 0, 0, 0)
                row.setSpacing(6)
                idx_badge = QLabel(str(i))
                idx_badge.setObjectName('ResultIndexBadge')
                idx_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                idx_badge.setFixedSize(20, 24)
                p_edit = d._make_line_widget(b, 'protein')
                mw_edit = d._make_line_widget(b, 'mw_kda')
                mw_edit.setFixedWidth(68)
                mw_edit.setPlaceholderText('kDa')
                row.addWidget(idx_badge)
                row.addWidget(p_edit, 1)
                row.addWidget(mw_edit, 1)
                row.setStretch(1, 3)
                row.setStretch(2, 1)
                def shift(index,delta):
                    bands=deepcopy(s['bands'])
                    bands.insert(index+delta,bands.pop(index))
                    d.change(s,'bands',bands)
                    d.rebuild()
                for delta,glyph in [(-1,'↑'),(1,'↓')]:
                    arrow=QPushButton(glyph)
                    arrow.setFixedSize(24,24)
                    arrow.setStyleSheet('min-width:24px;max-width:24px;padding:0;font-size:15px;')
                    arrow.setEnabled(0<=i-1+delta<len(s['bands']))
                    arrow.clicked.connect(lambda _,n=i-1,step=delta:shift(n,step))
                    row.addWidget(arrow)
                band_lay.addLayout(row)
            d.card_layout.addWidget(band_card)

            # Card 2: Typography & strip gap (2-column compact row)
            metric_card, metric_lay = d.make_card(L('栏宽与条带间距', 'Width and gap'))
            mgrid = QGridLayout()
            mgrid.setContentsMargins(0, 0, 0, 0)
            mgrid.setHorizontalSpacing(8)
            mgrid.setVerticalSpacing(4)
            ml1 = QLabel(L('成稿宽 mm', 'Width mm') if d.studio else L('文字 pt','Text pt')); ml1.setObjectName('ResultEditorFieldLabel')
            ml2 = QLabel(L('条带间距 px', 'Strip gap px')); ml2.setObjectName('ResultEditorFieldLabel')
            mgrid.addWidget(ml1, 0, 0)
            mgrid.addWidget(ml2, 0, 1)
            mgrid.addWidget(d._make_number_widget(s, 'width_mm', 85, 20, 300, 1) if d.studio
                            else d._make_number_widget(s,'font',6,3,36,1),1,0)
            mgrid.addWidget(d._make_number_widget(s, 'gap', 25, 0, 250, 1), 1, 1)
            if d.studio:
                mgrid.addWidget(QLabel(L('文字 pt','Text pt')),2,0)
                mgrid.addWidget(d._make_number_widget(s,'font',6,3,36,1),2,1)
            from PyQt6.QtWidgets import QCheckBox
            for col,(key,title) in enumerate([('show_kda',L('显示 kDa','Show kDa')),('show_lanes',L('显示泳道名','Lane labels'))]):
                toggle=QCheckBox(title)
                toggle.setChecked(s.get(key,True))
                toggle.toggled.connect(lambda flag,k=key:d.change(s,k,flag))
                mgrid.addWidget(toggle,3,col)
            metric_lay.addLayout(mgrid)
            d.card_layout.addWidget(metric_card)

            # Card 3: Lane labels (compact grid)
            if s.get('lanes'):
                lane_card, lane_lay = d.make_card(L('泳道编号', 'Lane labels'), f"{len(s['lanes'])} " + L('泳道', 'lanes'))
                lgrid = QGridLayout()
                lgrid.setContentsMargins(0, 0, 0, 0)
                lgrid.setHorizontalSpacing(6)
                lgrid.setVerticalSpacing(5)
                cols = 2 if len(s['lanes']) > 3 else len(s['lanes'])
                for i, b in enumerate(s['lanes']):
                    r, c = (i // cols) * 2, i % cols
                    ll = QLabel(f"L{i+1}")
                    ll.setObjectName('ResultEditorFieldLabel')
                    lgrid.addWidget(ll, r, c)
                    lgrid.addWidget(d._make_line_widget(b, 'lane'), r + 1, c)
                lane_lay.addLayout(lgrid)
                d.card_layout.addWidget(lane_card)

            # Card 4: Condition rows & group brackets
            if s.get('lanes') or s.get('levels'):
                hier_card, hier_lay = d.make_card(L('处理条件与分组括号', 'Conditions & group brackets'))
                from PyQt6.QtWidgets import QInputDialog
                def add_level(condition):
                    levels=deepcopy(s['levels'])
                    level=max((int(row.get('level',0)) for row in levels),default=0)+1
                    count=len(s['lanes'])
                    if condition:
                        levels.append(dict(type='condition_row',level=level,row_label='',values=['']*count))
                    else:
                        first,ok=QInputDialog.getInt(d,'WB',L('起始泳道','First lane'),1,1,count)
                        if not ok:return
                        last,ok=QInputDialog.getInt(d,'WB',L('结束泳道','Last lane'),count,first,count)
                        if not ok:return
                        levels.append(dict(level=level,groups=[dict(label='',lane_start=first,lane_end=last,show_bracket=True)]))
                    d.change(s,'levels',levels)
                    d.rebuild()
                    d.scroll.verticalScrollBar().setValue(d.scroll.verticalScrollBar().maximum())
                actions=QHBoxLayout()
                for flag,caption in [(True,L('＋ 处理行','＋ Condition')),(False,L('＋ 分组括号','＋ Bracket'))]:
                    add=QPushButton(caption)
                    add.setObjectName('ResultEditorSubBtn')
                    add.setEnabled(bool(s['lanes']))
                    add.clicked.connect(lambda checked=False,flag=flag:add_level(flag))
                    actions.addWidget(add)
                hier_lay.addLayout(actions)
                def remove_level(i):
                    d.change(s,'levels',s['levels'][:i]+s['levels'][i+1:])
                    d.rebuild()
                for layer_index,layer in enumerate(s['levels']):
                    remove=QPushButton(L('移除本层','Remove level'))
                    remove.setObjectName('ResultEditorMiniBtn')
                    remove.clicked.connect(lambda checked=False,i=layer_index:remove_level(i))
                    hier_lay.addWidget(remove)
                    if layer.get('type') == 'condition_row':
                        cond_box = QFrame()
                        cond_box.setObjectName('ResultNoteItem')
                        clay = QVBoxLayout(cond_box)
                        clay.setContentsMargins(8, 7, 8, 7)
                        clay.setSpacing(6)
                        top = QHBoxLayout()
                        top.setSpacing(6)
                        tl = QLabel(L('处理行', 'Condition'))
                        tl.setObjectName('ResultEditorFieldLabel')
                        top.addWidget(tl)
                        top.addWidget(d._make_line_widget(layer, 'row_label'), 1)
                        clay.addLayout(top)
                        vals = layer.get('values', [])
                        if vals:
                            vgrid = QGridLayout()
                            vgrid.setContentsMargins(0, 0, 0, 0)
                            vgrid.setHorizontalSpacing(5)
                            vgrid.setVerticalSpacing(3)
                            vcols = min(len(vals), 4)
                            for i, v in enumerate(vals):
                                r, c = (i // vcols) * 2, i % vcols
                                vl = QLabel(f'L{i+1}')
                                vl.setObjectName('ResultEditorFieldLabel')
                                vl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                                edit = QLineEdit(str(v))
                                edit.setFixedHeight(25)
                                edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
                                def change(value, layer=layer, i=i):
                                    next_vals = list(layer['values'])
                                    next_vals[i] = value
                                    d.change(layer, 'values', next_vals)
                                edit.textEdited.connect(change)
                                vgrid.addWidget(vl, r, c)
                                vgrid.addWidget(edit, r + 1, c)
                            clay.addLayout(vgrid)
                        hier_lay.addWidget(cond_box)
                    for g in layer.get('groups', []):
                        grow = QHBoxLayout()
                        grow.setSpacing(6)
                        span = QLabel(f"L{g['lane_start']}–L{g['lane_end']}")
                        span.setObjectName('ResultIndexBadge')
                        span.setAlignment(Qt.AlignmentFlag.AlignCenter)
                        span.setFixedHeight(24)
                        span.setMinimumWidth(48)
                        grow.addWidget(span)
                        grow.addWidget(d._make_line_widget(g, 'label'), 1)
                        hier_lay.addLayout(grow)
                d.card_layout.addWidget(hier_card)

        if 'layout_mode' in s:
            fl_card, fl_lay = d.make_card(
                L('免疫荧光通道与比例尺', 'Fluorescence layout & scale bar'),
                'fluorescence_layout',
                accent=True,
            )
            if d.studio:
                back=QPushButton(L('← 返回通道步骤','← Back to channels'))
                back.clicked.connect(lambda:self.window.workflow_ui.buttons['fluoro'][1].click())
                fl_lay.addWidget(back)
            if not getattr(self,'composite',False) and s['layout_mode'] in ('merge_only', 'merge_split'):
                mrow = QHBoxLayout()
                mrow.setSpacing(8)
                ml = QLabel(L('通道布局', 'Channels'))
                ml.setObjectName('ResultEditorFieldLabel')
                mrow.addWidget(ml)
                mrow.addWidget(d._make_combo_widget(
                    s, 'layout_mode', ['merge_split', 'merge_only'],
                    [L('分通道 + 合并图', 'Split + Merge'), L('仅合并图', 'Merge only')],
                ), 1)
                fl_lay.addLayout(mrow)
            from PyQt6.QtWidgets import QCheckBox
            enabled=QCheckBox(L('显示标定比例尺','Show calibrated scale'))
            enabled.setChecked(s.get('enabled',False))
            enabled.toggled.connect(lambda flag:d.change(s,'enabled',flag))
            fl_lay.addWidget(enabled)
            fl_lay.addWidget(QLabel(L('手动标定 μm/px（0 使用图像标定）','Manual µm/px (0 uses metadata)')))
            manual=d._make_number_widget(s,'manual',0,0,10000,.01)
            manual.setDecimals(6)
            fl_lay.addWidget(manual)
            bars = s['bars'] or [s]
            bgrid = QGridLayout()
            bgrid.setContentsMargins(0, 2, 0, 0)
            bgrid.setHorizontalSpacing(8)
            bgrid.setVerticalSpacing(4)
            for i, b in enumerate(bars):
                r, c = (i // 2) * 2, i % 2
                bl = QLabel(f"{L('比例尺', 'Scale bar')} {i+1} (µm)")
                bl.setObjectName('ResultEditorFieldLabel')
                bgrid.addWidget(bl, r, c)
                bgrid.addWidget(d._make_number_widget(b, 'length', 50, .01, 100000), r + 1, c)
            fl_lay.addLayout(bgrid)
            d.card_layout.addWidget(fl_card)

        if 'image_result' in s:
            card,body=d.make_card(L('图像结果','Image result'),accent=True)
            body.addWidget(QLabel(L('成稿宽度 mm','Width mm')))
            body.addWidget(d._make_number_widget(s,'width_mm',85,10,300,1))
            from PyQt6.QtWidgets import QCheckBox
            scale=s['image_scale']
            enabled=QCheckBox(L('显示标定比例尺','Show calibrated scale'))
            enabled.setChecked(scale['enabled'])
            enabled.toggled.connect(lambda flag:d.change(scale,'enabled',flag))
            body.addWidget(enabled)
            body.addWidget(QLabel(L('长度 μm','Length µm')))
            body.addWidget(d._make_number_widget(scale['template'],'label_length_um',50,.01,100000))
            body.addWidget(QLabel(L('手动标定 μm/px（0 使用图像标定）','Manual µm/px (0 uses metadata)')))
            scale['manual_um_per_px']=scale.get('manual_um_per_px') or 0
            body.addWidget(d._make_number_widget(scale,'manual_um_per_px',0,0,10000,.01))
            msg=QLabel(L('保留原始比例和像素。检测设置请在测量步骤调整。','Original pixels and aspect ratio. Adjust detection in Measurement.'))
            msg.setWordWrap(True)
            body.addWidget(msg)
            d.card_layout.addWidget(card)
        if 'profile' in s:
            card,body=d.make_card(L('测量结果','Measurements'))
            if 'profile_style' in s:
                style=s['profile_style']
                for key,title in [('profile_title',L('标题','Title')),('profile_x',L('横轴','X axis')),('profile_y',L('纵轴','Y axis')),('font_family',L('字体','Font'))]:
                    body.addWidget(QLabel(title))
                    body.addWidget(d._make_line_widget(style,key))
                body.addWidget(QLabel(L('字号 pt','Text pt')))
                body.addWidget(d._make_number_widget(style,'profile_pt',8,3,48))
                body.addWidget(QLabel(L('线宽','Line width')))
                body.addWidget(d._make_number_widget(style,'line_width',1.2,.1,10,.1))
            info=QLabel(L('曲线来自原始测量。请在分析步骤调整测量参数。','Edit measurements in Analysis.'))
            info.setWordWrap(True)
            body.addWidget(info)
            d.card_layout.addWidget(card)
        if d.studio is None:d.notes(s)

    def apply(self,model,s):
        if 'image_result' in s:
            model.data.setdefault('result_scales',{})[s['image_result']]=deepcopy(s['image_scale'])
            model.data.setdefault('result_widths',{})[s['image_result']]=s['width_mm']
        if 'bands' in s:
            from core.constants import WB_STEP_LAYOUT
            if model is not self.source:model.data['wb_active_step']=WB_STEP_LAYOUT
            layout=model.data['wb_layout']
            if len(layout['bands'])!=len(s['bands']):raise ValueError(L('条带数量已变，请重新打开结果。','The strip count changed. Reopen this result.'))
            layout['display_order']=[b.get('source_index',i) for i,b in enumerate(s['bands'])]
            layout.update(show_kda=s.get('show_kda',True),show_lanes=s.get('show_lanes',True))
            for n,delta in zip(layout['display_order'],s['bands']):
                layout['bands'][n].update(protein=delta['protein'],mw_kda=delta['mw_kda'])
            layout['lane_labels']=[b['lane'] for b in s['lanes']]
            layout.setdefault('lane_hierarchy',{})['total_lanes']=len(s['lanes'])
            layout.setdefault('lane_hierarchy',{})['levels']=deepcopy(s['levels'])
            layout.setdefault('style',{}).update(tick_font_pt=float(s['font']),strip_gap_px=int(s['gap']))
            if 'width_mm' in s:layout['result_width_mm']=s['width_mm']
        if 'profile_style' in s:
            from ui.controllers.result_editor import records
            dict(records(model))[self.item.export_item_key]['style']=deepcopy(s['profile_style'])
        if 'layout_mode' in s:
            img=model.active_image()
            img['layout_mode']=s['layout_mode']
            config=img.setdefault('scale_bar',{})
            if 'enabled' in s:
                config['enabled']=s['enabled']
                config['manual_um_per_px']=s.get('manual') or None
                states=img.setdefault('layout_scale_bars',[])
                for bar in states:
                    bar['enabled']=s['enabled']
                    if s.get('manual'):bar['manual_um_per_px']=s['manual']
                target=s['layout_mode']+':merge'
                if s['enabled'] and not any(b.get('target_id')==target for b in states):
                    states.append(dict(target_id=target,enabled=True,manual_um_per_px=s.get('manual') or None,
                                      template={'label_length_um':s.get('length',50)}))
                if not s['bars']:
                    for bar in states:bar.setdefault('template',{})['label_length_um']=s.get('length',50)
            if s['bars']:
                for bar,setting in zip(img.get('layout_scale_bars',[]),s['bars']):
                    bar.setdefault('template',{})['label_length_um']=setting['length']
            else:img.setdefault('scale_bar',{})['length_um']=s['length']
    def __call__(self,s):
        model=deepcopy(self.source)
        self.apply(model,s)
        if self.window.results.active():self.width=s.get('width_mm',self.width)
        if 'profile' in s:
            from ui.controllers.result_editor import records
            row=dict(records(model))[self.item.export_item_key]
            data=self.window.fluoro_workspace.canvas.render_layout_plot_record_svg(row,300,200)
            path=self.tmp/'profile.svg'
            path.write_bytes(data)
        else:
            path=self.window._render_composer_source_visual(model,self.item,self.tmp/'preview',vector_layout=True)
        if not path:raise ValueError(L('无法生成结果图','Cannot render source'))
        if path.suffix=='.svg':
            root=ET.fromstring(path.read_bytes())
            x,y,w,h=map(float,root.get('viewBox').replace(',',' ').split())
            if 'bands' in s:
                from core.composer_publication import _svg_text
                sizes=_svg_text(root,self.width,self.width*h/w)
                if sizes:
                    pts=min(v[0] for v in sizes)
                    self.hint=f'{self.width:g} mm · '+L('按当前栏宽最小字号 ','Minimum at panel width ')+f'{pts:.1f} pt'+(' ⚠ < 5 pt' if pts<5 else '')
        else:
            image=QImage(str(path))
            x=y=0
            w,h=image.width(),image.height()
            if s.get('image_scale',{}).get('enabled'):
                from core.layout_scale_bar import resolve_native_layout_scale_bar,apply_native_image_scale_overlay
                record=next(i for i in model.images() if i['uid']==self.image_uid)
                opts=dict(target_id=self.image_uid,native_width_px=w,native_height_px=h,
                          states=[s['image_scale']],source_metadata=record.get('metadata'),
                          measurement_scale=record.get('measurement_scale_bar'))
                if not resolve_native_layout_scale_bar(**opts).get('um_per_px'):
                    raise ValueError(L('请先填写图像标定。','Enter a pixel calibration first.'))
                image=apply_native_image_scale_overlay(image,**opts)
                if not image.save(str(path),'PNG'):raise OSError(str(path))
            if w*h>16000000 and not self.window.results.active():
                raise ValueError(L('栅格结果过大，请在来源工作台编辑后原位换图。','Edit this large raster in its source workspace.'))
            root=ET.Element(SVG+'svg',width=str(w),height=str(h),viewBox=f'0 0 {w} {h}')
            node=ET.SubElement(root,SVG+'image',width=str(w),height=str(h))
            node.set('{http://www.w3.org/1999/xlink}href','data:image/png;base64,'+b64encode(path.read_bytes()).decode())
        if self.window.results.active() and 'width_mm' in s:
            root.set('width',f'{self.width}mm')
            root.set('height',f'{self.width*h/w}mm')
        for note in s.get('layout_notes',[]):
            node=ET.SubElement(root,SVG+'text',x=str(x+w*note['x']),y=str(y+h*(1-note['y'])))
            node.set('font-size',str(note['size']*w*25.4/(72*self.width)))
            node.set('text-anchor','middle')
            node.set('fill','#222222')
            node.text=note['text']
        return serialize(root)


def serialize(root):
    ET.register_namespace('', 'http://www.w3.org/2000/svg')
    ET.register_namespace('xlink','http://www.w3.org/1999/xlink')
    return ET.tostring(root,encoding='utf-8')


class Appearance:
    @property
    def hint(self):
        return L('仅编辑 SVG 中已有的文字、纯色和线宽。内嵌影像只读。','Only existing text, solid colors and lines. Embedded images are read-only.')
    def __init__(self,path):
        self.root=ET.fromstring(path.read_bytes())
        if self.root.tag not in (SVG+'svg','svg'):raise ValueError(L('无法读取 SVG 图像。','Cannot read the SVG image.'))

    def grouped_data(self):
        import json
        from core.plotting.chart_kinds import validate_plot_payload
        from math import isfinite
        for node in self.root.iter():
            if node.tag not in ('metadata',SVG+'metadata'):continue
            try:
                data=json.loads(node.text or '')
                if not isinstance(data,dict):continue
                plot=validate_plot_payload(data.get('plot_payload',data))
                if plot['family']!='grouped' or plot['chart_kind'] not in ('line','bar','bar_dot'):continue
                rows=plot['statistics_result']['plot_data']
                if not rows or not isinstance(rows,list) or any(not isinstance(r,dict)
                    or not isinstance(r.get('group'),str) or not r['group'].strip()
                    or type(r.get('value')) not in (int,float) or not isfinite(r['value']) for r in rows):continue
                plot['statistics_result']=dict(plot_data=rows,comparisons=[])
                plot['source_module']='external'
                plot['style']={}
                plot.pop('group_order',None)
                return plot
            except (KeyError,ValueError,TypeError,OverflowError):continue

    def initial(self):
        fields=[]
        for i,node in enumerate(self.root.iter()):
            tag=node.tag.rsplit('}',1)[-1]
            if tag in ('image','metadata','script','style'):continue
            if tag in ('text','tspan') and (node.text or '').strip():
                fields.append(dict(i=i,key='text',value=node.text))
            for key in ('fill','stroke','stroke-width'):
                val=node.get(key,'')
                if (key=='stroke-width' and re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',val)) or (key!='stroke-width' and QColor(val).isValid()):
                    fields.append(dict(i=i,key=key,value=val))
        if not fields:raise ValueError(L('没有可直接编辑的文字、纯色或线宽。','No editable text, color or width.'))
        return dict(fields=fields)

    def controls(self,d):
        warn_card, warn_lay = d.make_card(L('外部 SVG · 仅外观边界', 'External SVG · Appearance only'), warn=True)
        wtxt = QLabel(L('当前仅开放已有矢量文字、纯色与线宽编辑；内嵌位图保持只读，不改动图型或数据语义。',
                        'Only existing vector text, solid colors, and stroke widths can be edited. Embedded rasters stay read-only.'))
        wtxt.setObjectName('ResultEditorWarnBody')
        wtxt.setWordWrap(True)
        warn_lay.addWidget(wtxt)
        d.card_layout.addWidget(warn_card)

        text_fields = [f for f in d.state['fields'] if f['key'] == 'text']
        color_fields = [f for f in d.state['fields'] if f['key'] in ('fill', 'stroke')]
        width_fields = [f for f in d.state['fields'] if f['key'] == 'stroke-width']

        if text_fields:
            tcard, tlay = d.make_card(L('矢量文字', 'Vector text'), f"{len(text_fields)} " + L('项', 'items'))
            for f in text_fields:
                row = QHBoxLayout()
                row.setSpacing(6)
                badge = QLabel(f"#{f['i']}")
                badge.setObjectName('ResultIndexBadge')
                badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                badge.setFixedSize(30, 24)
                row.addWidget(badge)
                row.addWidget(d._make_line_widget(f, 'value'), 1)
                tlay.addLayout(row)
            d.card_layout.addWidget(tcard)

        if color_fields:
            ccard, clay = d.make_card(L('填充与描边颜色', 'Fill & stroke colors'), L('点色块选色', 'Click swatch'))
            for f in color_fields:
                row = QHBoxLayout()
                row.setSpacing(6)
                role_txt = L('填充', 'fill') if f['key'] == 'fill' else L('描边', 'stroke')
                tag = QLabel(f"#{f['i']} · {role_txt}")
                tag.setObjectName('ResultEditorFieldLabel')
                tag.setFixedWidth(68)
                val_str = str(f.get('value', ''))
                swatch = QPushButton()
                swatch.setAutoDefault(False)
                swatch.setFixedSize(26, 26)
                swatch.setToolTip(L('选择颜色', 'Pick color'))
                swatch.setStyleSheet(
                    f'background:{val_str}; border:1px solid #786859; border-radius:5px;'
                )
                edit = d._make_line_widget(f, 'value')
                def _pick(_checked=False, fld=f, sw=swatch, ed=edit):
                    c = QColorDialog.getColor(QColor(str(fld.get('value', '#333333'))), d)
                    if c.isValid():
                        hx = c.name()
                        ed.setText(hx)
                        sw.setStyleSheet(f'background:{hx}; border:1px solid #786859; border-radius:5px;')
                        d.change(fld, 'value', hx)
                def _sync_swatch(txt, sw=swatch):
                    if QColor(txt).isValid():
                        sw.setStyleSheet(f'background:{txt}; border:1px solid #786859; border-radius:5px;')
                swatch.clicked.connect(_pick)
                edit.textEdited.connect(_sync_swatch)
                row.addWidget(tag)
                row.addWidget(swatch)
                row.addWidget(edit, 1)
                clay.addLayout(row)
            d.card_layout.addWidget(ccard)

        if width_fields:
            wcard, wlay = d.make_card(L('线条粗细', 'Stroke widths'))
            wgrid = QGridLayout()
            wgrid.setContentsMargins(0, 0, 0, 0)
            wgrid.setHorizontalSpacing(8)
            wgrid.setVerticalSpacing(4)
            for idx, f in enumerate(width_fields):
                r, c = (idx // 2) * 2, idx % 2
                wl = QLabel(f"#{f['i']} · {L('线宽', 'width')}")
                wl.setObjectName('ResultEditorFieldLabel')
                wgrid.addWidget(wl, r, c)
                wgrid.addWidget(d._make_number_widget(f, 'value', 1, 0, 100, .1), r + 1, c)
            wlay.addLayout(wgrid)
            d.card_layout.addWidget(wcard)

    def __call__(self,s):
        root=deepcopy(self.root)
        nodes=list(root.iter())
        for f in s['fields']:
            node=nodes[f['i']]
            value=str(f['value'])
            if f['key']=='text':node.text=value
            elif f['key']=='stroke-width' or QColor(value).isValid():node.set(f['key'],value)
            else:raise ValueError(L('颜色值无效。','Invalid color.'))
        return serialize(root)
