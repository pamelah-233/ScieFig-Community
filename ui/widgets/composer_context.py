from PyQt6.QtCore import Qt, QObject, QSize
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import (QDialog,QFrame,QVBoxLayout,QHBoxLayout,QToolButton,QMenu,
    QLabel,QWidget,QPushButton,QGraphicsView,QGraphicsScene,QMessageBox)
from ui.labels import label as L
from ui.widgets.composer_export_inspection import composite_text_size
from ui.widgets.composer_tool_icons import composer_tool_icon
from core.composer_page import bounds, intersects


class ComposerContext(QObject):
    def __init__(self,w,format_section,geometry_title,rotation_label):
        super().__init__(w)
        self.w=w
        self.page=w.arrangement.page
        self.format=format_section
        self.geometry_title=geometry_title
        self.rotation_label=rotation_label
        self.mode=None
        self.zoom=w.canvas.zoom_controls
        self.scale_box=QWidget()
        layout=QVBoxLayout(self.scale_box)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(5)
        seg=QFrame()
        seg.setObjectName('ComposerSegmentedBar')
        row=QHBoxLayout(seg)
        row.setContentsMargins(2,2,2,2)
        row.setSpacing(2)
        row.setObjectName('ComposerScalePresets')
        layout.addWidget(seg)
        self.percent={}
        for value in (50,75,100,125):
            button=w.arrangement._button(f'{value}%',f'{value}%',lambda v=value:self.resize(v),True)
            button.setObjectName('ComposerSegButton')
            button.setFixedHeight(23)
            self.percent[value]=button
            row.addWidget(button,1)
        self.feedback=QLabel()
        self.feedback.setObjectName('ComposerWarnCallout')
        self.feedback.setWordWrap(True)
        layout.addWidget(self.feedback)
        geo=w.geometry_section.layout()
        geo.insertWidget(1,self.scale_box)
        self.name=QWidget()
        name_row=QHBoxLayout(self.name)
        name_row.setContentsMargins(0,0,0,0)
        name_row.addWidget(w.asset_name_label)
        name_row.addWidget(w.name_field,1)
        geo.insertWidget(2,self.name)
        self.shortcut=QPushButton()
        self.shortcut.setObjectName('ComposerArrangeButton')
        self.shortcut.clicked.connect(lambda:self.resize(100 if self.shortcut.property('restore') else 50))
        w.revision_bar.layout().addWidget(self.shortcut)
        self.display=QToolButton()
        self.display.setObjectName('ComposerMenuButton')
        self.display.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu=QMenu(self.display)
        self.shelf_menu=QMenu(menu)
        self.pages_menu=QMenu(menu)
        self.display.setMenu(menu)
        menu.aboutToShow.connect(self.populate)
        self.toggles=[w.guides,w.origin_toggle,w.typography_check,self.zoom.contains_button]
        for widget in self.toggles:
            widget.toggled.connect(self.update_count)
        self.preview_button=w._button('预览',self.preview)
        self.export=w._button('导出',w.canvas.export_requested.emit)
        self.export.setProperty('composerPrimary', True)
        w.preflight_button.setProperty('composerPrimary', False)
        w.preflight_button.setProperty('composerMagic', True)
        for widget in (w.snap_toggle,self.display,self.preview_button,w.preflight_button,self.export):
            w.command_layout.addWidget(widget)
            widget.setFixedHeight(26)
        w.command_layout.setSpacing(3)
        self.zoom.layout().setSpacing(1)
        self.zoom.fit_button.hide()
        self.zoom.zoom_label.setToolTip(L('只缩放视图，不改变成稿尺寸','View only. Does not resize artwork.'))
        w.canvas.scene_rendered.connect(self.after_render)

    def after_render(self):
        if self.w.canvas.project:
            self.sync(self.w.canvas.scene.selectedItems())

    def update_count(self):
        self.display.setText(L('显示选项','Display')+f' ({sum(b.isChecked() for b in self.toggles)})')

    def populate(self):
        w=self.w
        menu=self.display.menu()
        menu.clear()
        for zh,en,slot in [('适合窗口','Fit page',self.zoom.fit_button.click),
                           ('适合宽度','Fit width',w.canvas.fit_to_width),
                           ('视图 100%','View 100%',lambda:w.canvas.zoom_by(1/max(.001,w.canvas.view.transform().m11()))),
                           ('专注模式','Focus',w.toggle_focus)]:
            menu.addAction(L(zh,en),slot)
        menu.addSeparator()
        for b,(zh,en) in zip(self.toggles,[('页边距参考线','Margins'),('来源角标','Sources'),
                                    ('成稿字号检查','Check type sizes'),('完全框住才选','Fully enclosed only')]):
            act=menu.addAction(L(zh,en))
            act.setCheckable(True)
            act.setChecked(b.isChecked())
            act.triggered.connect(b.setChecked)
        sub=self.shelf_menu
        sub.clear()
        sub.setTitle(L('素材库位置','Asset shelf'))
        menu.addMenu(sub)
        for mode,btn in w.asset_mode_buttons.items():
            action=sub.addAction(btn.text(),btn.click)
            action.setCheckable(True)
            action.setChecked(mode==w._assets_mode)
        sub=self.pages_menu
        sub.clear()
        sub.setTitle(L('页面管理','Pages'))
        menu.addMenu(sub)
        for zh,en,b in [('新增页面','New page',w.add_page_button),('删除本页','Delete page',w.delete_page_button),
                        ('自定义尺寸','Page size',w.page_button),('横竖互换','Rotate page',w.flip_btn)]:
            sub.addAction(L(zh,en),b.click).setEnabled(b.isEnabled())
        menu.addAction(L('框选通用对象','Box select objects'),self.page.box_objects)
        menu.addAction(L('平移工具','Pan'),lambda:w.activate_tool('pan'))

    def retranslate(self):
        self.update_count()
        self.preview_button.setText(L('预览','Preview'))
        self.export.setText(L('导出','Export'))
        self.w.box_tool.setToolTip(L('框选子图 · 右键选通用对象','Box panels · Right-click for objects'))
        self.w.number_tool.setToolTip(L('点选连号','Click to number'))
        self.w.snap_toggle.setText('')
        self.w.snap_toggle.setIcon(composer_tool_icon('snap'))
        self.w.snap_toggle.setIconSize(QSize(16,16))
        self.w.snap_toggle.setToolTip(L('智能磁吸','Snapping'))
        self.w.snap_toggle.setFixedSize(28,26)
        for action,key in zip(self.w.tool_buttons['arrow'].menu().actions(),('line','rectangle','ellipse')):
            action.setText(self.w.tool_buttons[key].toolTip())

    def resize(self,pct):
        w=self.w
        refs=self.page.cmd.selected()
        if len(refs)!=1 or refs[0].locked:
            return
        r=refs[0]
        width=r.base_w_mm*pct/100
        height=width*r.height_mm/max(.001,r.width_mm)
        target=(r.x_mm,r.y_mm,width,height)
        fig=w.canvas.current_figure()
        if width>r.width_mm and (r.x_mm+width>fig.canvas['width_mm'] or r.y_mm+height>fig.canvas['height_mm'] or
              any(i.visible and i!=r and intersects(target,bounds([i])) for i in fig.panel_refs)):
            if QMessageBox.question(w,L('检查位置','Check position'),
                L('放大后可能超出版面或与其他子图重叠。保留其他图原位并继续？',
                  'This may overlap another panel or the page edge. Keep other panels in place and continue?'))!=QMessageBox.StandardButton.Yes:
                self.after_render()
                return
        w.controller.move_resize(dict(width_mm=width,height_mm=height),avoid=False)
        self.after_render()

    def sync(self,items):
        w=self.w
        p=self.page
        panels=[i.ref for i in items if i.data(0)=='panel_ref']
        label_only=items and all(getattr(i,'annotation',None) and i.annotation.properties.get('role')=='panel_label' for i in items)
        mode=('page' if not items else 'labels' if label_only else 'mixed' if 0<len(panels)<len(items)
              else 'objects' if not panels else 'one' if len(panels)==1 else 'many')
        single=mode=='one'
        many=mode=='many'
        if mode!=self.mode:
            self.mode=mode
            w.advanced_toggle.setChecked(False)
            w._toggle_advanced_tools()
            if hasattr(w,'sidebar'):
                w.sidebar.verticalScrollBar().setValue(0)
        more=w.advanced_toggle.isChecked()
        for widget,visible in [(p.layout_card,mode=='page'),(p.labels_card,mode=='page'),
                (p.local_card,many),(p.offset_card,single or many),(p.rename_btn,single),
                (w.typography_section,mode=='page' or more),(w.revision_section,single or many and w.revision_fov_row.isVisibleTo(w.revision_section)),
                (w.geometry_section,single or mode in ('objects','mixed')),(self.format,mode in ('objects','mixed')),
                (self.name,single),(self.scale_box,single),(self.rotation_label,not single),
                (w.rotation_spin,not single),(w.general_arrange,not single or more)]:
            widget.setVisible(bool(visible))
        self.geometry_title.setText(L('整块缩放与尺寸','Panel scale and size') if single else L('位置与尺寸','Position and size'))
        if not single:
            return
        r=panels[0]
        from PyQt6.QtCore import QSignalBlocker
        for key,spin in w.geometry_fields.items():
            if not spin.hasFocus():
                with QSignalBlocker(spin):
                    spin.setValue(getattr(r,key))
        pct=r.panel_scale*100
        self.geometry_title.setText(L('整块缩放','Panel scale')+f' · {pct:.1f}%')
        self.scale_box.setEnabled(not r.locked)
        w.geometry.setEnabled(not r.locked)
        w.aspect.setVisible(more and not r.internal_layout)
        for value,button in self.percent.items():
            button.setChecked(abs(value-pct)<.05)
        restore=abs(pct-50)<.05
        self.shortcut.setProperty('restore',restore)
        self.shortcut.setText('100%' if restore else '50%')
        self.shortcut.setEnabled(not r.locked)
        self.shortcut.setVisible(not w.revision.crop_uid)
        small=composite_text_size(r) if r.internal_layout else None
        panel=w.canvas.project.get_panel(r.panel_uid)
        if not r.internal_layout and panel and panel.panel_type=='external_image':
            path=w.canvas._external_source_path(panel)
            if path and path.suffix.lower()=='.svg' and path.is_file() and w.canvas._plot_payload_for_ref(panel,r) is None:
                from core.composer_page import svg_metrics
                ar,size=svg_metrics(path,path.stat().st_mtime_ns)
                if size:
                    small=size*min(r.width_mm,r.height_mm*ar)
        self.feedback.setVisible(small is not None and small<5)
        if small is not None and small<5:
            hint=L('请放大或双击编辑内部字号。','Enlarge or edit inside.') if r.internal_layout else L('请放大或在源图中调整。','Enlarge or edit at source.')
            self.feedback.setText(L(f'{r.figure_label} · 图内最小字号约 {small:.1f} pt，低于 5 pt。',f'{r.figure_label} · Labels ≈ {small:.1f} pt. ')+hint)

    def preview(self):
        w=self.w
        if not w.canvas.project:
            return
        w.controller.flush_edits()
        proof=QDialog(w)
        proof.setWindowTitle(L('成稿预览 · 只读','Read-only proof'))
        proof.setWindowModality(Qt.WindowModality.ApplicationModal)
        proof.resize(w.window().size()*0.92)
        layout=QVBoxLayout(proof)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)
        view=QGraphicsView()
        view.setStyleSheet('QGraphicsView { background: #191613; border: 0; }')
        scene=QGraphicsScene(proof)
        scene.addPixmap(w.canvas.export_preview(w.export_dpi(),max_width=2400,max_height=2400))
        view.setScene(scene)
        view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        view.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        bar_frame=QFrame()
        bar_frame.setObjectName('ComposerCommandBar')
        bar=QHBoxLayout(bar_frame)
        bar.setContentsMargins(10,6,10,6)
        bar.setSpacing(5)
        hint_lbl=QLabel(L('只读预览 · 拖动平移 · 不可修改工程','Read only · Drag to pan · Editing locked'))
        hint_lbl.setObjectName('ComposerBreadcrumb')
        bar.addWidget(hint_lbl)
        bar.addStretch()
        fit=lambda:view.fitInView(scene.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)
        for name,fn,role in [('−',lambda:view.scale(.8,.8),''),('+',lambda:view.scale(1.25,1.25),''),
                        (L('适窗','Fit'),fit,''),(L('导出','Export'),w.canvas.export_requested.emit,'magic'),
                        (L('返回编辑','Edit'),proof.accept,'primary')]:
            button=QPushButton(name)
            button.setObjectName('ComposerToolbarButton')
            button.setFixedHeight(26)
            if role=='magic':
                button.setProperty('composerMagic',True)
            elif role=='primary':
                button.setProperty('composerPrimary',True)
            button.clicked.connect(lambda _,f=fn:f())
            bar.addWidget(button)
        layout.addWidget(bar_frame)
        layout.addWidget(view,1)
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(0,fit)
        proof.exec()
        proof.deleteLater()
