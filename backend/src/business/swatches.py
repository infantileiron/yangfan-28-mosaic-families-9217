import numpy as np

MAX_SWATCHES = 600
NEIGHBORS = 5


def prepare_swatches(rows, desired_families):
    if int(desired_families) != desired_families:
        raise ValueError("目标夹具族数必须是整数。")
    families = int(desired_families)
    if len(rows) < max(NEIGHBORS + 1, 3 * families):
        raise ValueError("拼样布点不足。每个目标夹具族至少录入三个样片，并保证有六个以上样片。")
    if len(rows) > MAX_SWATCHES:
        raise ValueError("一次最多处理 600 块拼样。请按试铺区拆分。")
    sizes = {row["side_mm"] for row in rows}
    if any(int(side) != side for side in sizes):
        raise ValueError("样片边长须按整数毫米登记。")
    if len(sizes) != 1:
        raise ValueError("同次分族要求样片边长一致。请按夹具规格分别计算。")

    ordered = sorted(rows, key=lambda row: row["sample_id"])
    features = np.asarray([
        [
            row["rotation_match"] - row["mirror_match"],
            row["vertical_continuity"] - row["horizontal_continuity"],
            0.25 * row["interior_density"],
        ]
        for row in ordered
    ])
    if np.unique(features, axis=0).shape[0] < 2 * families:
        raise ValueError("不同响应组合不足，无法区分所有目标夹具族。")
    return ordered, features, families
