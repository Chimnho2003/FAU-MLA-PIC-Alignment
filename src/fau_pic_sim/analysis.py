"""Surface analysis of point clouds: normals, roughness, edges. Each method is swappable.

Pick a method by name in `AnalysisConfig` or register a new function in the
`*_METHODS` dicts. All methods take plain numpy arrays (um) and return numpy arrays.

Truth is only used for validation (`validate_*`), never by the estimators.
"""

from dataclasses import dataclass, field

import numpy as np
from scipy.spatial import cKDTree

# ---------- normals -------------------------------------------------------------


def normals_pca_knn(points, k=20, viewpoint=(1e4, 0.0, 1e4)):
    """Normal = smallest eigenvector of the k-nearest-neighbour covariance.

    Orientation: flip each normal so it points toward `viewpoint` (a far point on
    the +x/+z side). This works for the synthetic PIC/FAU/MLA geometry, where
    all outward normals have a positive x or z component. Real data needs a
    better rule (e.g. consistent propagation).
    """
    tree = cKDTree(points)
    _, idx = tree.query(points, k=k)
    nb = points[idx]  # (N, k, 3)
    nb = nb - nb.mean(axis=1, keepdims=True)
    cov = np.einsum("nki,nkj->nij", nb, nb)
    _, vecs = np.linalg.eigh(cov)  # ascending eigenvalues
    n = vecs[:, :, 0]
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    to_view = np.asarray(viewpoint) - points
    flip = np.einsum("ni,ni->n", n, to_view) < 0
    n[flip] *= -1
    return n


NORMAL_METHODS = {"pca_knn": normals_pca_knn}


# ---------- roughness -----------------------------------------------------------


def roughness_global_plane(points):
    """Fit one plane to the points. Returns (Sq, Sa, normal). Sq = RMS, Sa = mean |h|.

    Only valid for a flat region (top surface, facet, lid, substrate).
    """
    c = points.mean(axis=0)
    centered = points - c
    _, vecs = np.linalg.eigh(centered.T @ centered)
    n = vecs[:, 0]
    h = centered @ n
    return float(np.sqrt(np.mean(h * h))), float(np.mean(np.abs(h))), n


def roughness_local_patch(points, k=20):
    """Local residual: for each point, fit a plane to its k neighbours and take
    the point's height above that plane. Works on curved surfaces too.

    Residual of a least-squares plane through k noisy points is biased low by
    sqrt((k-3)/k); the unbiased RMS is rms * sqrt(k/(k-3)). Returns (Sq, Sa, h).
    """
    tree = cKDTree(points)
    _, idx = tree.query(points, k=k)
    nb = points[idx]
    c = nb.mean(axis=1, keepdims=True)
    cen = nb - c
    cov = np.einsum("nki,nkj->nij", cen, cen)
    _, vecs = np.linalg.eigh(cov)
    n = vecs[:, :, 0]  # (N, 3)
    h = np.einsum("ni,ni->n", points - c[:, 0, :], n)
    corr = np.sqrt(k / (k - 3))
    sq = float(np.sqrt(np.mean(h * h)) * corr)
    sa = float(np.mean(np.abs(h)) * corr)
    return sq, sa, h


def roughness_sphere_fit(points):
    """Fit a sphere (least squares, algebraic) to a lens cap, then residual = |p - c| - R.

    For curved MLA lenses a plane fit leaves the lens shape in the residual, so
    the sphere is removed first. Returns (Sq, Sa, residual). Global, not local.
    """
    A = np.column_stack([2 * points, np.ones(len(points))])
    b = np.sum(points * points, axis=1)
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    c = sol[:3]
    R = float(np.sqrt(max(sol[3] + c @ c, 1e-12)))
    h = np.linalg.norm(points - c, axis=1) - R
    return float(np.sqrt(np.mean(h * h))), float(np.mean(np.abs(h))), h


ROUGHNESS_METHODS = {
    "global_plane": roughness_global_plane,
    "local_patch": roughness_local_patch,
    "sphere_fit": roughness_sphere_fit,
}


# ---------- edges ---------------------------------------------------------------


def edges_normal_jump(points, normals, k=12, angle_deg=20.0):
    """Flag a point when its normal differs from a neighbour's by more than angle_deg.

    Catches facet/top corners, lens-to-substrate rims and fiber-end rings.
    Returns a boolean mask.
    """
    tree = cKDTree(points)
    _, idx = tree.query(points, k=k)
    dots = np.einsum("ni,nki->nk", normals, normals[idx])
    cosmin = np.min(dots[:, 1:], axis=1)  # skip self (index 0)
    return cosmin < np.cos(np.radians(angle_deg))


def edges_surface_variation(points, k=12, variation=0.001):
    """Flag a point when the local PCA surface variation is high.

    Surface variation = lambda_min / (sum of eigenvalues) of the k-NN covariance
    (Pauly et al. 2002). A flat patch gives ~0, a corner or rim gives a large value.
    Returns a boolean mask.
    """
    tree = cKDTree(points)
    _, idx = tree.query(points, k=k)
    nb = points[idx] - points[idx].mean(axis=1, keepdims=True)
    cov = np.einsum("nki,nkj->nij", nb, nb)
    w = np.linalg.eigvalsh(cov)  # ascending
    total = np.maximum(w.sum(axis=1), 1e-12)
    return (w[:, 0] / total) > variation


EDGE_METHODS = {"normal_jump": edges_normal_jump, "surface_variation": edges_surface_variation}


def truth_edges_label_boundary(points, labels, k=8, ignore=()):
    """Truth edge = a point with a different-label neighbour among its k nearest.

    Labels in `ignore` do not create edges (e.g. fiber end faces: a material
    boundary with no height step, so no geometric edge).
    """
    tree = cKDTree(points)
    _, idx = tree.query(points, k=k)
    other = labels[idx] != labels[:, None]
    ign = np.isin(labels, list(ignore))
    other = other & ~ign[idx] & ~ign[:, None]
    return np.any(other[:, 1:], axis=1)


# ---------- validation ----------------------------------------------------------


def validate_normals(est, truth):
    """Angle error (deg) between estimated and ideal normals, sign-free."""
    d = np.clip(np.abs(np.einsum("ni,ni->n", est, truth)), 0, 1)
    ang = np.degrees(np.arccos(d))
    return {
        "median_deg": float(np.median(ang)),
        "p95_deg": float(np.percentile(ang, 95)),
        "mean_deg": float(ang.mean()),
    }


def validate_edges(pred, truth, points, tol_um=3.0):
    """Precision / recall / F1. A predicted point is correct if a truth edge point
    lies within tol_um; a truth edge point is found if a predicted point lies within tol_um."""
    if pred.sum() == 0 or truth.sum() == 0:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}
    tree_truth = cKDTree(points[truth])
    tree_pred = cKDTree(points[pred])
    d_pred, _ = tree_truth.query(points[pred], k=1)
    d_truth, _ = tree_pred.query(points[truth], k=1)
    precision = float(np.mean(d_pred <= tol_um))
    recall = float(np.mean(d_truth <= tol_um))
    f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    return {"precision": precision, "recall": recall, "f1": f1}


# ---------- pipeline ------------------------------------------------------------


@dataclass
class AnalysisConfig:
    normal_method: str = "pca_knn"
    normal_k: int = 20
    roughness_method: str = "local_patch"
    roughness_k: int = 20
    label_methods: dict = field(default_factory=dict)  # per-label override, e.g. {"mla_lens": "sphere_fit"}
    edge_method: str = "surface_variation"
    edge_k: int = 12
    edge_angle_deg: float = 20.0
    edge_tol_um: float = 3.0
    edge_variation: float = 0.001  # surface-variation threshold (0.02 misses the 18 deg MLA rim)
    edge_ignore_labels: tuple = ()  # labels that make no geometric edge (FAU fiber ends)
    extra: dict = field(default_factory=dict)


def analyse_cloud(points, truth_normals, labels, label_names, cfg=None):
    """Run all three analyses on one part and validate against truth.

    Returns a dict: estimated normals, edge mask, per-label roughness, and metrics.
    """
    cfg = cfg or AnalysisConfig()
    normals = NORMAL_METHODS[cfg.normal_method](points, k=cfg.normal_k)
    if cfg.edge_method == "normal_jump":
        edge_pred = edges_normal_jump(points, normals, k=cfg.edge_k, angle_deg=cfg.edge_angle_deg)
    else:
        edge_pred = EDGE_METHODS[cfg.edge_method](points, k=cfg.edge_k, variation=cfg.edge_variation)
    ignore = tuple(cfg.edge_ignore_labels)
    edge_truth = truth_edges_label_boundary(points, labels, ignore=ignore)
    scored = ~np.isin(labels, list(ignore))  # ignored labels are left out of the edge score
    rough_fn = ROUGHNESS_METHODS[cfg.roughness_method]

    rough = {}
    for lab_code in np.unique(labels):
        mask = labels == lab_code
        name = label_names[int(lab_code)]
        if mask.sum() < 50:
            continue
        sub = points[mask]
        method = cfg.label_methods.get(name, cfg.roughness_method)
        rough_fn = ROUGHNESS_METHODS[method]
        if method == "local_patch":
            sq, sa, _ = rough_fn(sub, k=cfg.roughness_k)
        elif method == "sphere_fit":
            # one sphere per lens: group points by nearest lens centre along y
            # lens centres at (i - (N-1)/2) * pitch, i = 0..N-1; nearest centre wins
            pitch, N = cfg.extra["group_pitch_um"], cfg.extra["group_count"]
            groups = np.clip(np.round(sub[:, 1] / pitch + (N - 1) / 2.0), 0, N - 1).astype(int)
            resid = []
            for g in np.unique(groups):
                _, _, h = rough_fn(sub[groups == g])
                resid.append(h)
            h = np.concatenate(resid)
            sq, sa = float(np.sqrt(np.mean(h * h))), float(np.mean(np.abs(h)))
        else:
            sq, sa, _ = rough_fn(sub)
        rough[name] = {"Sq_um": sq, "Sa_um": sa, "Sq_nm": sq * 1000, "Sa_nm": sa * 1000, "points": int(mask.sum())}

    return {
        "normals": normals,
        "edge_pred": edge_pred,
        "edge_truth": edge_truth,
        "roughness": rough,
        "metrics": {
            "normals": validate_normals(normals, truth_normals),
            "edges": validate_edges(edge_pred[scored], edge_truth[scored], points[scored], tol_um=cfg.edge_tol_um),
            "edge_truth_points": int(edge_truth[scored].sum()),
            "edge_pred_points": int(edge_pred[scored].sum()),
        },
        "methods": {
            "normals": cfg.normal_method,
            "roughness": cfg.roughness_method,
            "edges": cfg.edge_method,
        },
    }
