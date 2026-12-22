from ui.dialogs.assay_scope import other_assay_uids


def test_other_assay_identity_uses_measurement_records_not_names_or_nonzero_results():
    analysis = {"scratch_measurements":{"S":{"status":"measured","wound_area_pct":0},
                                        "failed":{"status":"not_detected"}},
                "transwell_measurements":{"T":{"cell_count":0},"bad":{}},
                "ihc_measurements":[{"image_uid":"D"},{"image_uid":"D"}]}
    assert other_assay_uids(analysis, "transwell") == {"S","D"}
    assert other_assay_uids(analysis, "scratch") == {"T","D"}
    assert other_assay_uids({}, "scratch") == set()
