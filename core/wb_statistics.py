from __future__ import annotations
# 1.3.0 PyQt6 compatibility and Figure editing

from typing import Any

from core.densitometry import density_result_has_collapsed_lanes
from core.statistics import STAT_TESTS, compute_group_statistics, significance_label


def _targets(run):
    control = str(run.get('loading_control_strip_id') or '')
    return [m for m in run.get('measurements', []) if not control or str(m.get('strip_id') or '') != control]


def _target_name(measurement):
    # A legacy unnamed strip may only identify itself, never a different strip.
    return str(measurement.get('strip_label') or '').strip() or str(measurement.get('strip_id') or '').strip()


def wb_target_names(runs):
    return sorted({name for run in runs for m in _targets(run) if (name := _target_name(m))})


def wb_target_data(densitometry_runs, target_strip_label=None):
    """Never choose a different first strip per run. State why a run was excluded."""
    from math import isfinite
    names = wb_target_names(densitometry_runs)
    target = target_strip_label if target_strip_label is not None else (names[0] if len(names) == 1 else None)
    rows, excluded = [], []
    if not target or target not in names:
        return [], excluded
    for run_index, run in enumerate(densitometry_runs, start=1):
        matches = [m for m in _targets(run) if _target_name(m) == target]
        reason = ('wb_target_collapsed' if density_result_has_collapsed_lanes(run) else
                  'wb_target_missing' if not matches else 'wb_target_duplicate' if len(matches) != 1 else '')
        if reason:
            excluded.append((run_index, reason))
            continue
        measurement = matches[0]
        prior_count = len(rows)
        for lane in measurement.get("lanes", []):
            fold = lane.get("fold")
            if not isinstance(fold, (int, float)) or not isfinite(fold):
                continue
            rows.append(
                {
                    "run_index": run_index,
                    "strip_id": measurement.get("strip_id", ""),
                    "strip_label": measurement.get("strip_label", ""),
                    "lane_index": lane.get("lane_index", 0),
                    "lane_label": lane.get("lane_label", ""),
                    "group": lane.get("lane_label", ""),
                    "value": float(fold),
                }
            )
        if len(rows) == prior_count:
            excluded.append((run_index, 'wb_target_no_values'))
    latest={}
    for row in rows:
        key=(row['strip_id'] or ('unknown',row['run_index']),row['lane_index'])
        latest[key]=row
    return list(latest.values()), excluded


def collect_wb_stat_values(densitometry_runs, target_strip_label=None):
    return wb_target_data(densitometry_runs, target_strip_label)[0]


def invalidate_ambiguous_legacy_result(data):
    """Unlabelled saved multi-target summaries cannot be attributed to a protein."""
    result = data.get('wb_statistics') or {}
    runs = data.get('densitometry_runs') or ([data['densitometry']] if data.get('densitometry') else [])
    if not result or not runs:
        return
    names = wb_target_names(runs)
    saved = result.get('target_strip_label')
    unknown_target = (saved not in names) if saved else (len(names) != 1)
    legacy_exclusions = not saved and not unknown_target and bool(wb_target_data(runs, names[0])[1])
    if unknown_target or legacy_exclusions:
        data['wb_statistics_review'] = data.pop('wb_statistics')
        data.pop('wb_statistics_target', None)



def wb_statistics_y_label(result):
    title = str(result.get('target_strip_label') or '').strip()
    base = "Relative expression (fold change)"
    return f"{title}\n{base}" if title else base

