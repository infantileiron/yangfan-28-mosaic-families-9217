import numpy as np
from sklearn.cluster import KMeans, SpectralClustering

RANDOM_STATE = 282026
BOUNDARY_SUPPORT = 0.96


def classify(graph, features, family_count):
    labels = SpectralClustering(
        n_clusters=family_count,
        affinity="precomputed",
        assign_labels="cluster_qr",
        random_state=RANDOM_STATE,
    ).fit_predict(graph)
    if len(np.unique(labels)) != family_count:
        raise ValueError("谱分族未分出请求的族数。请减少目标夹具族数或补录样片。")
    baseline = KMeans(n_clusters=family_count, random_state=RANDOM_STATE, n_init=10).fit_predict(features)
    return labels, baseline


def describe_families(swatches, weights, labels):
    # Re-number scikit-learn labels by the earliest sample code of each family.
    groups = sorted(np.unique(labels), key=lambda group: np.flatnonzero(labels == group)[0])
    output = []
    for index, group in enumerate(groups, 1):
        member_indices = np.flatnonzero(labels == group)
        if len(member_indices) < 2:
            raise ValueError("至少一个谱族只有一块样片，无法计划共享夹具。")
        same_family = weights[np.ix_(member_indices, member_indices)].sum(axis=1)
        total = weights[member_indices].sum(axis=1)
        share = same_family / total
        # Use large same-family edge weight as evidence the representative contacts many similar samples.
        representative_index = int(np.argmax(same_family * share))
        representative = swatches[member_indices[representative_index]]["sample_id"]
        family = f"F-{index:02}"
        for offset, source_index in enumerate(member_indices):
            swatch = swatches[source_index]
            sample_id = swatch["sample_id"]
            if share[offset] < BOUNDARY_SUPPORT:
                action = "返台对照"
            elif sample_id == representative:
                action = "夹具代表样"
            else:
                action = "归族试拼"
            output.append({
                "sample_id": sample_id,
                "source_tray": swatch["source_tray"],
                "side_mm": int(swatch["side_mm"]),
                "instrument_code": swatch["instrument_code"],
                "aligned": swatch.get("aligned", True),
                "family": family,
                "representative_id": representative,
                "same_family_share": round(float(share[offset]), 5),
                "affinity_degree": int(np.count_nonzero(weights[source_index])),
                "is_representative": sample_id == representative,
                "decision": action,
            })
    return output
