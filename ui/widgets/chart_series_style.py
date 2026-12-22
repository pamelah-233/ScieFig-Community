from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QComboBox,QDialog,QDialogButtonBox,QDoubleSpinBox,QFormLayout,
                               QLabel,QPushButton,QVBoxLayout)
from ui.labels import label as L
from ui.widgets.chart_legend import color_picker

def edit_series(parent, label, current, color, effective_color, *, bars, points, uniform_bars=False):
    """Return (local series fields, optional explicit color); canceled dialogs never mutate data."""
    dlg=QDialog(parent);dlg.setObjectName('layout_series_dialog')
    dlg.setWindowTitle(L('系列样式','Series style')+' · '+label)
    box=QVBoxLayout(dlg);form=QFormLayout();box.addLayout(form)
    settings=dict(current);chosen=[color]
    inherit=L('跟随图表','From chart')
    def set_value(key,value):
        if value is None or value=='':settings.pop(key,None)
        else:settings[key]=value
    swatch=color_picker('series_color',color,lambda c:chosen.__setitem__(0,c or None),inherit)
    swatch.setToolTip(L('当前配色：','Current color: ')+effective_color)
    form.addRow(L('系列颜色','Series color'),swatch)
    if bars and uniform_bars:
        hint=QLabel(L('当前柱子使用统一颜色。切换到“按组配色”后，系列颜色才用于柱面。',
                      'Bars use a single color. Select Series colors under Bar fill to apply this color to bars.'))
        hint.setObjectName('series_uniform_hint');hint.setWordWrap(True);hint.setMaximumWidth(290)
        form.addRow(hint)
    def choice(key,text,options):
        combo=QComboBox();combo.setObjectName('series_'+key);combo.addItem(inherit,None)
        for value,caption in options:combo.addItem(caption,value)
        combo.setCurrentIndex(max(0,combo.findData(settings.get(key))))
        combo.currentIndexChanged.connect(lambda _:set_value(key,combo.currentData()));form.addRow(text,combo)
    if bars:
        choice('bar_fill_pattern',L('柱填充','Bar fill'),[
            ('solid',L('实心','Solid')),('none',L('空心','Hollow')),('/',L('正斜纹 /','Diagonal /')),
            (chr(92),L('反斜纹 ＼','Reverse diagonal')),('x',L('交叉纹 ×','Crosshatch')),('.',L('细点纹 ·','Dotted')),
            ('-',L('横条纹 ─','Horizontal')),('|',L('竖条纹 │','Vertical')),('+',L('方格纹 +','Grid +')),
            ('//',L('密斜纹 //','Dense /')),(chr(92)*2,L('密反斜 ＼＼','Dense \\\\')),('o',L('圆圈纹 ○','Circles'))])
        form.addRow(L('柱边框颜色','Bar edge color'),color_picker('series_bar_edge_color',settings.get('bar_edge_color'),
                    lambda c:set_value('bar_edge_color',c),inherit))
        width=QDoubleSpinBox();width.setObjectName('series_bar_line_width');width.setRange(-.1,6)
        width.setDecimals(2);width.setSingleStep(.1);width.setSpecialValueText(inherit);width.setSuffix(' pt')
        width.setValue(float(settings.get('bar_line_width',-.1)))
        width.valueChanged.connect(lambda v:set_value('bar_line_width',None if v<0 else v))
        form.addRow(L('柱边框粗细','Bar edge width'),width)
    if points:
        choice('point_shape',L('点形','Marker'),[('circle',L('圆形','Circle')),('square',L('方形','Square')),
                                               ('diamond',L('菱形','Diamond'))])
    buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText(L('确定','OK'))
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(L('取消','Cancel'))
    reset=buttons.addButton(L('本组恢复默认','Reset this series'),QDialogButtonBox.ButtonRole.ResetRole)
    reset.setObjectName('series_reset')
    def reset_one():
        settings.clear();chosen[0]=None;dlg.accept()
    reset.clicked.connect(reset_one);buttons.accepted.connect(dlg.accept);buttons.rejected.connect(dlg.reject)
    box.addWidget(buttons)
    return (settings,chosen[0]) if dlg.exec()==QDialog.DialogCode.Accepted else None
