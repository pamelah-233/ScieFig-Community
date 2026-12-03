"""Whole-slide editing controls and session crop assets for Image Browser."""
from concurrent.futures import CancelledError
from dataclasses import asdict, dataclass
from math import gcd
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from uuid import uuid4
from zipfile import ZipFile

from PyQt6.QtCore import QElapsedTimer, QObject, QSize, Qt, QSignalBlocker, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (
    QAbstractSpinBox, QFileDialog, QHBoxLayout, QLabel, QLayout, QListWidget, QListWidgetItem, QProgressBar, QPushButton,
    QComboBox, QScrollArea, QSizePolicy, QSlider, QSpinBox, QStackedWidget, QTabWidget, QVBoxLayout, QWidget,
)

from core.image_analysis.whole_slide import (
    NEUTRAL_SLIDE_TONE, NEUTRAL_WHITE, crop_scale_parameters, write_crop_overlay,
)
from core.measurement_scale import resolve_calibration
from core.utils.i18n import bind_i18n, retranslate_bound_widgets, tr
from core.utils.recent_directory import recent_directory, remember_file_directory
from ui.widgets.studio_icons import studio_icon


@dataclass(frozen=True)
class SlideCrop:
    source: Path
    region: int
    original: Path
    adjusted: Path | None
    fluorescence: bool
    mpp: tuple
    width: int
    height: int
    thumbnail: object

    @property
    def path(self):
        return self.adjusted or self.original


def build_crops(source, rectangles, tone, folder, thumbnail, white=NEUTRAL_WHITE, *, progress=None, cancel=None):
    crops, errors = [], []
    total = len(rectangles)
    for index, (number, bounds) in enumerate(rectangles, 1):
        destination = folder / uuid4().hex[:12]
        name = f'{source.path.stem[:56]}_ROI-{number:02}.png'
        original = destination / name
        has_color = tone != NEUTRAL_SLIDE_TONE or white != NEUTRAL_WHITE
        adjusted = destination / f'{original.stem}_color.png' if has_color else None

        def write_crop(path, **options):
            if progress is not None:
                options['progress'] = lambda phase, amount: progress((index, total, path == adjusted, phase, amount))
            if cancel is not None:
                options['cancel'] = cancel
            source.export_region(bounds, path, **options)

        try:
            destination.mkdir(parents=True)
            write_crop(original)
            if adjusted is not None:
                write_crop(adjusted, tone=tone, white=white)
            if progress is not None:
                progress((index, total, False, 'thumbnail', None))
            crops.append(SlideCrop(source.path, number, original, adjusted, source.fluorescence,
                                   (source.mpp_x, source.mpp_y), bounds[2], bounds[3],
                                   thumbnail(adjusted or original)))
        except CancelledError:
            break
        except Exception as error:
            errors.append(str(error) or type(error).__name__)
    return crops, errors


def export_crop_archive(crops, destination, use_adjusted, overlays):
    with NamedTemporaryFile(dir=destination.parent, suffix='.zip', delete=False) as stream:
        temporary = Path(stream.name)
    try:
        names = set()
        with ZipFile(temporary, 'w') as archive, TemporaryDirectory(dir=destination.parent) as scratch:
            for crop in crops:
                source = crop.path if use_adjusted else crop.original
                name = source.name
                suffix = 2
                while name.casefold() in names:
                    name = f'{source.stem}_{suffix}.png'
                    suffix += 1
                names.add(name.casefold())
                annotated = Path(scratch) / name
                write_crop_overlay(source, annotated, overlays[crop.path])
                archive.write(annotated, name)
                annotated.unlink()
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


class SlideWorkflow(QObject):
    """Rows are keyed by the original slide path and a level-zero selection."""

    crop_progress_changed = pyqtSignal(int, object)
    transfer_availability_changed = pyqtSignal()

    def __init__(self, workspace):
        super().__init__(workspace)
        self.workspace = workspace
        self.view = workspace.canvas.whole_slide
        self.viewport = self.view.viewport
        self.view.select_button.hide()
        self.view.export_button.hide()
        self.source = None
        self.epoch = 0
        self.busy = False
        self.regions = {}
        self.tones = {}
        self.applied = {}
        self.whites = {}
        self.applied_whites = {}
        self.crops = {}
        self.locked_crop_preset = None
        self._crop_progress = None
        self._crop_clock = QElapsedTimer()
        self._crop_timer = QTimer(self, interval=1000)
        self._crop_timer.timeout.connect(self._render_crop_progress)
        self.crop_progress_changed.connect(self._receive_crop_progress, Qt.ConnectionType.QueuedConnection)

        self.tabs = QTabWidget()
        crop_page, tone_page = QWidget(), QWidget()
        crop_layout, tone_layout = QVBoxLayout(crop_page), QVBoxLayout(tone_page)
        for layout in (crop_layout, tone_layout):
            layout.setContentsMargins(6, 6, 6, 6)
            layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.crop_page, self.tone_page = crop_page, tone_page
        self.tabs.addTab(crop_page, '')
        self.tabs.addTab(tone_page, '')
        self.tabs.currentChanged.connect(self._update_preview)

        self.crop_preset = QComboBox()
        self.crop_preset.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.crop_preset.setMinimumContentsLength(8)
        for preset in (None, ('ratio', 4, 3), ('ratio', 16, 9), ('ratio', 1, 1),
                       ('pixels', 1920, 1080), ('pixels', 2048, 1536), ('pixels', 2560, 1920)):
            self.crop_preset.addItem('', preset)
        self.crop_preset.addItem('', 'custom')
        self.crop_preset.currentIndexChanged.connect(self._change_crop_preset)
        size_label = bind_i18n(QLabel(), 'viewer_slide_crop_size')
        size_label.setBuddy(self.crop_preset)
        self.locked_size = QLabel()
        self.locked_size.setObjectName('WholeSlideLockedCropSize')
        self.locked_size.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.crop_size_field = QStackedWidget()
        self.crop_size_field.addWidget(self.crop_preset)
        self.crop_size_field.addWidget(self.locked_size)
        self.crop_lock = QPushButton()
        self.crop_lock.setObjectName('WholeSlideCropLock')
        self.crop_lock.setCheckable(True)
        self.crop_lock.setFixedWidth(28)
        self.crop_lock.setIconSize(QSize(16, 16))
        self.crop_lock.toggled.connect(self._toggle_crop_lock)
        sizes_row = QWidget()
        sizes_row.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        sizes = QHBoxLayout(sizes_row)
        sizes.setContentsMargins(0, 0, 0, 0)
        sizes.setSpacing(5)
        sizes.addWidget(size_label)
        sizes.addWidget(self.crop_size_field, 1)
        sizes.addWidget(self.crop_lock)
        crop_layout.addWidget(sizes_row)

        self.custom_ratio = QWidget()
        self.custom_ratio.setObjectName('WholeSlideCustomRatio')
        ratio_layout = QHBoxLayout(self.custom_ratio)
        ratio_layout.setContentsMargins(0, 0, 0, 0)
        ratio_layout.setSpacing(5)
        ratio_label = bind_i18n(QLabel(), 'viewer_slide_crop_ratio_label')
        self.ratio_width = QSpinBox()
        self.ratio_height = QSpinBox()
        ratio_label.setBuddy(self.ratio_width)
        for field, value in ((self.ratio_width, 5), (self.ratio_height, 4)):
            field.setRange(1, 9999)
            field.setValue(value)
            field.setAlignment(Qt.AlignmentFlag.AlignCenter)
            field.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
            field.setKeyboardTracking(False)
            field.valueChanged.connect(self._change_crop_preset)
        ratio_layout.addWidget(ratio_label)
        ratio_layout.addWidget(self.ratio_width, 1)
        ratio_layout.addWidget(QLabel(':'))
        ratio_layout.addWidget(self.ratio_height, 1)
        self.custom_ratio.hide()
        crop_layout.addWidget(self.custom_ratio)

        self.arm = bind_i18n(QPushButton(), 'viewer_slide_select')
        self.arm.setObjectName('WholeSlideRegionArm')
        self.arm.setCheckable(True)
        self.arm.toggled.connect(self.viewport.set_selecting)
        self.arm.toggled.connect(self._label_region_arm)
        crop_layout.addWidget(self.arm)
        self.region_list = QListWidget()
        self.region_list.setMaximumHeight(125)
        self.region_list.currentRowChanged.connect(self._select_region)
        crop_layout.addWidget(self.region_list)
        actions = QHBoxLayout()
        self.single = bind_i18n(QPushButton(), 'viewer_slide_crop_one')
        self.batch = bind_i18n(QPushButton(), 'viewer_slide_crop_batch')
        self.single.clicked.connect(lambda: self.generate(batch=False))
        self.batch.clicked.connect(lambda: self.generate(batch=True))
        actions.addWidget(self.single)
        actions.addWidget(self.batch)
        crop_layout.addLayout(actions)
        self.crop_progress_panel = QWidget()
        progress_layout = QVBoxLayout(self.crop_progress_panel)
        progress_layout.setContentsMargins(0, 2, 0, 2)
        progress_layout.setSpacing(4)
        self.crop_progress_label = QLabel()
        self.crop_progress_label.setWordWrap(True)
        self.crop_progress_bar = QProgressBar()
        self.crop_progress_bar.setObjectName('WholeSlideCropProgress')
        self.crop_progress_bar.setFixedHeight(6)
        self.crop_progress_bar.setTextVisible(False)
        progress_layout.addWidget(self.crop_progress_label)
        progress_layout.addWidget(self.crop_progress_bar)
        self.crop_progress_panel.hide()
        crop_layout.addWidget(self.crop_progress_panel)
        hint = bind_i18n(QLabel(), 'viewer_slide_native_crop_hint')
        hint.setWordWrap(True)
        crop_layout.addWidget(hint)
        crop_layout.addStretch(1)

        self.compare = QComboBox()
        for key in ('original', 'after', 'split'):
            self.compare.addItem('', key)
        self.compare.setCurrentIndex(1)
        self.compare.currentIndexChanged.connect(self._update_preview)
        tone_layout.addWidget(self.compare)
        self.split_row = QWidget()
        split_layout = QHBoxLayout(self.split_row)
        split_layout.setContentsMargins(0, 0, 0, 0)
        split_label = bind_i18n(QLabel(), 'viewer_slide_split_point')
        self.split = QSlider(Qt.Orientation.Horizontal)
        self.split.setRange(5, 95)
        self.split.setValue(50)
        self.split.valueChanged.connect(self._update_preview)
        split_label.setBuddy(self.split)
        split_layout.addWidget(split_label)
        split_layout.addWidget(self.split, 1)
        self.split_row.hide()
        tone_layout.addWidget(self.split_row)
        tone_layout.addWidget(bind_i18n(QLabel(), 'viewer_slide_channels'))
        self.channel = QComboBox()
        self.channel.setObjectName('WholeSlideToneChannel')
        self.channel.currentIndexChanged.connect(self._sync_channel_controls)
        tone_layout.addWidget(self.channel)
        self.channel_hint = QLabel()
        self.channel_hint.setWordWrap(True)
        tone_layout.addWidget(self.channel_hint)
        self.white_pick = bind_i18n(QPushButton(), 'viewer_slide_white_pick')
        self.white_pick.setCheckable(True)
        self.white_pick.toggled.connect(self._set_white_pick)
        self.viewport.white_point_picked.connect(self._pick_white)
        self.white_hint = QLabel()
        self.white_hint.setWordWrap(True)
        tone_layout.addWidget(self.white_pick)
        tone_layout.addWidget(self.white_hint)
        self.adjustments = []
        for index, (key, lower, upper) in enumerate((
            ('viewer_slide_light', -100, 100), ('viewer_slide_contrast', -100, 100),
            ('viewer_slide_black_point', 0, 254),
        )):
            tone_layout.addWidget(bind_i18n(QLabel(), key))
            layout = QHBoxLayout()
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(lower, upper)
            spin = QSpinBox()
            spin.setRange(lower, upper)
            slider.valueChanged.connect(spin.setValue)
            spin.valueChanged.connect(slider.setValue)
            spin.valueChanged.connect(lambda value, control=index: self._change_channel(control, value))
            layout.addWidget(slider, 1)
            layout.addWidget(spin)
            tone_layout.addLayout(layout)
            self.adjustments.append((slider, spin, key))
        self.reset_color = bind_i18n(QPushButton(), 'viewer_slide_reset_color')
        self.reset_color.clicked.connect(self._reset_tone)
        tone_layout.addWidget(self.reset_color)
        self.apply = bind_i18n(QPushButton(), 'viewer_slide_tone_apply')
        self.apply.clicked.connect(self._apply_tone)
        tone_layout.addWidget(self.apply)

        self.results_panel = QScrollArea()
        self.results_panel.setWidgetResizable(True)
        self.results_panel.setFrameShape(QScrollArea.Shape.NoFrame)
        self.results_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.results_panel.setMinimumHeight(72)
        results = QWidget()
        results_layout = QVBoxLayout(results)
        results_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.results_panel.setWidget(results)
        results_layout.setContentsMargins(0, 3, 0, 2)
        results_layout.setSpacing(4)
        self.result_title = QLabel()
        results_layout.addWidget(self.result_title)
        self.result_list = QListWidget()
        self.result_list.currentItemChanged.connect(self._preview_result)
        self.result_list.itemChanged.connect(self._refresh_results)
        results_layout.addWidget(self.result_list, 1)
        self.export_mode = QComboBox()
        self.export_mode.addItem('', False)
        self.export_mode.addItem('', True)
        results_layout.addWidget(self.export_mode)
        self.export_scope = QComboBox()
        for key in ('selected', 'current', 'all'):
            self.export_scope.addItem('', key)
        self.export_scope.currentIndexChanged.connect(self._refresh_results)
        results_layout.addWidget(self.export_scope)
        self.export = bind_i18n(QPushButton(), 'viewer_slide_crop_export_batch')
        self.export.clicked.connect(self.choose_archive)
        results_layout.addWidget(self.export)

        self.viewport.selection_changed.connect(self._add_region)
        self.retranslate()
        self._refresh_regions()
        self._refresh_results()

    def retranslate(self):
        retranslate_bound_widgets(self.tabs)
        retranslate_bound_widgets(self.results_panel)
        self.crop_progress_bar.setAccessibleName(tr('viewer_slide_crop_progress_name'))
        self._render_crop_progress()
        self.tabs.setTabText(0, tr('viewer_slide_crop_tab'))
        self.tabs.setTabText(1, tr('viewer_slide_tone_tab'))
        for row in range(self.crop_preset.count()):
            preset = self.crop_preset.itemData(row)
            if preset == 'custom':
                label = tr('viewer_slide_crop_custom_ratio')
            elif preset is None:
                label = tr('viewer_slide_crop_free')
            elif preset[0] == 'ratio':
                label = f'{preset[1]}:{preset[2]}'
            else:
                label = f'{preset[1]} × {preset[2]} px'
            self.crop_preset.setItemText(row, label)
        for field, key in ((self.ratio_width, 'viewer_slide_crop_ratio_width'),
                           (self.ratio_height, 'viewer_slide_crop_ratio_height')):
            field.setAccessibleName(tr(key))
            field.setToolTip(tr(key))
        self._refresh_crop_lock()
        for row, scope in enumerate(('selected', 'current', 'all')):
            self.export_scope.setItemText(row, tr('viewer_slide_crop_scope_' + scope))
        for i, key in enumerate(('viewer_slide_original', 'viewer_slide_adjusted', 'color_split')):
            self.compare.setItemText(i, tr(key))
        for slider, spin, key in self.adjustments:
            slider.setAccessibleName(tr(key))
            spin.setAccessibleName(tr(key))
        self._populate_channels()
        self.export_mode.setItemText(0, tr('viewer_slide_original'))
        self.export_mode.setItemText(1, tr('viewer_slide_adjusted'))
        self.result_title.setText(tr('viewer_slide_crop_results').format(count=len(self.crops)))

    def set_source(self, source):
        self.source = source
        self.arm.setChecked(False)
        self.white_pick.setChecked(False)
        self.white_pick.setVisible(source is not None and not source.fluorescence)
        self.white_hint.setVisible(source is not None and not source.fluorescence)
        if source is not None:
            self.tabs.setCurrentIndex(0)
        self._populate_channels(preferred=-1)
        self._refresh_regions()
        if self.locked_crop_preset and self.arm.isEnabled():
            self.arm.setChecked(True)
        self._update_preview()
        self._refresh_results()

    def _change_crop_preset(self, *_args):
        self.viewport.crop_preset = self.locked_crop_preset or self._selected_crop_preset()
        self._select_region(self.region_list.currentRow())

    def _selected_crop_preset(self):
        preset = self.crop_preset.currentData()
        if preset != 'custom':
            return preset
        width, height = self.ratio_width.value(), self.ratio_height.value()
        divisor = gcd(width, height)
        return 'ratio', width // divisor, height // divisor

    def _crop_lock_candidate(self):
        if self.source is None:
            return None
        preset = self._selected_crop_preset()
        if preset and preset[0] == 'pixels':
            return preset
        row = self.region_list.currentRow()
        regions = self.active_regions()
        if 0 <= row < len(regions):
            width, height = regions[row][2:]
            if not preset or width * preset[2] == height * preset[1]:
                return 'pixels', width, height
        return None

    def _toggle_crop_lock(self, checked):
        self.locked_crop_preset = self._crop_lock_candidate() if checked else None
        if checked and self.locked_crop_preset is None:
            with QSignalBlocker(self.crop_lock):
                self.crop_lock.setChecked(False)
        self._change_crop_preset()
        self.arm.setChecked(bool(self.locked_crop_preset) and self.arm.isEnabled())

    def _label_region_arm(self, armed):
        bind_i18n(self.arm, 'viewer_slide_pause_selection' if armed else 'viewer_slide_select')

    def _refresh_crop_lock(self):
        locked = self.locked_crop_preset
        available = self._crop_lock_candidate() is not None
        key = ('viewer_slide_crop_unlock' if locked else 'viewer_slide_crop_lock' if available
               else 'viewer_slide_crop_lock_needs_region')
        self.crop_lock.setIcon(studio_icon('lock', '#ffd2b6') if locked else studio_icon('unlock'))
        self.crop_lock.setToolTip(tr(key))
        self.crop_lock.setAccessibleName(tr(key))
        self.crop_lock.setEnabled(locked is not None or available)
        self.crop_preset.setEnabled(locked is None)
        self.crop_size_field.setCurrentWidget(self.locked_size if locked else self.crop_preset)
        self.custom_ratio.setVisible(locked is None and self.crop_preset.currentData() == 'custom')
        if locked:
            self.locked_size.setText(tr('viewer_slide_crop_locked_size').format(width=locked[1], height=locked[2]))
            self.locked_size.setToolTip(tr('viewer_slide_crop_unlock'))

    def _set_white_pick(self, enabled):
        if enabled:
            self.arm.setChecked(False)
        self.viewport.set_white_picking(enabled)

    def _pick_white(self, x, y):
        source = self.source
        self.white_pick.setChecked(False)
        if source is not None and not source.fluorescence:
            self.workspace._set_error('')
            self.workspace._start_job(self.epoch, 'wsi_white', source.path, lambda: source.sample_white(x, y))

    def _populate_channels(self, preferred=None):
        source = self.source
        if preferred is None:
            preferred = self.channel.currentData()
        channels = ()
        if source is not None:
            channels = source.filter_channels if source.fluorescence else tuple(
                (tr(key), band) for band, key in enumerate(('viewer_slide_red', 'viewer_slide_green', 'viewer_slide_blue'))
            )
        with QSignalBlocker(self.channel):
            self.channel.clear()
            self.channel.addItem(tr('viewer_slide_all_channels' if channels else 'viewer_slide_composite'), -1)
            for name, band in channels:
                self.channel.addItem(name, band)
            self.channel.setCurrentIndex(max(0, self.channel.findData(preferred)))
        if source is not None and source.unavailable_channels:
            message = tr('viewer_slide_channel_unavailable').format(names=', '.join(source.unavailable_channels))
        elif source is not None and source.fluorescence and not channels:
            message = tr('viewer_slide_fluorescence')
        else:
            message = ''
        self.channel_hint.setText(message)
        self.channel_hint.setVisible(bool(message))
        self._sync_channel_controls()

    def _sync_channel_controls(self, *_args):
        tone = self.tones.get(self.source.path, NEUTRAL_SLIDE_TONE) if self.source else NEUTRAL_SLIDE_TONE
        band = self.channel.currentData()
        for index, (slider, spin, _) in enumerate(self.adjustments):
            value = tone[band][index] if band is not None and band >= 0 else tone[0][index]
            with QSignalBlocker(slider), QSignalBlocker(spin):
                slider.setValue(value)
                spin.setValue(value)

    def _change_channel(self, index, value):
        if self.source is None:
            return
        band = self.channel.currentData()
        tone = self.tones.get(self.source.path, NEUTRAL_SLIDE_TONE)
        self.tones[self.source.path] = tuple(
            channel[:index] + (value,) + channel[index + 1:] if band in (-1, key) else channel
            for key, channel in enumerate(tone)
        )
        self._update_preview()

    def _reset_tone(self):
        if self.source is not None:
            self.tones.pop(self.source.path, None)
            self.whites.pop(self.source.path, None)
            self._sync_channel_controls()
            self._update_preview()

    def reset(self):
        self.epoch += 1
        self.busy = False
        self._clear_crop_progress()
        self.regions.clear()
        self.tones.clear()
        self.applied.clear()
        self.whites.clear()
        self.applied_whites.clear()
        self.crops.clear()
        self.result_list.clear()
        self.crop_lock.setChecked(False)
        self.set_source(None)

    def active_regions(self):
        return self.regions.get(self.source.path, []) if self.source else []

    def generated(self, number):
        return self.source is not None and any(
            crop.source == self.source.path and crop.region == number for crop in self.crops.values()
        )

    def _refresh_regions(self, row=None):
        regions = self.active_regions()
        if row is None:
            row = self.region_list.currentRow()
        with QSignalBlocker(self.region_list):
            self.region_list.clear()
            for number, bounds in enumerate(regions, 1):
                _, _, width, height = bounds
                self.region_list.addItem(tr('viewer_slide_crop_row').format(
                    number=number, width=width, height=height,
                    state=tr('viewer_slide_crop_done' if self.generated(number) else 'viewer_slide_crop_pending'),
                ))
            if regions:
                self.region_list.setCurrentRow(min(max(row, 0), len(regions) - 1))
        self.viewport.regions = tuple(enumerate(regions, 1))
        self._select_region(self.region_list.currentRow())

    def _select_region(self, row):
        regions = self.active_regions()
        valid = 0 <= row < len(regions)
        self.viewport.selection = regions[row] if valid else None
        self.viewport.update()
        preset = self.viewport.crop_preset
        enabled = self.source is not None and not self.busy
        if enabled and preset and preset[0] == 'pixels':
            enabled = preset[1] <= self.source.width and preset[2] <= self.source.height
        if not enabled:
            self.arm.setChecked(False)
        self.arm.setEnabled(enabled)
        self.arm.setToolTip(tr('viewer_slide_crop_does_not_fit') if self.source is not None and preset
                            and preset[0] == 'pixels' and (preset[1] > self.source.width or preset[2] > self.source.height)
                            else '')
        self.single.setEnabled(not self.busy and valid and not self.generated(row + 1))
        self.batch.setEnabled(not self.busy and any(not self.generated(i) for i in range(1, len(regions) + 1)))
        self._refresh_crop_lock()

    def _add_region(self, bounds):
        if self.source is None or bounds is None:
            return
        if not self.locked_crop_preset:
            self.arm.setChecked(False)
        limit = self.source.crop_pixel_limit
        if bounds[2] * bounds[3] > limit:
            self.workspace._set_error(tr('viewer_slide_roi_pixel_limit').format(limit=limit))
            self._refresh_regions()
            return
        self.workspace._set_error('')
        regions = self.regions.setdefault(self.source.path, [])
        if bounds not in regions:
            regions.append(bounds)
        self._refresh_regions(regions.index(bounds))

    def _update_preview(self, *_args):
        self.split_row.setVisible(self.compare.currentData() == 'split')
        if self.source is None:
            self.viewport.set_tone(NEUTRAL_SLIDE_TONE, 'after', .5)
            return
        tone = self.tones.get(self.source.path, NEUTRAL_SLIDE_TONE)
        white = self.whites.get(self.source.path, NEUTRAL_WHITE)
        color_tab = self.tabs.currentWidget() is self.tone_page
        if not color_tab:
            self.white_pick.setChecked(False)
        else:
            self.arm.setChecked(False)
        mode = self.compare.currentData() if color_tab else 'after'
        self.viewport.set_tone(tone if color_tab else self.applied.get(self.source.path, NEUTRAL_SLIDE_TONE),
                               mode, self.split.value() / 100,
                               white if color_tab else self.applied_whites.get(self.source.path, NEUTRAL_WHITE))
        self.white_hint.setText(tr('viewer_slide_white_active' if white != NEUTRAL_WHITE else 'viewer_slide_white_hint'))
        self.apply.setEnabled(self.applied.get(self.source.path, NEUTRAL_SLIDE_TONE) != tone or
                              self.applied_whites.get(self.source.path, NEUTRAL_WHITE) != white)

    def _apply_tone(self):
        if self.source is not None:
            self.applied[self.source.path] = self.tones.get(self.source.path, NEUTRAL_SLIDE_TONE)
            self.applied_whites[self.source.path] = self.whites.get(self.source.path, NEUTRAL_WHITE)
            self._update_preview()
            self.workspace.status_changed.emit(tr('viewer_slide_tone_applied'))

    def _preview_result(self, item, _previous):
        if item is not None:
            with QSignalBlocker(self.workspace.thumbnail_list):
                self.workspace.thumbnail_list.setCurrentRow(-1)
                self.workspace.thumbnail_list.clearSelection()
            self.workspace.select_image(Path(item.data(Qt.ItemDataRole.UserRole)))

    def _checked(self):
        return [self.crops[Path(item.data(Qt.ItemDataRole.UserRole))]
                for i in range(self.result_list.count())
                if not (item := self.result_list.item(i)).isHidden() and item.checkState() == Qt.CheckState.Checked]

    def _source_path(self):
        path = self.workspace._requested_path
        if crop := self.crops.get(path):
            return crop.source
        return path if self.workspace.slide_selected else None

    def _export_crops(self):
        scope = self.export_scope.currentData()
        if scope == 'all':
            return list(self.crops.values())
        if scope == 'current':
            source = self._source_path()
            return [crop for crop in self.crops.values() if crop.source == source]
        return self._checked()

    def _refresh_results(self, *_args):
        source = self._source_path()
        self.results_panel.setVisible(source is not None and bool(self.crops))
        current_count = 0
        for row in range(self.result_list.count()):
            item = self.result_list.item(row)
            belongs = self.crops[Path(item.data(Qt.ItemDataRole.UserRole))].source == source
            item.setHidden(not belongs)
            current_count += belongs
        self.result_list.setVisible(bool(current_count))
        self.result_title.setText(tr('viewer_slide_crop_results').format(count=current_count))
        exports = self._export_crops()
        self.export.setEnabled(bool(exports) and not self.busy)
        self.export_mode.setVisible(any(crop.adjusted is not None for crop in exports))
        if self.export_mode.isHidden():
            self.export_mode.setCurrentIndex(0)
        self.transfer_availability_changed.emit()

    def reflect_selection(self, path):
        with QSignalBlocker(self.result_list):
            for i in range(self.result_list.count()):
                if self.result_list.item(i).data(Qt.ItemDataRole.UserRole) == str(path):
                    self.result_list.setCurrentRow(i)
                    break
            else:
                self.result_list.setCurrentRow(-1)
        self._refresh_results()

    def generate(self, *, batch):
        if self.busy or self.source is None:
            return
        selected = self.region_list.currentRow()
        todo = [(i, region) for i, region in enumerate(self.active_regions(), 1)
                if (batch or i == selected + 1) and not self.generated(i)]
        if not todo:
            return
        from core.image_browser import load_browser_thumbnail

        source = self.source
        tone = self.applied.get(source.path, NEUTRAL_SLIDE_TONE)
        white = self.applied_whites.get(source.path, NEUTRAL_WHITE)
        folder = self.workspace.transfer_dir / 'slide-crops'
        epoch = self.epoch
        self._crop_clock.start()
        self._crop_progress = (1, len(todo), False, 'preparing', None)
        self._render_crop_progress()
        self.crop_progress_panel.show()
        self._crop_timer.start()
        self._start('wsi_crop', source.path,
                    lambda: build_crops(source, todo, tone, folder, load_browser_thumbnail, white,
                                        progress=lambda state: self.crop_progress_changed.emit(epoch, state),
                                        cancel=self.workspace.transfer_session_ending))

    def _receive_crop_progress(self, epoch, state):
        if epoch != self.epoch or self._crop_progress is None:
            return
        self._crop_progress = state
        self._render_crop_progress()

    def _render_crop_progress(self):
        if self._crop_progress is None:
            return
        index, total, adjusted, phase, amount = self._crop_progress
        stage = tr('viewer_slide_crop_progress_' + phase)
        if phase == 'reading' and amount is not None:
            self.crop_progress_bar.setRange(0, 100)
            self.crop_progress_bar.setValue(amount)
            stage = f'{stage} {amount}%'
        else:
            self.crop_progress_bar.setRange(0, 0)
            if phase == 'encoding' and amount:
                stage = f'{stage} · {amount / 1_000_000:.1f} MB'
        if adjusted:
            stage = tr('viewer_slide_crop_progress_adjusted').format(stage=stage)
        minutes, seconds = divmod(self._crop_clock.elapsed() // 1000, 60)
        text = tr('viewer_slide_crop_progress_text').format(index=index, total=total, stage=stage,
                                                         elapsed=f'{minutes:02d}:{seconds:02d}')
        self.crop_progress_label.setText(text)
        self.crop_progress_bar.setAccessibleDescription(text)

    def _clear_crop_progress(self):
        self._crop_timer.stop()
        self._crop_progress = None
        self.crop_progress_panel.hide()

    def choose_archive(self):
        crops = self._export_crops()
        if self.busy or not crops:
            return
        hint = Path(recent_directory()) / 'ScieFig_ROI.zip'
        destination, _ = QFileDialog.getSaveFileName(self.workspace.side_panel, tr('viewer_slide_crop_export_batch'),
                                                     str(hint), 'ZIP (*.zip)')
        if destination:
            path = Path(destination)
            if path.suffix.lower() != '.zip':
                path = path.with_name(path.name + '.zip')
            adjusted = bool(self.export_mode.currentData())
            styles = {crop.path: asdict(self.workspace.scale_bar_state_for(crop.path)) for crop in crops}
            self._start('wsi_archive', path, lambda: export_crop_archive(crops, path, adjusted, styles))

    def _start(self, operation, path, work):
        self.busy = True
        self.workspace._set_error('')
        self.workspace.status_changed.emit(tr('viewer_slide_crop_busy' if operation == 'wsi_crop' else 'viewer_slide_exporting'))
        self._refresh_regions()
        self._refresh_results()
        self.workspace._start_job(self.epoch, operation, path, work)

    def worker_finished(self, epoch, kind, path, result=None, error=None):
        if epoch != self.epoch:
            return
        if kind == 'wsi_white':
            if self.source is not None and self.source.path == Path(path):
                if error:
                    self.workspace._set_error(tr(error))
                    self.workspace.status_changed.emit(tr(error))
                else:
                    self.whites[self.source.path] = result
                    self._update_preview()
            return
        self.busy = False
        if kind == 'wsi_crop':
            self._clear_crop_progress()
        if not error and kind == 'wsi_crop':
            crops, errors = result
            with QSignalBlocker(self.result_list):
                for crop in crops:
                    self.crops[crop.path] = crop
                    meta = {'pixel_size_x_um': crop.mpp[0], 'pixel_size_y_um': crop.mpp[1]}
                    calibration = resolve_calibration(meta)
                    self.workspace._resolved_calibrations[str(crop.path)] = calibration
                    if calibration.get('calibrated'):
                        state = self.workspace.scale_bar_state_for(crop.path)
                        for key, value in crop_scale_parameters(crop.width, crop.height, calibration['um_per_px']).items():
                            setattr(state, key, value)
                    item = QListWidgetItem(QIcon(QPixmap.fromImage(crop.thumbnail)), crop.path.name)
                    item.setData(Qt.ItemDataRole.UserRole, str(crop.path))
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Checked)
                    self.result_list.addItem(item)
            self.workspace.status_changed.emit(tr('viewer_slide_crop_finished').format(count=len(crops)))
            if errors:
                error = errors[0]
        elif not error:
            remember_file_directory(path)
            self.workspace.status_changed.emit(tr('viewer_slide_exported').format(name=Path(path).name))
        if error:
            self.workspace._set_error(tr(error))
            self.workspace.status_changed.emit(tr(error))
        self._refresh_regions()
        self._refresh_results()

    def _transfer_crops(self, destination):
        if self.busy or self.workspace._requested_path not in self.crops:
            return []
        checked = self._checked()
        if destination != 'composer' and any(crop.fluorescence != (destination == 'fluoro') for crop in checked):
            return []
        return checked

    def can_send(self, destination):
        return bool(self._transfer_crops(destination))

    def send(self, destination):
        checked = self._transfer_crops(destination)
        if not checked:
            return
        payloads = [self.workspace._browser_transfer_payload(crop.path) for crop in checked]
        host = self.workspace.parentWidget()
        if callable(getattr(host, 'set_module', None)):
            host.set_module(destination)
        if destination == 'fluoro':
            self.workspace.send_to_fluorescence_transfer_requested.emit(payloads)
        elif destination == 'composer':
            self.workspace.send_slide_crops_to_composer.emit(payloads)
        else:
            self.workspace.send_to_histology_transfer_requested.emit(destination, payloads)
