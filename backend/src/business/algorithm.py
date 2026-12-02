from .families import classify, describe_families
from .graph import build_affinity, normalized_cut
from .swatches import prepare_swatches


def analyze(rows, parameter):
    swatches, features, family_count = prepare_swatches(rows, parameter)
    graph, weights, bandwidth = build_affinity(features)
    assigned, baseline = classify(graph, features, family_count)
    output = describe_families(swatches, weights, assigned)
    needs_check = sum(row["decision"] == "返台对照" for row in output)
    return {
        "summary": f"{len(output)} 块拼样归入 {family_count} 个夹具族，{needs_check} 块安排返台对照。",
        "rows": output,
        "metrics": [
            {"label": "拼样节点", "value": len(output)},
            {"label": "无向相似边", "value": graph.nnz // 2},
            {"label": "核带宽", "value": round(bandwidth, 6)},
            {"label": "谱分族归一化割", "value": round(normalized_cut(weights, assigned), 6)},
            {"label": "质心分组归一化割", "value": round(normalized_cut(weights, baseline), 6)},
            {"label": "返台对照数", "value": needs_check},
        ],
        "notes": [
            "源托盘和拼样号只用于交接和稳定编号，聚类只使用实测响应。",
            "归一化割衡量同一近邻图被跨族边切断的相对权重，数值较小表明局部相似关系保留较多。",
            "代表样以族内加权相似度与族内边占比的乘积排名。族内边占比低于 0.96 的样片返台对照。",
        ],
    }
