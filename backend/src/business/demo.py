from math import cos, exp, sin, tau
from random import Random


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
            rows.append({
                "sample_id": f"YP-M{len(rows) + 1:02}",
                "source_tray": f"JP-托盘-{step % 4 + 1:02}",
                "side_mm": 180,
                "rotation_match": round(level + rotational_bias / 2, 4),
                "mirror_match": round(level - rotational_bias / 2, 4),
                "vertical_continuity": round(0.5 + edge_bias / 2, 4),
                "horizontal_continuity": round(0.5 - edge_bias / 2, 4),
                "interior_density": round(density, 4),
            })
    return rows
