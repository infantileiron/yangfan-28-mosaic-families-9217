"""换班仪器偏差的基准标尺对齐。

同一校准片（swatch）在多台仪器上都有读数时，可以把一台仪器的标尺
换算到基准仪标尺。仪器是节点，共享同一校准片的两台仪器之间连边，
沿基准仪到目标仪器的路径逐段仿射换算并复合；接不上基准仪的仪器
没有可用路径，其样片留待校准（held）。
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

# 五个实测响应通道，全部限定在 0–1，换算后越界的读数截断回区间。
CHANNELS = (
    "rotation_match",
    "mirror_match",
    "vertical_continuity",
    "horizontal_continuity",
    "interior_density",
)
# 读数标尺的合法区间（与 profile.json 中各通道约束一致）。
VALUE_MIN = 0.0
VALUE_MAX = 1.0
# x 方向有效方差低于该阈值时，无法稳定拟合斜率，退回恒等换算。
MIN_VARIANCE = 1e-12
# 恒等先验的岭回归权重，避免单/双校准片时斜率被噪声放大。
RIDGE_PRIOR = 1e-6


@dataclass(frozen=True)
class Reading:
    """一台仪器对一块校准片的五通道读数。"""

    instrument: str
    swatch: str
    values: dict


@dataclass(frozen=True)
class Transform:
    """逐通道仿射换算：reference_value = slope * instrument_value + intercept。"""

    slope: dict
    intercept: dict

    @classmethod
    def identity(cls) -> "Transform":
        return cls(
            slope={channel: 1.0 for channel in CHANNELS},
            intercept={channel: 0.0 for channel in CHANNELS},
        )

    def apply(self, values: dict) -> dict:
        return {
            channel: clamp(float(self.slope[channel] * values[channel] + self.intercept[channel]))
            for channel in CHANNELS
        }


def clamp(value: float) -> float:
    return min(VALUE_MAX, max(VALUE_MIN, value))


def fit_transform(source: list[Reading], target: list[Reading]) -> Transform:
    """按共测校准片，拟合 source 标尺到 target 标尺的逐通道仿射换算。

    两个读数列表按校准片编号配对，仅取双方都测过的校准片。
    通道间相互独立，分别做带恒等先验的一元岭回归；某通道有效方差
    不足时退回恒等（斜率 1、截距 0），避免在单一读数上外推。
    """
    target_by_swatch = {reading.swatch: reading for reading in target}
    pairs = [(reading, target_by_swatch[reading.swatch])
             for reading in source if reading.swatch in target_by_swatch]
    if not pairs:
        raise ValueError("两台仪器没有共同校准片，无法拟合标尺换算。")
    slope, intercept = {}, {}
    for channel in CHANNELS:
        x = np.array([left.values[channel] for left, _ in pairs], dtype=float)
        y = np.array([right.values[channel] for _, right in pairs], dtype=float)
        x_var = float(np.var(x))
        if x_var <= MIN_VARIANCE:
            slope[channel], intercept[channel] = 1.0, 0.0
            continue
        x_mean, y_mean = float(x.mean()), float(y.mean())
        denom = float(np.sum((x - x_mean) ** 2)) + RIDGE_PRIOR
        a = float(np.sum((x - x_mean) * (y - y_mean)) / denom)
        b = y_mean - a * x_mean
        slope[channel], intercept[channel] = a, b
    return Transform(slope=slope, intercept=intercept)


def compose(outer: Transform, inner: Transform) -> Transform:
    """复合两段换算：先 inner 再 outer（outer ∘ inner）。"""
    return Transform(
        slope={c: outer.slope[c] * inner.slope[c] for c in CHANNELS},
        intercept={c: outer.slope[c] * inner.intercept[c] + outer.intercept[c] for c in CHANNELS},
    )


def readings_from_records(records: list[dict]) -> list[Reading]:
    """把持久层的校准读数记录（字典）转成 Reading。

    兼容两种形态：扁平结构（通道在顶层，与服务层 payload 一致）和
    嵌套结构（通道放在 ``values`` 字典里，与演示数据/模型存储一致）。
    """
    readings = []
    for record in records:
        values = record.get("values", record)
        readings.append(Reading(
            instrument=record["instrument_code"],
            swatch=record["swatch_code"],
            values={channel: values[channel] for channel in CHANNELS},
        ))
    return readings


def build_instrument_graph(readings: list[Reading]) -> dict[str, set[str]]:
    """仪器为节点，共享同一校准片的两台仪器连无向边。"""
    swatch_instruments: dict[str, set[str]] = {}
    for reading in readings:
        swatch_instruments.setdefault(reading.swatch, set()).add(reading.instrument)
    graph: dict[str, set[str]] = {}
    for instruments in swatch_instruments.values():
        if len(instruments) < 2:
            for instrument in instruments:
                graph.setdefault(instrument, set())
            continue
        for instrument in instruments:
            graph.setdefault(instrument, set()).update(other for other in instruments if other != instrument)
    return graph


def pick_reference(graph: dict[str, set[str]], preferred: str | None = None) -> str:
    """选择基准仪：优先显式指定且在图中的基准仪，否则取最大连通分量里编号最小者。"""
    if preferred and preferred in graph:
        return preferred
    if not graph:
        raise ValueError("没有任何仪器读数，无法选择基准仪。")
    visited: set[str] = set()
    components = []
    for start in graph:
        if start in visited:
            continue
        queue = deque([start])
        component = []
        visited.add(start)
        while queue:
            node = queue.popleft()
            component.append(node)
            for neighbour in graph[node]:
                if neighbour not in visited:
                    visited.add(neighbour)
                    queue.append(neighbour)
        components.append(component)
    largest = sorted(components, key=lambda members: (-len(members), min(members)))[0]
    return min(largest)


def reference_paths(readings: list[Reading], reference: str) -> dict[str, list[str]]:
    """BFS 求基准仪到各仪器的最短路径（含基准仪自身的单节点路径）。"""
    graph = build_instrument_graph(readings)
    if reference not in graph:
        raise ValueError(f"基准仪 {reference} 不在仪器关系图中。")
    paths = {reference: [reference]}
    queue = deque([reference])
    while queue:
        node = queue.popleft()
        for neighbour in sorted(graph[node]):
            if neighbour not in paths:
                paths[neighbour] = paths[node] + [neighbour]
                queue.append(neighbour)
    return paths


def transforms_to_reference(
    readings: list[Reading],
    reference: str,
    paths: dict[str, list[str]] | None = None,
) -> dict[str, Transform]:
    """对每台可达仪器，给出其标尺到基准仪标尺的复合仿射换算。

    路径上相邻两台仪器的换算由它们共测校准片的读数拟合；
    基准仪自身返回恒等换算。不可达仪器不在结果中。
    """
    if paths is None:
        paths = reference_paths(readings, reference)
    by_instrument: dict[str, list[Reading]] = {}
    for reading in readings:
        by_instrument.setdefault(reading.instrument, []).append(reading)
    transforms: dict[str, Transform] = {reference: Transform.identity()}
    # BFS 路径天然保证父节点先于子节点处理，复合时父节点换算已就绪。
    for instrument in paths:
        if instrument == reference:
            continue
        path = paths[instrument]
        total = Transform.identity()
        for left, right in zip(path, path[1:]):
            step = fit_transform(by_instrument[left], by_instrument[right])
            total = compose(step, total)
        transforms[instrument] = total
    return transforms


def align_rows(rows: list[dict], reference: str, readings: list[Reading]) -> tuple[list[dict], list[dict]]:
    """把样片读数换算到基准仪标尺。

    返回 ``(aligned, held)``：仪器能借共测校准片（可多跳）接到基准仪
    的样片做换算并保留；接不上的样片原样进 held，留待校准。
    基准仪自身的样片恒等通过。
    """
    graph = build_instrument_graph(readings)
    paths = reference_paths(readings, reference) if graph else {}
    reachable = set(paths)
    transforms = transforms_to_reference(readings, reference, paths) if reachable else {}
    aligned, held = [], []
    for row in rows:
        instrument = row.get("instrument_code") or reference
        if instrument not in reachable:
            held.append({**row, "instrument_code": instrument, "hold_reason": "仪器接不上基准仪标尺，留待校准"})
            continue
        converted = {**row, "instrument_code": instrument}
        if instrument != reference:
            for channel, value in transforms[instrument].apply(row).items():
                converted[channel] = round(value, 6)
        aligned.append(converted)
    return aligned, held
