"""Persistent geometry and asset placement for a Composer subpanel."""

from copy import deepcopy
from dataclasses import asdict, dataclass, field
from math import ceil
from pathlib import Path
import re

from core.composer_revision import FULL_FRAME, read_crop

POINT_MM = 25.4 / 72
FONT_FAMILIES = ('Arial', 'Helvetica', 'Times New Roman', 'Calibri', '微软雅黑', '宋体')
CHANNELS = (
    ('DAPI', r'dapi|hoechst|405|blue|ch00|c1'),
    ('488', r'(?:af|alexa(?:fluor)?)?488|gfp|fitc|green|ch01|c2'),
    ('594', r'(?:af|alexa(?:fluor)?)?(?:555|561|568|594)|mcherry|rhodamine|rfp|tritc|cy3|red|ch02|c3'),
    ('647', r'(?:af|alexa(?:fluor)?)?(?:633|640|647)|cy5|far[-_ ]?red|ch03|c4'),
    ('Merge', r'merge|merged|overlay|composite|叠加'),
)
GROUP_ORDER = (
    r'^(?:ctrl|control|wt|sham|nc|veh|vehicle|mock|对照组)',
    r'^(?:model|ko|disease|mi(?=[ -]|\d|$)|lps|模型)',
    r'\blow\b|低', r'\bmid\b|中', r'\bhigh\b|\brescue\b|高',
)
STAINS = (
    ('H&E',r'h\s*&?\s*e|hande|苏木精'), ('Masson',r'masson'), ('Sirius Red',r'sirius(?:[-_ ]?red)?|天狼星红'),
    ('PAS',r'pas'), ('IHC',r'ihc(?:[-_ ]?cd68)?|cd68|dab'),
)
FLUORESCENCE_CHANNELS = frozenset(name for name,_ in CHANNELS if name!='Merge')


@dataclass
class PanelCell:
    asset: str = ''
    crop: tuple = FULL_FRAME
    field_um: float = 0.0
    width_um: float = 0.0
    strip: str = ''
    lane: int = -1
    lane_bounds: tuple = FULL_FRAME
    strip_aspect: float = 0.0
    channel: str = ''
    group: str = ''
    magnification: str = ''
    stain: str = ''
    scale: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data):
        result = cls(**{key: value for key, value in data.items() if key in cls.__dataclass_fields__})
        result.crop = read_crop(result.crop) or FULL_FRAME
        result.lane_bounds = read_crop(result.lane_bounds) or FULL_FRAME
        result.channel = channel_name(result.channel) or result.channel
        return result

    @property
    def scale_group(self):
        return self.magnification.casefold(), self.stain.casefold()


def header(text=''):
    return {'text': text}


@dataclass
class PanelLayout:
    cells: list = field(default_factory=lambda: [[PanelCell()]])
    rows: list = field(default_factory=lambda: [header()])
    columns: list = field(default_factory=lambda: [header()])
    groups: list = field(default_factory=list)
    matrix: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    mode: str = 'grid'
    channel_axis: str = 'columns'
    lane_axis: str = 'columns'
    free_boxes: dict = field(default_factory=dict)
    free_height: float = 0.
    feature_merge: bool = False
    ratio: float = 1.0
    gap_x: float = 1.0
    gap_y: float = 1.0
    font: str = 'Arial'
    pt: float = 7.0
    bold: bool = False
    scale_mode: str = 'by_group'
    scale: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        result = cls(**{key: deepcopy(value) for key, value in data.items() if key in cls.__dataclass_fields__})
        if 'cells' in data:
            result.cells = [[PanelCell.from_dict(cell) for cell in row] for row in data['cells']]
        return result

    def positions(self):
        return [(r, c) for r in range(len(self.rows)) for c in range(len(self.columns))]

    def assets(self):
        return {cell.asset for row in self.cells for cell in row if cell.asset}

    def set_grid(self, rows, columns):
        self.rows = [header(x) for x in rows]
        self.columns = [header(x) for x in columns]
        self.cells = [[PanelCell() for _ in columns] for _ in rows]
        self.groups.clear()
        self.matrix.clear()
        self.texts.clear()

    def _remap(self, axis, order):
        names = getattr(self, axis)
        lookup = {old: new for new, old in enumerate(order) if old is not None}
        setattr(self, axis, [header() if old is None else names[old] for old in order])
        if axis == 'rows':
            self.cells = [[PanelCell() for _ in self.columns] if old is None else self.cells[old] for old in order]
        else:
            self.cells = [[PanelCell() if old is None else row[old] for old in order] for row in self.cells]
        for entry in self.matrix:
            if entry['axis'] == axis:
                entry['values'] = ['' if old is None else entry['values'][old] for old in order]
        for group in self.groups:
            if group['axis'] == axis:
                group['members'] = sorted(lookup[old] for old in group['members'] if old in lookup)
        self.groups[:] = [group for group in self.groups if group['members']]
        index = 0 if axis == 'rows' else 1
        for text in self.texts:
            if text['cell'] is not None:
                text['cell'][index] = lookup.get(text['cell'][index], -1)
        self.texts[:] = [text for text in self.texts if text['cell'] is None or -1 not in text['cell']]

    def insert(self, axis, index):
        order = list(range(len(getattr(self, axis))))
        order.insert(index, None)
        self._remap(axis, order)
        for group in self.groups:
            if group['axis'] == axis and min(group['members']) < index < max(group['members']):
                group['members'] = sorted(set(group['members']) | {index})

    def remove(self, axis, index):
        order = list(range(len(getattr(self, axis))))
        if len(order) > 1:
            order.pop(index)
            self._remap(axis, order)

    def move(self, axis, before, after):
        order = list(range(len(getattr(self, axis))))
        order.insert(after, order.pop(before))
        self._remap(axis, order)

    def transpose(self):
        self.rows, self.columns = self.columns, self.rows
        self.cells = [list(row) for row in zip(*self.cells)]
        self.channel_axis = other_axis(self.channel_axis)
        self.lane_axis = other_axis(self.lane_axis)
        if self.mode == 'grid':
            self.ratio = 1 / self.ratio
        for entry in self.groups + self.matrix:
            entry['axis'] = other_axis(entry['axis'])
        for text in self.texts:
            if text['cell'] is not None:
                text['cell'].reverse()

    def add_group(self, axis, members, text):
        members = sorted(set(members))
        if members and members == list(range(members[0], members[-1] + 1)):
            self.groups.append({'axis': axis, 'members': members, 'text': text})

    def position_for(self, position, axis):
        return position[0 if axis == 'rows' else 1]

    def expected_channel(self, position):
        value = getattr(self, self.channel_axis)[self.position_for(position, self.channel_axis)]
        return channel_name(value['text'])

    def scale_positions(self, calibrated):
        if self.scale_mode == 'none' or not calibrated:
            return set()
        if self.scale_mode == 'all':
            return set(calibrated)
        if self.scale_mode == 'corner':
            return {max(calibrated)}
        out = {}
        for position in sorted(calibrated):
            key = position[0] if self.scale_mode == 'row' else calibrated[position]
            out[key] = position
        return set(out.values())


def other_axis(axis):
    return 'columns' if axis == 'rows' else 'rows'


def channel_name(value):
    for name, aliases in reversed(CHANNELS):
        if re.search(rf'(?<![A-Za-z0-9])(?:{aliases})(?![A-Za-z0-9])', str(value), re.I):
            return name
    return stain_name(value)


def stain_name(value):
    return next((name for name,aliases in STAINS
                 if re.search(rf'(?<![A-Za-z0-9])(?:{aliases})(?![A-Za-z0-9])',str(value),re.I)), '')


def asset_cell(uid, name, data, detect_pixels=lambda: ''):
    metadata = {**data, **(data.get('source_metadata') or {}), **(data.get('composer_asset_metadata') or {})}
    raw_channel = (metadata.get('channel') or metadata.get('channel_name')
                   or metadata.get('fluorescence_channel') or metadata.get('channelTag'))
    declared_stain=metadata.get('stain') or metadata.get('stain_type')
    stain=stain_name(declared_stain or name) or str(declared_stain or '')
    filename_channel = channel_name(name)
    channel = (channel_name(raw_channel) or str(raw_channel)) if raw_channel else filename_channel
    if not channel:
        channel = stain or detect_pixels()
    group = metadata.get('group') or metadata.get('group_name') or metadata.get('condition') or metadata.get('groupTag')
    stem = Path(name).stem
    if not group and filename_channel:
        for _, aliases in CHANNELS+STAINS:
            stem = re.sub(rf'(?<![A-Za-z0-9])(?:{aliases})(?![A-Za-z0-9])', ' ', stem, flags=re.I)
        stem = re.sub(r'(?<![A-Za-z0-9])\d+\s*[x×](?![A-Za-z0-9])', ' ', stem, flags=re.I)
        group = ' '.join(part for part in re.split(r'[\s_-]+', stem)
                         if part and not re.fullmatch(r'f4|img|image|pic|photo|ch\d+|c\d+|\d+',part,re.I))
    mag = re.search(r'(?<!\d)(\d+)\s*[x×](?![A-Za-z])', name, re.I)
    magnification = metadata.get('magnification') or metadata.get('objective_magnification') or metadata.get('magTag')
    if magnification:
        objective=re.search(r'(\d+(?:\.\d+)?)\s*[x×]',str(magnification),re.I)
        numeric=str(magnification).strip()
        magnification=f'{objective[1]}×' if objective else (f'{numeric}×' if numeric.replace('.', '', 1).isdigit() else '')
    return PanelCell(asset=uid, channel=channel, group=str(group or ''),
                     magnification=magnification or (f'{mag[1]}×' if mag else ''),
                     stain=stain)


def auto_matrix(layout, cells):
    if not cells:
        return
    channel_order = [name for name, _ in CHANNELS+STAINS]
    channels = sorted({cell.channel for cell in cells if cell.channel}, key=lambda value:
                      (value == 'Merge', channel_order.index(value) if value in channel_order else len(channel_order), value))
    if not channels:
        columns = max(1, ceil(len(cells) ** .5))
        rows = ceil(len(cells) / columns)
        layout.set_grid([''] * rows, [''] * columns)
        for (r, c), cell in zip(layout.positions(), cells):
            layout.cells[r][c] = cell
        return
    if any(not cell.channel for cell in cells):
        channels.insert(len(channels) - int(channels[-1] == 'Merge'), '')
    buckets = {channel: [] for channel in channels}
    groups = {}
    for cell in cells:
        buckets[cell.channel].append(cell)
        if cell.group:
            groups.setdefault(cell.group.casefold(),cell.group)

    def priority(value):
        return next((index for index,pattern in enumerate(GROUP_ORDER) if re.search(pattern,value,re.I)),len(GROUP_ORDER))

    ordered = sorted(groups.values(),key=priority)
    row_count = max(len(ordered),max(map(len,buckets.values())))
    titles = ordered + [f'Group {i+1}' for i in range(len(ordered),row_count)]
    group_rows = {value.casefold():i for i,value in enumerate(ordered)}
    layout.set_grid(titles,[name or 'Ch' for name in channels])
    layout.channel_axis = 'columns'
    for column, members in enumerate(buckets.values()):
        unplaced = []
        for cell in members:
            index = group_rows.get(cell.group.casefold())
            if index is not None and not layout.cells[index][column].asset:
                layout.cells[index][column] = cell
            else:
                unplaced.append(cell)
        remaining = (row for row in layout.cells if not row[column].asset)
        for row, cell in zip(remaining,unplaced):
            row[column] = cell


def affected_below(ref, old_rect, refs, *, row_gap=0.0):
    """Push the newly affected vertical chain, with the Figure's row spacing."""
    if ref.y_mm + ref.height_mm <= old_rect[1] + old_rect[3] and ref.width_mm <= old_rect[2]:
        return
    # Work in original top-to-bottom order so branches of the chain cannot
    # skip or overtake each other after one item has already moved.
    moved = [(ref,old_rect)]
    for other in sorted(refs,key=lambda item:item.y_mm):
        if other is ref or not other.visible or other.locked:
            continue
        x,y,w,h = original = (other.x_mm,other.y_mm,other.width_mm,other.height_mm)
        destination=y
        for changed,old in moved:
            old_x,old_y,old_w,old_h = old
            if y <= old_y or x >= changed.x_mm+changed.width_mm-1e-6 or x+w <= changed.x_mm+1e-6:
                continue
            bottom=changed.y_mm+changed.height_mm
            # Trigger on new physical overlap. Apply the gap only when
            # the resized item or a displaced neighbor needs to move it.
            if y >= bottom-1e-6:
                continue
            already_overlapped = old_x < x+w-1e-6 and x < old_x+old_w-1e-6 and y < old_y+old_h-1e-6
            if already_overlapped and bottom <= old_y+old_h+1e-6:
                continue
            destination=max(destination,bottom+max(0.,row_gap))
        if destination > y:
            other.y_mm=destination
            moved.append((other,original))


