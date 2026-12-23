"""Synthetic surfaces for PIC and FAU, sampled to point clouds (units: um).

Coordinates (both parts):
  x : facet normal direction (part surface at x = 0 faces +x)
  y : array direction (channel pitch)
  z : height

Every sample has a ground-truth normal and a label. Roughness is added as
Gaussian height noise on top of the ideal surface. Ground-truth normals are
the ideal ones (no noise).
"""

import math

import numpy as np

# Labels (int codes written to output files)
LABEL_PIC_TOP = 0
LABEL_PIC_FACET = 1
LABEL_PIC_CHANNEL = 2
LABEL_FAU_FACE = 3
LABEL_FAU_LID = 4
LABEL_FAU_FIBER = 5
LABEL_MLA_LENS = 6
LABEL_MLA_SUBSTRATE = 7
LABEL_PIC_BOTTOM = 8     # chip bottom surface
LABEL_PIC_BULK = 9       # few points in the clean bulk (no index step: weak or no signal)
LABEL_MLA_BOTTOM = 10    # substrate bottom surface
LABEL_MLA_BULK = 11      # few points in the clean MLA bulk

LABEL_NAMES = {
    LABEL_PIC_TOP: "pic_top",
    LABEL_PIC_FACET: "pic_facet",
    LABEL_PIC_CHANNEL: "pic_channel",
    LABEL_FAU_FACE: "fau_face",
    LABEL_FAU_LID: "fau_lid",
    LABEL_FAU_FIBER: "fau_fiber",
    LABEL_MLA_LENS: "mla_lens",
    LABEL_MLA_SUBSTRATE: "mla_substrate",
    LABEL_PIC_BOTTOM: "pic_bottom",
    LABEL_PIC_BULK: "pic_bulk",
    LABEL_MLA_BOTTOM: "mla_bottom",
    LABEL_MLA_BULK: "mla_bulk",
}


WG_FACTOR = 4.0      # waveguide faces: density multiplier (dense: the core is the detectable feature)
BULK_FRACTION = 0.03 # bulk points as a share of the surface points (few points inside)


def _bulk_fraction(p):
    try:
        return p.value("sampling", "bulk_fraction")
    except KeyError:
        return BULK_FRACTION


def _wg_factor(p):
    try:
        return p.value("sampling", "waveguide_density_factor")
    except KeyError:
        return WG_FACTOR


def sigma_from_ra(ra_nm):
    """Gaussian surface: Rq = sqrt(pi/2) * Ra. Returns sigma in um."""
    return math.sqrt(math.pi / 2.0) * ra_nm / 1000.0


def sigma_from_sq(sq_nm):
    """Sq is already RMS height (Rq). Returns sigma in um."""
    return sq_nm / 1000.0


def _displace(points, normals, rng, sigma):
    """Roughness as height error along the true surface normal (Gaussian, sigma um)."""
    if sigma == 0.0:
        return points
    return points + normals * rng.normal(0.0, sigma, len(points))[:, None]


def _sample_rect(rng, n, u_range, v_range):
    u = rng.uniform(u_range[0], u_range[1], n)
    v = rng.uniform(v_range[0], v_range[1], n)
    return u, v


def _count(area_um2, density_per_um2):
    return max(1, int(round(area_um2 * density_per_um2)))


def pic_cloud(p, rng, density, noise=True):
    """PIC edge: top surface (z=0), facet at x=0 tilted by facet_angle.

    Facet plane: x = z * tan(a) for z in [-t, 0]. Ledge is the top region
    close to the facet. Channels are dots on the facet at core height.
    """
    t = p.value("pic", "chip_thickness_um")
    L = p.value("pic", "facet_length_um")
    a = math.radians(p.value("pic", "facet_angle_deg"))
    N = p.value("pic", "waveguide_count")
    pitch = p.value("pic", "channel_pitch_um")
    core_h = p.value("pic", "core_height_um")
    ledge = p.value("pic", "ledge_width_um")
    sigma = sigma_from_sq(p.value("pic", "roughness_Sq_nm")) if noise else 0.0
    Y = (N - 1) * pitch
    half_y = Y / 2.0 + 2 * pitch

    pts, nrm, lab = [], [], []

    # Top surface z = 0, x in [-(L + ledge), 0]
    n_top = _count((L + ledge) * 2 * half_y, density)
    x, y = _sample_rect(rng, n_top, (-(L + ledge), 0.0), (-half_y, half_y))
    z = rng.normal(0.0, sigma, n_top)
    pts.append(np.column_stack([x, y, z]))
    nrm.append(np.tile([0.0, 0.0, 1.0], (n_top, 1)))
    lab.append(np.full(n_top, LABEL_PIC_TOP))

    # Facet x = z*tan(a), z in [-t, 0]; ideal normal (1, 0, -tan a) normalised
    n_facet = _count(t * 2 * half_y, density)
    z_f, y_f = _sample_rect(rng, n_facet, (-t, 0.0), (-half_y, half_y))
    x_f = z_f * math.tan(a)
    ideal = np.array([1.0, 0.0, -math.tan(a)])
    ideal /= np.linalg.norm(ideal)
    pts.append(_displace(np.column_stack([x_f, y_f, z_f]), np.tile(ideal, (n_facet, 1)), rng, sigma))
    nrm.append(np.tile(ideal, (n_facet, 1)))
    lab.append(np.full(n_facet, LABEL_PIC_FACET))

    # Channel markers: one dot per waveguide on the facet at core height
    ys = (np.arange(N) - (N - 1) / 2.0) * pitch
    zc = -core_h
    xc = zc * math.tan(a)
    pts.append(np.column_stack([np.full(N, xc), ys, np.full(N, zc)]))
    nrm.append(np.tile(ideal, (N, 1)))
    lab.append(np.full(N, LABEL_PIC_CHANNEL))

    # Chip bottom at z = -depth (depth = cladding + core stack + chip, as in the DHM model)
    wgH = p.value("pic", "waveguide_height_um"); wgW = p.value("pic", "waveguide_width_um")
    uc = max(0.05, core_h - wgH / 2.0)
    depth = uc + wgH + p.value("pic", "lower_cladding_um") + t
    n_bot = _count((L + ledge) * 2 * half_y, density)
    x_b, y_b = _sample_rect(rng, n_bot, (-(L + ledge), 0.0), (-half_y, half_y))
    z_b = np.full(n_bot, -depth) + rng.normal(0.0, sigma, n_bot)
    pts.append(np.column_stack([x_b, y_b, z_b]))
    nrm.append(np.tile([0.0, 0.0, -1.0], (n_bot, 1)))
    lab.append(np.full(n_bot, LABEL_PIC_BOTTOM))

    # Waveguide cores: dense samples on the four faces of each core (top, bottom, two sides), along x.
    # The core is detected because its index differs from the cladding, so its faces carry the signal.
    wg_len = L + ledge
    zc_top, zc_bot = -(uc), -(uc + wgH)
    for i in range(N):
        yc = (i - (N - 1) / 2.0) * pitch
        for kind in ("top", "bottom", "side_a", "side_b"):
            area = wg_len * (wgW if kind in ("top", "bottom") else wgH)
            n_w = _count(area, density * _wg_factor(p))
            xw = rng.uniform(-wg_len, 0.0, n_w)
            if kind in ("top", "bottom"):
                uw = rng.uniform(-wgW / 2.0, wgW / 2.0, n_w)
                zw = np.full(n_w, zc_top if kind == "top" else zc_bot)
                yw = yc + uw
                nv = np.tile([0.0, 0.0, 1.0 if kind == "top" else -1.0], (n_w, 1))
            else:
                sgn = -1.0 if kind == "side_a" else 1.0
                uw = rng.uniform(zc_bot, zc_top, n_w)
                zw = uw
                yw = np.full(n_w, yc + sgn * wgW / 2.0)
                nv = np.tile([0.0, sgn, 0.0], (n_w, 1))
            pts.append(_displace(np.column_stack([xw, yw, zw]), nv, rng, sigma))
            nrm.append(nv)
            lab.append(np.full(n_w, LABEL_PIC_CHANNEL))

    # Bulk: a few points in the clean chip volume (no index step: little or no signal),
    # a fixed share of the surface points so the picture stays surface-led
    n_bulk = max(1, int(round(_bulk_fraction(p) * sum(len(q) for q in pts))))
    x_k, y_k = _sample_rect(rng, n_bulk, (-wg_len, 0.0), (-half_y, half_y))
    z_k = rng.uniform(-depth, 0.0, n_bulk)
    pts.append(np.column_stack([x_k, y_k, z_k]))
    nrm.append(np.tile([0.0, 0.0, 1.0], (n_bulk, 1)))
    lab.append(np.full(n_bulk, LABEL_PIC_BULK))

    return _stack(pts, nrm, lab)


def fau_cloud(p, rng, density, noise=True):
    """FAU fiber block: end face at x=0 tilted by end_face_angle, lid on top.

    End face: x = z * tan(theta). Lid is a flat top at z = lid_height.
    Fiber ends: sampled rings of cladding diameter at each channel.
    """
    N = p.value("fau", "fiber_count")
    pitch = p.value("fau", "pitch_um")
    clad = p.value("fau", "cladding_diameter_um")
    theta = math.radians(p.value("fau", "end_face_angle_deg"))
    lid = p.value("fau", "lid_height_um")
    margin = p.value("fau", "block_margin_um")
    sigma = sigma_from_ra(p.value("fau", "roughness_Ra_nm")) if noise else 0.0

    Y = (N - 1) * pitch
    half_y = Y / 2.0 + margin
    half_z = clad / 2.0 + 20.0  # face extends a little beyond the fibers
    depth = margin  # lid extends back this far in -x

    pts, nrm, lab = [], [], []

    # End face: x = z*tan(theta), z in [-half_z, lid]; sampled over face area
    z_top = lid
    n_face = _count((2 * half_y) * (z_top + half_z), density)
    z_f, y_f = _sample_rect(rng, n_face, (-half_z, z_top), (-half_y, half_y))
    x_f = z_f * math.tan(theta)
    ideal = np.array([1.0, 0.0, -math.tan(theta)])
    ideal /= np.linalg.norm(ideal)
    pts.append(_displace(np.column_stack([x_f, y_f, z_f]), np.tile(ideal, (n_face, 1)), rng, sigma))
    nrm.append(np.tile(ideal, (n_face, 1)))
    lab.append(np.full(n_face, LABEL_FAU_FACE))

    # Lid top at z = lid
    n_lid = _count(depth * 2 * half_y, density)
    x_l, y_l = _sample_rect(rng, n_lid, (-depth, 0.0), (-half_y, half_y))
    z_l = np.full(n_lid, z_top)
    up = np.tile([0.0, 0.0, 1.0], (n_lid, 1))
    pts.append(_displace(np.column_stack([x_l, y_l, z_l]), up, rng, sigma))
    nrm.append(np.tile([0.0, 0.0, 1.0], (n_lid, 1)))
    lab.append(np.full(n_lid, LABEL_FAU_LID))

    # Fiber end faces: flat disks of cladding diameter, coplanar with the end face.
    # Sampled as disks (not rings) so the local normal is well-defined.
    rad = clad / 2.0
    for i in range(N):
        yc = (i - (N - 1) / 2.0) * pitch
        n_fib = _count(math.pi * rad * rad, density)
        r = rad * np.sqrt(rng.uniform(0.0, 1.0, n_fib))
        th = rng.uniform(0.0, 2 * math.pi, n_fib)
        yd = yc + r * np.sin(th)
        zd = r * np.cos(th)
        xd = zd * math.tan(theta)
        pts.append(_displace(np.column_stack([xd, yd, zd]), np.tile(ideal, (n_fib, 1)), rng, sigma))
        nrm.append(np.tile(ideal, (n_fib, 1)))
        lab.append(np.full(n_fib, LABEL_FAU_FIBER))

    return _stack(pts, nrm, lab)


def mla_cloud(p, rng, density, noise=True):
    """MLA: 1D row of spherical lenses on a flat substrate (assumption, CD not defined yet).

    Substrate top at z = 0 (flat, x in [-substrate margin, 0]); each lens is a
    spherical cap centred on the axis x = 0 at y_i, base diameter D, radius R.
    Cap surface: z = zc + sqrt(R^2 - r^2), zc = h - R, sag h = R - sqrt(R^2 - (D/2)^2).
    Ideal normal = (x, y, z - zc) / R (outward).
    """
    N = p.value("mla", "lens_count")
    pitch = p.value("mla", "lens_pitch_um")
    R = p.value("mla", "lens_radius_um")
    D = p.value("mla", "lens_base_diameter_um")
    # lateral half-width of the simulated substrate patch = half the plate height (plate_height_um).
    # substrate_thickness_um is the optical-axis thickness and is not a lateral size (fixed 2026-12-22).
    half_x = p.value("mla", "plate_height_um") / 2.0
    # lens surface: catalogue gives Ra (arithmetic mean), converted to Rq for a Gaussian surface
    sigma = sigma_from_ra(p.value("mla", "lens_roughness_Ra_nm")) if noise else 0.0
    sigma_sub = sigma_from_sq(p.value("mla", "substrate_roughness_Sq_nm")) if noise else 0.0

    a = D / 2.0
    if R <= a:
        raise ValueError("lens_radius_um must exceed half the base diameter")
    h = R - math.sqrt(R * R - a * a)  # sag
    zc = h - R

    Y = (N - 1) * pitch
    half_y = Y / 2.0 + pitch / 2.0

    pts, nrm, lab = [], [], []

    # Substrate flat region between lenses, z = 0
    n_sub = _count(2 * half_x * 2 * half_y, density)
    x_s, y_s = _sample_rect(rng, n_sub, (-half_x, half_x), (-half_y, half_y))
    # the substrate top under a lens is hidden by the lens: drop samples inside any footprint
    yc_all = (np.arange(N) - (N - 1) / 2.0) * pitch
    inside = np.zeros(n_sub, dtype=bool)
    for yc in yc_all:
        inside |= x_s * x_s + (y_s - yc) ** 2 < a * a
    x_s, y_s = x_s[~inside], y_s[~inside]
    n_sub = len(x_s)
    z_s = rng.normal(0.0, sigma_sub, n_sub)
    pts.append(np.column_stack([x_s, y_s, z_s]))
    nrm.append(np.tile([0.0, 0.0, 1.0], (n_sub, 1)))
    lab.append(np.full(n_sub, LABEL_MLA_SUBSTRATE))

    # Lens caps: uniform in disk of radius a (area-uniform via sqrt)
    for i in range(N):
        yc = (i - (N - 1) / 2.0) * pitch
        n_lens = _count(math.pi * a * a, density)
        r = a * np.sqrt(rng.uniform(0.0, 1.0, n_lens))
        th = rng.uniform(0.0, 2 * math.pi, n_lens)
        x_l = r * np.cos(th)
        y_l = yc + r * np.sin(th)
        z_l = zc + np.sqrt(R * R - r * r)
        n_vec = np.column_stack([x_l, y_l - yc, z_l - zc]) / R
        pts.append(_displace(np.column_stack([x_l, y_l, z_l]), n_vec, rng, sigma))
        nrm.append(n_vec)
        lab.append(np.full(n_lens, LABEL_MLA_LENS))

    # Substrate bottom at z = -plate height (plate thickness along z, as in the DHM model)
    plateH = p.value("mla", "plate_height_um")
    n_mb = _count(2 * half_x * 2 * half_y, density)
    x_mb, y_mb = _sample_rect(rng, n_mb, (-half_x, half_x), (-half_y, half_y))
    z_mb = np.full(n_mb, -plateH) + rng.normal(0.0, sigma_sub, n_mb)
    pts.append(np.column_stack([x_mb, y_mb, z_mb]))
    nrm.append(np.tile([0.0, 0.0, -1.0], (n_mb, 1)))
    lab.append(np.full(n_mb, LABEL_MLA_BOTTOM))

    # Bulk: few points in the clean substrate volume
    n_mk = max(1, int(round(_bulk_fraction(p) * sum(len(q) for q in pts))))
    x_mk, y_mk = _sample_rect(rng, n_mk, (-half_x, half_x), (-half_y, half_y))
    z_mk = rng.uniform(-plateH, 0.0, n_mk)
    pts.append(np.column_stack([x_mk, y_mk, z_mk]))
    nrm.append(np.tile([0.0, 0.0, 1.0], (n_mk, 1)))
    lab.append(np.full(n_mk, LABEL_MLA_BULK))

    return _stack(pts, nrm, lab)


def _stack(pts, nrm, lab):
    return (
        np.vstack(pts),
        np.vstack(nrm),
        np.concatenate(lab),
    )
