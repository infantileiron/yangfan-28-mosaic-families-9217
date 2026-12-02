import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from sklearn.metrics.pairwise import euclidean_distances

from .swatches import NEIGHBORS

BANDWIDTH_RATIO = 0.7


def build_affinity(features):
    distances = euclidean_distances(features)
    np.fill_diagonal(distances, np.inf)
    closest = np.argsort(distances, axis=1, kind="stable")[:, :NEIGHBORS]
    edges = np.zeros_like(distances, dtype=bool)
    np.put_along_axis(edges, closest, True, axis=1)
    edges |= edges.T

    positive = distances[edges & (distances > 1e-9)]
    if not len(positive):
        raise ValueError("近邻图无可用的正距离。请补录响应不同的拼样。")
    bandwidth = BANDWIDTH_RATIO * float(np.median(positive))
    weights = np.zeros_like(distances)
    weights[edges] = np.exp(-0.5 * (distances[edges] / bandwidth) ** 2)
    graph = csr_matrix(weights)
    graph.eliminate_zeros()
    components = connected_components(graph, directed=False, return_labels=False)
    if components != 1:
        raise ValueError(f"相似图断成 {components} 块。请补齐过渡拼样或把互不相干的试铺区分开计算。")
    return graph, weights, bandwidth


def normalized_cut(weights, labels):
    cut = 0.0
    for group in np.unique(labels):
        members = labels == group
        cut += weights[np.ix_(members, ~members)].sum() / weights[members].sum()
    return float(cut)
