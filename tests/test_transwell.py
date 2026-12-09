import cv2
import numpy as np

from core.image_analysis.transwell import measure_transwell


def _field_with_marks(color):
    field = np.full((420, 620, 3), 228, dtype=np.uint8)
    centers = [(60 + 80 * col, 65 + 80 * row) for col in range(7) for row in range(4)]
    for center in centers:
        cv2.circle(field, center, 10, color, -1)
    return field, centers


def test_transwell_counts_blue_violet_stain_with_red_and_green_equally_attenuated():
    field, centers = _field_with_marks((75, 75, 160))
    measurement = measure_transwell(field)

    assert measurement['cell_count'] == len(centers)
    assert {tuple(point) for point in measurement['centers']} == set(centers)


def test_transwell_still_excludes_red_only_marks():
    field, _ = _field_with_marks((160, 75, 75))

    assert measure_transwell(field)['cell_count'] == 0
