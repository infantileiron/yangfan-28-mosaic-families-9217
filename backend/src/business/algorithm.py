from .calibration import align_rows, pick_reference, readings_from_records
from .families import classify, describe_families
from .graph import build_affinity, normalized_cut
from .swatches import prepare_swatches


def _hold_view(row):
    return {
        "sample_id": row["sample_id"],
        "source_tray": row["source_tray"],
        "side_mm": int(row["side_mm"]),
        "instrument_code": row["instrument_code"],
        "aligned": False,
        "family": None,
        "representative_id": None,
        "same_family_share": None,
        "affinity_degree": 0,
        "is_representative": False,
        "decision": "留待校准",
        "hold_reason": row.get("hold_reason", "仪器接不上基准仪标尺，留待校准"),
    }


def analyze(rows, parameter, reference_instrument=None, calibration_readings=None):
    """谱分族主流程，带换班仪器偏差的基准标尺对齐。

    ``calibration_readings`` 为各台仪器对同一校准片的读数记录（字典列表）；
    样片行通过 ``instrument_code`` 标明来源仪器。能借共测校准片接到基准仪
    的样片先换算到基准仪标尺再分族；接不上的样片不参与谱分族，进入
    ``held_rows`` 留待校准。
    """
    readings = readings_from_records(calibration_readings or [])
    instruments = {row.get("instrument_code") for row in rows if row.get("instrument_code")}
    if not readings:
        # 没有校准记录时不做跨仪器换算：所有样片视作同一（基准）标尺。
        reference = reference_instrument or (min(instruments) if instruments else "REF-01")
        aligned = [{**row, "instrument_code": row.get("instrument_code") or reference, "aligned": True} for row in rows]
        held_rows = []
    else:
        from .calibration import build_instrument_graph

        graph = build_instrument_graph(readings)
        reference = pick_reference(graph, preferred=reference_instrument)
        aligned, held = align_rows(rows, reference, readings)
        held_rows = [_hold_view(row) for row in held]
        for row in aligned:
            row["aligned"] = True

    swatches, features, family_count = prepare_swatches(aligned, parameter)
    graph, weights, bandwidth = build_affinity(features)
    assigned, baseline = classify(graph, features, family_count)
    output = describe_families(swatches, weights, assigned)
    needs_check = sum(row["decision"] == "返台对照" for row in output)
    held_count = len(held_rows)
    held_note = f"，{held_count} 块接不上基准仪标尺、留待校准" if held_count else ""
    return {
        "summary": (
            f"{len(output)} 块拼样在基准仪 {reference} 标尺下归入 {family_count} 个夹具族，"
            f"{needs_check} 块安排返台对照{held_note}。"
        ),
        "reference_instrument": reference,
        "rows": output,
        "held_rows": held_rows,
        "metrics": [
            {"label": "拼样节点", "value": len(output)},
            {"label": "留待校准数", "value": held_count},
            {"label": "无向相似边", "value": graph.nnz // 2},
            {"label": "核带宽", "value": round(bandwidth, 6)},
            {"label": "谱分族归一化割", "value": round(normalized_cut(weights, assigned), 6)},
            {"label": "质心分组归一化割", "value": round(normalized_cut(weights, baseline), 6)},
            {"label": "返台对照数", "value": needs_check},
        ],
        "notes": [
            "源托盘、拼样号和仪器号只用于交接和稳定编号，聚类只使用换算到基准标尺后的实测响应。",
            "归一化割衡量同一近邻图被跨族边切断的相对权重，数值较小表明局部相似关系保留较多。",
            "代表样以族内加权相似度与族内边占比的乘积排名。族内边占比低于 0.96 的样片返台对照。",
            "仪器标尺经共测校准片逐段仿射换算到基准仪；接不上基准仪的样片不参与分族，留待校准。",
        ],
    }
