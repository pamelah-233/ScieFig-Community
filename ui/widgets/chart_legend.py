from PyQt6.QtCore import Qt,QRectF,QPointF,QByteArray,pyqtSignal as Signal
from PyQt6.QtGui import QColor,QFontDatabase
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (QApplication,QWidget,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit,
    QColorDialog,QCheckBox,QToolButton,QLabel,QHBoxLayout,QVBoxLayout,QFormLayout,QSizePolicy)
from ui.labels import label as L


def family_picker(key,actual,select,caption):
    """Share native installed, Matplotlib-renderable families between the chart and its legend."""
    from matplotlib.font_manager import fontManager
    native={f.casefold() for f in QFontDatabase.families()}
    families=sorted({f.name for f in fontManager.ttflist if f.name.casefold() in native},key=str.casefold)
    box=QComboBox();box.setObjectName(key);box.setMinimumWidth(0)
    box.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
    box.addItem(caption,'')
    for name in families:box.addItem(name,name)
    box.setCurrentIndex(max(0,box.findData(actual or '')))
    box.activated.connect(lambda _:select(box.currentData()))
    return box


def color_picker(key,current,select,inherit):
    """One swatch with an adjacent inheritance action; never copy a presentation color to data."""
    w=QWidget();row=QHBoxLayout(w);row.setContentsMargins(0,0,0,0);row.setSpacing(3)
    b=QToolButton();b.setObjectName(key);b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
    clear=QToolButton();clear.setObjectName(key+'_inherit');clear.setText('↶');clear.setToolTip(inherit)
    def show(value):
        b.setText(value or inherit);b.setToolTip(value or inherit);clear.setEnabled(bool(value))
        if value:
            c=QColor(value);ink='#111111' if c.lightness()>138 else 'white'
            b.setStyleSheet('QToolButton{background:'+c.name()+';color:'+ink+';padding:1px 4px;}')
        else:b.setStyleSheet('')
    def pick():
        c=QColorDialog.getColor(QColor(b.text()) if QColor.isValidColorName(b.text()) else QColor('#222222'),w)
        if c.isValid():v=c.name();select(v);show(v)
    def reset():select('');show('')
    b.clicked.connect(pick);clear.clicked.connect(reset);show(current)
    row.addWidget(b);row.addWidget(clear);row.addStretch(1);return w


class ChartPreview(QSvgWidget):
    moved=Signal(float,float)
    def __init__(self,parent=None):
        super().__init__(parent);self.original=b'';self.drag=None
        self.setMouseTracking(True);self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def set_source(self,data,chart=True):
        self.drag=None;self.original=bytes(data) if chart else b''
        self.load(QByteArray(data));self.renderer().setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.unsetCursor()

    def area(self,gid):
        r=self.renderer()
        return r.transformForElement(gid).mapRect(r.boundsOnElement(gid)) if r.elementExists(gid) else QRectF()

    def point_to_svg(self,pos):
        box=self.renderer().viewBoxF();page=QRectF(self.contentsRect())
        if min(box.width(),box.height(),page.width(),page.height())<=0:return QPointF()
        scale=min(page.width()/box.width(),page.height()/box.height())
        return box.center()+(QPointF(pos)-page.center())/scale

    def hit(self,q):
        return self.original and self.area('sciefig_legend_bounds').contains(q)

    def mousePressEvent(self,event):
        q=self.point_to_svg(event.position())
        if event.button()==Qt.MouseButton.LeftButton and self.hit(q):
            box=self.area('sciefig_legend_bounds');axes=self.area('sciefig_legend_axes')
            if not axes.isEmpty():
                self.drag=(q,box,axes,self.renderer().viewBoxF(),event.position())
                self.setCursor(Qt.CursorShape.ClosedHandCursor);event.accept();return
        super().mousePressEvent(event)

    def displacement(self,pos):
        point,box,axes,paper,_=self.drag
        delta=self.point_to_svg(pos)-point
        return QPointF(max(paper.left()-box.left(),min(delta.x(),paper.right()-box.right())),
                       max(paper.top()-box.top(),min(delta.y(),paper.bottom()-box.bottom())))

    def mouseMoveEvent(self,event):
        if self.drag:
            d=self.displacement(event.position())
            change=f'<g id="legend_1" transform="translate({d.x():.6f} {d.y():.6f})">'.encode()
            self.load(QByteArray(self.original.replace(b'<g id="legend_1">',change,1)))
            self.renderer().setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
            event.accept();return
        if self.hit(self.point_to_svg(event.position())):self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:self.unsetCursor()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self,event):
        if self.drag and event.button()==Qt.MouseButton.LeftButton:
            _,box,axes,_,start=self.drag;d=self.displacement(event.position());self.drag=None
            self.set_source(self.original)
            if (event.position()-start).manhattanLength()>=QApplication.startDragDistance():
                x=(box.left()+d.x()-axes.left())/axes.width()
                y=(axes.bottom()-box.top()-d.y())/axes.height()
                self.moved.emit(x,y)
            event.accept();return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self,event):
        if self.drag and event.key()==Qt.Key.Key_Escape:
            self.set_source(self.original);event.accept();return
        super().keyPressEvent(event)


class LegendOptions(QWidget):
    def __init__(self,editor,style):
        super().__init__();self.editor=editor;self.style=style
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(4)
        bar=QHBoxLayout();bar.setContentsMargins(0,0,0,0)
        self.pos=QComboBox();self.pos.setObjectName('layout_legend');self.pos.setMinimumWidth(0)
        self.pos.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        for k,z,en in [('source','自动','Auto'),('upper right','右上','Top right'),('upper left','左上','Top left'),
                       ('lower right','右下','Bottom right'),('lower left','左下','Bottom left'),
                       ('free','自由位置','Free position'),('hide','隐藏','Hide')]:self.pos.addItem(L(z,en),k)
        self.sync_position(); self.pos.currentIndexChanged.connect(self.on_position)
        bar.addWidget(self.pos,1);self.more=QToolButton();self.more.setText(L('编辑','Edit'))
        self.more.setCheckable(True);self.more.setObjectName('layout_legend_edit');bar.addWidget(self.more);layout.addLayout(bar)
        self.detail=QWidget();self.form=QFormLayout(self.detail);self.form.setContentsMargins(0,4,0,2)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.hint=QLabel(L('在预览中拖动图例即可定位。','Drag the legend in the preview.'))
        self.hint.setWordWrap(True);self.form.addRow(self.hint)
        self.series=QComboBox();self.series.setObjectName('legend_series');self.fit(self.series)
        self.alias=QLineEdit();self.alias.setObjectName('layout_legend_alias');self.fit(self.alias)
        self.form.addRow(L('数据系列','Series'),self.series);self.form.addRow(L('显示名称','Display name'),self.alias)
        self.series.currentIndexChanged.connect(self.show_alias);self.alias.editingFinished.connect(self.save_alias)
        self.title=QLineEdit(style.get('layout_legend_title',''));self.title.setObjectName('layout_legend_title');self.fit(self.title)
        self.title.editingFinished.connect(lambda:self.set('layout_legend_title',self.title.text().strip()))
        self.form.addRow(L('图例标题','Legend title'),self.title)
        self.cols=QSpinBox();self.cols.setObjectName('layout_legend_ncols');self.cols.setRange(0,100)
        self.cols.setSpecialValueText(L('横排','One row'));self.cols.setValue(style.get('layout_legend_ncols',1))
        self.cols.setToolTip(L('1 为竖排；2 或更多为多列；0 为横排。','1 is vertical; 2 or more makes columns; 0 is one row.'))
        self.cols.valueChanged.connect(lambda v:self.set('layout_legend_ncols',v));self.form.addRow(L('列数','Columns'),self.cols)
        self.family=family_picker('layout_legend_font_family',style.get('layout_legend_font_family',''),
                                  lambda v:self.set('layout_legend_font_family',v),L('跟随图表','From chart'))
        self.form.addRow(L('字体','Font'),self.family)
        for key,z,en,default,hi,step in [('layout_legend_font_size_pt','字号','Size (pt)',0,48,.5),
                ('layout_legend_columnspacing','列间距','Column gap',2,10,.1),('layout_legend_labelspacing','行间距','Row gap',.5,10,.1)]:
            spin=QDoubleSpinBox();spin.setObjectName(key);spin.setDecimals(1);spin.setRange(0,hi);spin.setSingleStep(step)
            if key.endswith('_pt'):
                spin.setSpecialValueText(L('跟随图表','From chart'));spin.setSuffix(' pt')
            spin.setValue(float(style.get(key,default)));spin.valueChanged.connect(lambda v,k=key:self.set(k,v))
            self.form.addRow(L(z,en),spin)
        self.frame=QCheckBox(L('显示边框','Show border'));self.frame.setObjectName('layout_legend_frame')
        self.frame.setChecked(bool(style.get('layout_legend_frame',False)));self.frame.toggled.connect(lambda v:self.set('layout_legend_frame',v))
        self.form.addRow(self.frame)
        for k,zh,en in [('layout_legend_text_color','文字颜色','Text color'),('layout_legend_edge_color','边框颜色','Border color')]:
            picker=color_picker(k,style.get(k,''),lambda v,key=k:self.set(key,v),L('跟随图表','From chart'))
            if k=='layout_legend_edge_color':
                picker.setEnabled(self.frame.isChecked());self.frame.toggled.connect(picker.setEnabled)
            self.form.addRow(L(zh,en),picker)
        layout.addWidget(self.detail);self.detail.hide()
        self.more.toggled.connect(self.detail.setVisible)
        self.refresh()

    @staticmethod
    def fit(w):
        w.setMinimumWidth(0);w.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
    def set(self,key,v):self.editor.change(self.style,key,v)
    def sync_position(self):
        self.pos.blockSignals(True);self.pos.setCurrentIndex(max(0,self.pos.findData(self.style.get('layout_legend','source'))));self.pos.blockSignals(False)
    def on_position(self,_):
        k=self.pos.currentData()
        if k=='free' and not self.style.get('layout_legend_xy'):
            self.editor.change_fields(self.style,{'layout_legend':'free','layout_legend_xy':[.5,.8]})
        else:self.set('layout_legend',k)
    def refresh(self):
        from core.plotting.layout_result import legend_entries
        entries=legend_entries(self.editor.state)
        existing=[self.series.itemData(i) for i in range(self.series.count())]
        if existing!=[k for k,_ in entries]:
            self.series.blockSignals(True);self.series.clear()
            for k,label in entries:self.series.addItem(label,k)
            self.series.blockSignals(False);self.show_alias()
        self.sync_position()
    def show_alias(self,*_):
        self.alias.setPlaceholderText(self.series.currentText())
        self.alias.setText((self.style.get('layout_legend_aliases') or {}).get(self.series.currentData(),''))
    def save_alias(self):
        k=self.series.currentData();name=self.alias.text().strip()
        if k is None:return
        a=dict(self.style.get('layout_legend_aliases') or {})
        if not name or name==self.series.currentText():a.pop(k,None)
        else:a[k]=name
        self.set('layout_legend_aliases',a)
