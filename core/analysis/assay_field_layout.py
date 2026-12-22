"""Read-only measurement adapters: one plotted observation per measured image."""
from collections import Counter
from copy import deepcopy
from math import isfinite
from pathlib import Path

# (source column, English axis, 中文短标题). Units identify the measurement, not an inferred sample.
METRICS = {
    "scratch": (
        ("mean_width_px", "Mean wound width (px)", "平均划痕宽度 (px)"),
        ("wound_area_pct", "Wound area (%)", "划痕面积占比 (%)"),
        ("wound_area_px", "Wound area (px²)", "划痕面积 (px²)"),
        ("mean_width_um", "Mean wound width (µm)", "平均划痕宽度 (µm)"),
        ("wound_area_um2", "Wound area (µm²)", "划痕面积 (µm²)")),
    "transwell": (
        ("cell_count", "Cell count per field", "每视野细胞数"),
        ("stained_area_percent", "Stained area (%)", "染色面积占比 (%)"),
        ("stained_area_px", "Stained area (px²)", "染色面积 (px²)")),
}

def assay_task(panel):
    task=panel.data.get("ihc_measurement_task")
    return task if task in METRICS else None

def measurement_map(panel, task):
    if task == "scratch":
        from core.analysis.scratch_results import calibrated_results
        return calibrated_results(panel)
    return panel.analysis.get("transwell_measurements", {})

def dataset(panel, task, metric, results=None):
    if results is None:results=measurement_map(panel,task)
    def label(im):
        return Path(str(im.get("source_name") or im.get("original_source") or im["uid"])).name
    images=[im for im in panel.images() if im["uid"] in results]
    counts=Counter(label(im) for im in images)
    rows=[]
    for im in images:
        uid=im["uid"]
        rec=results[uid]
        if task=="scratch" and rec.get("status")!="measured":continue
        value=rec.get(metric)
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not isfinite(value):continue
        name=label(im)
        if counts[name]>1:name+=f" [{uid}]"
        # Group metadata can label fields; it never declares biological replication.
        group=str(im.get("group") or "").strip()
        category=(f"{group} · {name}" if group and group.casefold()!="ungrouped" else name)
        rows.append({"group":category,"value":value,"image_uid":uid})
    return rows

# immutable image IDs into the grouped-artist API; titles are never category identity.
# plots, and exports, including unmeasured fields and literal bracketed filenames.
def _numbered_field_captions(base_by_uid):
    counts = Counter(base_by_uid.values())
    reserved = set(counts)
    captions = dict(base_by_uid)
    for label in sorted(name for name, count in counts.items() if count > 1):
        number = 0
        for uid in sorted(uid for uid, caption in base_by_uid.items() if caption == label):
            while True:
                number += 1
                caption = f"{label} [{number}]"
                if caption not in reserved:
                    break
            reserved.add(caption)
            captions[uid] = caption
    return {f"@field:{uid}": captions[uid] for uid in base_by_uid}


def panel_field_categories(panel):
    labels = {}
    for image in panel.images():
        uid = str(image["uid"])
        name = Path(str(image.get("source_name") or image.get("original_source") or uid)).name
        group = str(image.get("group") or "").strip()
        labels[uid] = f"{group} · {name}" if group and group.casefold() != "ungrouped" else name
    return _numbered_field_captions(labels)


def field_categories(rows, assigned=None):
    # A generated payload includes panel-wide captions that remain consistent across
    # metrics with missing measurements. Old archives fall back to their own rows.
    keys = [f"@field:{r['image_uid']}" for r in rows]
    if isinstance(assigned, dict) and all(isinstance(assigned.get(key), str) for key in keys):
        if len(set(assigned[key] for key in keys)) == len(keys):
            return {key: assigned[key] for key in keys}
    base_by_uid = {}
    for row in rows:
        uid = str(row['image_uid'])
        text = str(row['group'])
        suffix = f" [{uid}]"
        base_by_uid[uid] = text[:-len(suffix)] if text.endswith(suffix) else text
    return _numbered_field_captions(base_by_uid)


def record_assay_run(panel, task, results):
    """Store only latest run UID metadata (not values), scoped to this saved panel."""
    if task not in METRICS:
        raise ValueError("Unknown assay")
    panel.data.setdefault("assay_latest_run_uids", {})[task] = sorted(map(str, results))


def assay_scope_counts(panel, task, metric):
    tracker = panel.data.get("assay_latest_run_uids")
    if not isinstance(tracker, dict) or not isinstance(tracker.get(task), list):
        return None  # Older archive without run metadata: never guess.
    valid = {str(row["image_uid"]) for row in dataset(panel, task, metric)}
    current = valid.intersection(map(str, tracker[task]))
    return len(current), len(valid)



# after every scientific field has been verified (also for pre-caption archives).
def assay_fields_identity(value):
    if not isinstance(value, dict):
        return value
    return {key: val for key, val in value.items() if key != "field_labels"}


def assay_payload_data_matches(saved, bound):
    for key in ('family','target','fold_change_rows','statistics_result','distribution_result','statistics','cck8_series','assay_fields'):
        a,b=saved.get(key),bound.get(key)
        if key == 'assay_fields':
            a,b=assay_fields_identity(a),assay_fields_identity(b)
        if a != b:
            return False
    return True


def with_current_field_captions(saved,bound):
    if not saved.get("assay_fields") or not bound.get("assay_fields"):
        return saved
    result=deepcopy(saved)
    labels=bound["assay_fields"].get("field_labels")
    if isinstance(labels,dict):
        result["assay_fields"]["field_labels"]=deepcopy(labels)
    return result

def field_appearance(rows, style):
    # Older copies used display labels for styles. Migrate unique matches only; never
    # guess which of two colliding records owned a historical appearance override.
    if style.get('layout_field_uid_keys'):return style
    counts=Counter(r['group'] for r in rows)
    keys={r['group']:f"@field:{r['image_uid']}" for r in rows if counts[r['group']]==1}
    result=dict(style,layout_field_uid_keys=True)
    for prop in ('layout_colors','layout_series_styles'):
        if prop in style:
            result[prop]={keys[k]:v for k,v in style[prop].items() if k in keys}
    if 'layout_local_color_groups' in style:
        result['layout_local_color_groups']=[keys[k] for k in style['layout_local_color_groups'] if k in keys]
    return result


def field_observations(rows):
    return [dict(r,group=f"@field:{r['image_uid']}") for r in rows]


def available(panel, task):
    results=measurement_map(panel,task)
    if not results:return
    for metric,en,zh in METRICS.get(task,()):
        if dataset(panel,task,metric,results):
            yield f"{task}_plot:{metric}",metric,en,zh

def enable_layout(panel,task):
    # Only create visual state when a user enters Layout with measured fields.
    for key,*_ in available(panel,task):
        panel.data.setdefault("assay_result_appearance",{}).setdefault(key,{})

def records(panel):
    saved=panel.data.get("assay_result_appearance",{})
    for key,row in saved.items():
        if isinstance(key,str) and key.partition(":")[0] in ("scratch_plot","transwell_plot"):
            yield key,row

def payload(panel,key):
    family,_,metric=key.partition(":")
    task=family.removesuffix("_plot")
    title=next((en for m,en,_ in METRICS.get(task,()) if m==metric),None)
    appearance=panel.data.get("assay_result_appearance",{}).get(key)
    if not title or appearance is None:return None
    rows=dataset(panel,task,metric)
    if not rows:return None
    panel_captions=panel_field_categories(panel)
    plot_captions={f"@field:{row['image_uid']}":panel_captions[f"@field:{row['image_uid']}"] for row in rows}
    return dict(schema_version=1,family="grouped",source_module=task,chart_kind=appearance.get("chart_kind","dot"),
                target=title,plot_type="assay_fields",sample_unit="field",unit="",y_label=title,
                group_order=[row["group"] for row in rows],style=field_appearance(rows,{**deepcopy(appearance.get("style",{})),"layout_error":"none"}),
                statistics_result={"plot_data":rows,"comparisons":[]},
                assay_fields={"task":task,"metric":metric,"allowed":["dot","bar"],
                              "field_labels":plot_captions})
