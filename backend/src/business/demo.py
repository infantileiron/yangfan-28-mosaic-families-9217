from math import cos, exp, sin, tau
from random import Random

# 基准仪与两台换班仪器：样片按编号轮转来源，校准读数用于对齐到基准仪。
INSTRUMENTS = ("YP-REF-01", "YP-A-02", "YP-B-03")
CALIBRATION_SWATCHES = ("CAL-01", "CAL-02", "CAL-03", "CAL-04")
# 演示断言涉及的关键样片固定由基准仪测量，其余样片在三台仪器间轮转，
# 既保留历史分族口径，又覆盖换班仪器对齐到基准标尺的场景。
PINNED_REFERENCE_SAMPLES = {"YP-M01", "YP-M10", "YP-M12", "YP-M50", "YP-M51"}


def demo_rows():
    rng = Random(282026)
    rows = []
    for group, count in enumerate((32, 40)):
        for step in range(count):
            theta = tau * step / count
            notch = exp(-(8 * sin(theta / 2)) ** 2)
            radius = 0.28 + 0.08 * notch if group == 0 else 0.71 - 0.16 * notch
            rotational_bias = radius * cos(theta) + rng.gauss(0, 0.003)
            edge_bias = radius * sin(theta) + rng.gauss(0, 0.003)
            density = 0.5 + 0.14 * cos(2 * theta) + rng.gauss(0, 0.012)
            level = rng.uniform(0.45, 0.55)
            sample_id = f"YP-M{len(rows) + 1:02}"
            instrument = (
                INSTRUMENTS[0]
                if sample_id in PINNED_REFERENCE_SAMPLES
                else INSTRUMENTS[len(rows) % len(INSTRUMENTS)]
            )
            rows.append({
                "sample_id": sample_id,
                "source_tray": f"JP-托盘-{step % 4 + 1:02}",
                "instrument_code": instrument,
                "side_mm": 180,
                "rotation_match": round(level + rotational_bias / 2, 4),
                "mirror_match": round(level - rotational_bias / 2, 4),
                "vertical_continuity": round(0.5 + edge_bias / 2, 4),
                "horizontal_continuity": round(0.5 - edge_bias / 2, 4),
                "interior_density": round(density, 4),
            })
    return rows


def _clamp(value):
    return min(1.0, max(0.0, value))


def demo_calibration():
    """同一校准片在三台仪器上的读数，非基准仪带稳定的换班偏差。

    基准仪读数取一组固定基线；A 仪各通道有正偏置与轻微斜率差，B 仪有
    负偏置，保证仿射拟合能把 A、B 标尺拉回基准仪标尺。
    """
    rng = Random(7282026)
    base_levels = {
        "rotation_match": 0.52,
        "mirror_match": 0.48,
        "vertical_continuity": 0.55,
        "horizontal_continuity": 0.45,
        "interior_density": 0.6,
    }
    # 每台仪器相对基准仪的 (斜率, 截距) 偏差，模拟换班后的小幅标尺漂移。
    drift = {
        "YP-REF-01": (1.0, 0.0),
        "YP-A-02": (1.008, 0.003),
        "YP-B-03": (0.994, -0.002),
    }
    records = []
    for index, swatch in enumerate(CALIBRATION_SWATCHES):
        swing = 0.06 * cos(tau * index / len(CALIBRATION_SWATCHES))
        reference_values = {
            channel: _clamp(level + swing + rng.gauss(0, 0.002))
            for channel, level in base_levels.items()
        }
        for instrument in INSTRUMENTS:
            slope, intercept = drift[instrument]
            records.append({
                "instrument_code": instrument,
                "swatch_code": swatch,
                "values": {
                    channel: round(_clamp((value - intercept) / slope), 4)
                    for channel, value in reference_values.items()
                },
            })
    return records
