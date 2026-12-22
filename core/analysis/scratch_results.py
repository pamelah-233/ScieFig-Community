"""Canonical calibrated scratch measurements used for both spreadsheet and chart exports."""
from math import hypot

def calibrated_results(panel) -> dict:
    stored = panel.analysis.get("scratch_measurements", {})
    output = {}
    for image in panel.images():
        uid = str(image["uid"])
        if uid not in stored:
            continue
        result = dict(stored[uid], mean_width_um=None, wound_area_um2=None)
        if result["status"] == "measured":
            scale = panel.measurement_scale_bar(uid)
            if scale["calibrated"] and not scale["assumed"]:
                x_scale, y_scale = float(scale["um_per_px_x"]), float(scale["um_per_px_y"])
                width_scale, along_scale = ((x_scale, y_scale) if result["orientation"] == "vertical"
                                            else (y_scale, x_scale))
                slope = result["width_slope"]
                correction = width_scale * hypot(1, slope) / hypot(1, slope * width_scale / along_scale)
                result["mean_width_um"] = result["mean_width_px"] * correction
                result["wound_area_um2"] = result["wound_area_px"] * x_scale * y_scale
        output[uid] = result
    return output

