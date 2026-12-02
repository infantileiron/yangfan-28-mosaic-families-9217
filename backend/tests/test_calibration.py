"""基准标尺对齐与谱分族的纯算法测试（不依赖数据库）。"""
import copy

import pytest

from src.business.algorithm import analyze
from src.business.calibration import (
    CHANNELS,
    Reading,
    Transform,
    align_rows,
    build_instrument_graph,
    compose,
    fit_transform,
    pick_reference,
    readings_from_records,
    reference_paths,
    transforms_to_reference,
)
from src.business.demo import demo_calibration, demo_rows


def reading(instrument, swatch, values):
    return Reading(instrument, swatch, dict(zip(CHANNELS, values)))


def drift(values, slope, intercept):
    return [min(1.0, max(0.0, (v - intercept) / slope)) for v in values]


def test_fit_transform_recovers_affine_drift():
    reference = [[0.2 + 0.1 * i] * 5 for i in range(4)]
    source = [drift(v, 1.1, 0.05) for v in reference]
    left = [reading("A", f"S{i}", source[i]) for i in range(4)]
    right = [reading("R", f"S{i}", reference[i]) for i in range(4)]
    transform = fit_transform(left, right)
    # 还原关系应为 r ≈ 1.1*a + 0.05（岭先验带来极小收缩）。
    assert transform.slope[CHANNELS[0]] == pytest.approx(1.1, abs=1e-3)
    assert transform.intercept[CHANNELS[0]] == pytest.approx(0.05, abs=1e-3)


def test_fit_transform_requires_shared_swatch():
    with pytest.raises(ValueError):
        fit_transform([reading("A", "S1", [0.5] * 5)], [reading("R", "S2", [0.5] * 5)])


def test_composition_matches_chained_affine():
    first = Transform({c: 0.9 for c in CHANNELS}, {c: -0.02 for c in CHANNELS})
    second = Transform({c: 1.1 for c in CHANNELS}, {c: 0.05 for c in CHANNELS})
    composite = compose(second, first)
    value = 0.4
    expected = 1.1 * (0.9 * value - 0.02) + 0.05
    assert composite.slope[CHANNELS[0]] * value + composite.intercept[CHANNELS[0]] == pytest.approx(expected)


def test_apply_clamps_to_unit_interval():
    transform = Transform({c: 1.0 for c in CHANNELS}, {c: 0.5 for c in CHANNELS})
    out = transform.apply({c: 0.9 for c in CHANNELS})
    assert all(out[c] == 1.0 for c in CHANNELS)


def test_graph_connects_only_instruments_sharing_swatch():
    readings = [
        reading("R", "RA", [0.2] * 5), reading("A", "RA", [0.3] * 5),
        reading("A", "AB", [0.4] * 5), reading("B", "AB", [0.5] * 5),
        reading("X", "SOLO", [0.6] * 5),
    ]
    graph = build_instrument_graph(readings)
    assert graph["R"] == {"A"}
    assert graph["A"] == {"R", "B"}
    assert graph["B"] == {"A"}
    assert graph["X"] == set()


def test_pick_reference_prefers_explicit_then_largest_component_smallest_code():
    graph = {"R": {"A"}, "A": {"R"}, "X": set()}
    assert pick_reference(graph, preferred="R") == "R"
    # 无显式指定时取最大连通分量里编号最小者；{A,R} 中 A 的字符串编号最小。
    assert pick_reference(graph) == "A"
    bigger = {**graph, "R": {"A", "C"}, "C": {"R"}}
    assert pick_reference(bigger) == "A"  # 三分量 {A,R,C} 中编号最小仍是 A


def test_multi_hop_path_and_transform():
    ra = {f"RA{i}": [0.2 + 0.1 * i] * 5 for i in range(4)}
    ab = {f"AB{i}": [0.5 + 0.05 * i] * 5 for i in range(2)}
    readings = []
    for swatch, value in ra.items():
        readings += [reading("R", swatch, value), reading("A", swatch, drift(value, 1.1, 0.05))]
    for swatch, value in ab.items():
        readings += [reading("A", swatch, value), reading("B", swatch, drift(value, 0.9, -0.02))]
    paths = reference_paths(readings, "R")
    assert paths["B"] == ["R", "A", "B"]
    transforms = transforms_to_reference(readings, "R", paths)
    assert set(transforms) == {"R", "A", "B"}
    assert transforms["R"].slope[CHANNELS[0]] == 1.0


def test_align_rows_holds_disconnected_instrument():
    readings = [
        reading("R", "S1", [0.4] * 5), reading("A", "S1", [0.45] * 5),
        reading("X", "S9", [0.5] * 5),
    ]
    rows = [
        {"sample_id": "Z1", "source_tray": "T", "instrument_code": "A", "side_mm": 180,
         **{c: 0.4 for c in CHANNELS}},
        {"sample_id": "Z2", "source_tray": "T", "instrument_code": "X", "side_mm": 180,
         **{c: 0.4 for c in CHANNELS}},
    ]
    aligned, held = align_rows(rows, "R", readings)
    assert [r["sample_id"] for r in aligned] == ["Z1"]
    assert [r["sample_id"] for r in held] == ["Z2"]
    assert "留待校准" in held[0]["hold_reason"]


def test_readings_from_records_accepts_flat_and_nested():
    flat = [{"instrument_code": "R", "swatch_code": "S", **{c: 0.5 for c in CHANNELS}}]
    nested = [{"instrument_code": "R", "swatch_code": "S", "values": {c: 0.5 for c in CHANNELS}}]
    assert readings_from_records(flat)[0].values == readings_from_records(nested)[0].values


def test_analyze_aligns_multi_instrument_and_keeps_demo_assertions():
    from src.business.profile import PROFILE

    result = analyze(demo_rows(), 2, "YP-REF-01", demo_calibration())
    by_id = {row["sample_id"]: row for row in result["rows"]}
    assert result["reference_instrument"] == "YP-REF-01"
    assert result["held_rows"] == []
    for assertion in PROFILE["verification"]["assertions"]:
        actual = by_id[assertion["sample_id"]][assertion["key"]]
        if "value" in assertion:
            assert actual == assertion["value"]
        else:
            assert assertion["min"] <= actual <= assertion["max"]


def test_analyze_marks_orphan_instrument_as_held():
    rows = copy.deepcopy(demo_rows())
    for row in rows[:6]:
        row["instrument_code"] = "YP-ORPHAN-9"
    result = analyze(rows, 2, "YP-REF-01", demo_calibration())
    assert len(result["held_rows"]) == 6
    assert {r["decision"] for r in result["held_rows"]} == {"留待校准"}
    assert len(result["rows"]) == len(rows) - 6
    # 留待校准样片不进入任何夹具族。
    assert all(r["family"] is None for r in result["held_rows"])


def test_analyze_without_calibration_treats_all_as_one_scale():
    result = analyze(demo_rows(), 2)
    assert result["held_rows"] == []
    assert len(result["rows"]) == 72
    assert all(r["aligned"] is True for r in result["rows"])


def test_alignment_rescales_non_reference_readings_toward_reference():
    from src.business.calibration import align_rows, readings_from_records

    rows = demo_rows()
    non_ref = next(r for r in rows if r["instrument_code"] != "YP-REF-01")
    aligned, held = align_rows(rows, "YP-REF-01", readings_from_records(demo_calibration()))
    assert held == []
    converted = next(r for r in aligned if r["sample_id"] == non_ref["sample_id"])
    assert any(converted[c] != non_ref[c] for c in CHANNELS)


def test_fixture_board_lists_held_samples_and_instruments():
    from src.business.fixture_board import fixture_board

    rows = [
        {"sample_id": "S1", "source_tray": "T1", "instrument_code": "R", "side_mm": 180,
         "family": "F-01", "is_representative": True, "decision": "夹具代表样", "aligned": True},
        {"sample_id": "S2", "source_tray": "T2", "instrument_code": "A", "side_mm": 180,
         "family": "F-01", "is_representative": False, "decision": "归族试拼", "aligned": True},
    ]
    held = [{"sample_id": "H1", "hold_reason": "留待校准"}]
    board = fixture_board(rows, ["S1"], held)
    assert board["held_sample_ids"] == ["H1"]
    assert board["fixtures"][0]["instruments"] == ["A", "R"]
    assert board["fixtures"][0]["fixture_release_ready"] is True
    assert board["fixtures"][0]["ready_sample_ids"] == ["S1"]
