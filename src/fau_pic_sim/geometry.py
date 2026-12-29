"""Synthetic surfaces for PIC and FAU, sampled to point clouds (units: um).

Build coordinates (model frame, not the axes shown in the app, see axes.py):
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
# simulated detection cloud only (pic_view_cloud, mla_view_cloud)
LABEL_PIC_BOTTOM = 8
LABEL_PIC_MIDDLE = 9
LABEL_MLA_TOP = 10
LABEL_MLA_BOTTOM = 11
LABEL_MLA_MIDDLE = 12
LABEL_PIC_SIDE = 13
LABEL_MLA_SIDE = 14
LABEL_FAU_BOTTOM = 15
LABEL_FAU_SIDE = 16
LABEL_FAU_MIDDLE = 17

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
    LABEL_PIC_MIDDLE: "pic_middle",
    LABEL_MLA_TOP: "mla_top",
    LABEL_MLA_BOTTOM: "mla_bottom",
    LABEL_MLA_MIDDLE: "mla_middle",
    LABEL_PIC_SIDE: "pic_side",
    LABEL_MLA_SIDE: "mla_side",
    LABEL_FAU_BOTTOM: "fau_bottom",
    LABEL_FAU_SIDE: "fau_side",
    LABEL_FAU_MIDDLE: "fau_middle",
}


def mla_on(p):
    """True: MLA on the PIC side and a second MLA on the FAU side. False: the FAU faces the PIC directly."""
    return bool(p.value("mla", "enabled"))


def fau_face_x(p):
    """Model x of the FAU end face (the PIC facet is at 0)."""
    if mla_on(p):
        return (p.value("mla", "gap_to_pic_um") + 2 * p.value("mla", "substrate_thickness_um") + p.value("mla", "pair_gap_um")
                + p.value("fau", "gap_to_mla_um"))
    return p.value("fau", "gap_to_pic_um")


def fau_axis_z(p):
    """Model z of the fibre row: level with the waveguides."""
    return -p.value("pic", "core_height_um")


def second_mla_base(p):
    """(x, d): model x of the face that carries the second MLA's lenses, and the way they point (+1 to the fibres)."""
    near = p.value("mla", "gap_to_pic_um") + p.value("mla", "substrate_thickness_um") + p.value("mla", "pair_gap_um")
    if p.value("mla", "second_curved_to_fibres"):
        return near + p.value("mla", "substrate_thickness_um"), 1.0
    return near, -1.0


def fau_half_y(p):
    return (p.value("fau", "fiber_count") - 1) * p.value("fau", "pitch_um") / 2.0 + p.value("fau", "block_margin_um")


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


CORES = {"pic": ("waveguide_count", "channel_pitch_um", 1), "mla": ("lens_count", "lens_pitch_um", 2),
         "fau": ("fiber_count", "pitch_um", 3)}


def core_offsets(p, part):
    """Position error of every core of a part, (N, 2) in um: [along the row (model y), up (model z)].

    Each core (waveguide, lens, fibre) sits a little off its nominal place; all point the same way (+Z of the
    part), only the origins differ. Normal distribution with sd core_error_um, the same for the same seed.
    Index 0 is the core at the most negative model y."""
    count, _pitch, k = CORES[part]
    e = p.value(part, "core_error_um") or 0.0
    rng = np.random.default_rng([int(p.value("sampling", "seed")), k])
    return rng.standard_normal((p.value(part, count), 2)) * float(e) + 0.0


def core_yz(p, part):
    """(y, up) of every core in the model frame relative to the row centre and core height, errors included."""
    count, pitch, _ = CORES[part]
    n = p.value(part, count)
    off = core_offsets(p, part)
    return (np.arange(n) - (n - 1) / 2.0) * p.value(part, pitch) + off[:, 0], off[:, 1]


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
    half_y = p.value("pic", "chip_width_um") / 2.0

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
    ys, up = core_yz(p, "pic")
    zc = -core_h + up
    pts.append(np.column_stack([zc * math.tan(a), ys, zc]))
    nrm.append(np.tile(ideal, (N, 1)))
    lab.append(np.full(N, LABEL_PIC_CHANNEL))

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
    ys, up = core_yz(p, "fau")
    for i in range(N):
        yc = ys[i]
        n_fib = _count(math.pi * rad * rad, density)
        r = rad * np.sqrt(rng.uniform(0.0, 1.0, n_fib))
        th = rng.uniform(0.0, 2 * math.pi, n_fib)
        yd = yc + r * np.sin(th)
        zd = up[i] + r * np.cos(th)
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
    yc_all, up = core_yz(p, "mla")
    inside = np.zeros(n_sub, dtype=bool)
    for yc, dz in zip(yc_all, up):
        inside |= (x_s - dz) ** 2 + (y_s - yc) ** 2 < a * a
    x_s, y_s = x_s[~inside], y_s[~inside]
    n_sub = len(x_s)
    z_s = rng.normal(0.0, sigma_sub, n_sub)
    pts.append(np.column_stack([x_s, y_s, z_s]))
    nrm.append(np.tile([0.0, 0.0, 1.0], (n_sub, 1)))
    lab.append(np.full(n_sub, LABEL_MLA_SUBSTRATE))

    # Lens caps: uniform in disk of radius a (area-uniform via sqrt)
    for i in range(N):
        yc, dz = yc_all[i], up[i]
        n_lens = _count(math.pi * a * a, density)
        r = a * np.sqrt(rng.uniform(0.0, 1.0, n_lens))
        th = rng.uniform(0.0, 2 * math.pi, n_lens)
        x_l = r * np.cos(th)
        y_l = yc + r * np.sin(th)
        z_l = zc + np.sqrt(R * R - r * r)
        n_vec = np.column_stack([x_l, y_l - yc, z_l - zc]) / R
        pts.append(_displace(np.column_stack([x_l + dz, y_l, z_l]), n_vec, rng, sigma))
        nrm.append(n_vec)
        lab.append(np.full(n_lens, LABEL_MLA_LENS))

    return _stack(pts, nrm, lab)


def _share_counts(p, feature_key):
    """Points per group for the simulated detection cloud: (each of top and bottom, feature, side, middle)."""
    total = int(p.value("sampling", "view_points_per_part"))
    f, sd, m = (float(p.value("sampling", k)) for k in (feature_key, "side_share", "middle_share"))
    if total < 1 or min(f, sd, m) < 0 or f + sd + m > 1:
        raise ValueError("point shares must be 0 or more and add up to 1 or less")
    n = [int(round(total * v)) for v in (f, sd, m)]
    return max(0, (total - sum(n)) // 2), n[0], n[1], n[2]


def _box_side_points(rng, n, x0, x1, y0, y1, z0, z1):
    """n points spread evenly by area over the four upright faces of a box (z is up)."""
    ax, ay = (y1 - y0), (x1 - x0)
    face = rng.choice(4, n, p=np.array([ax, ax, ay, ay]) / (2.0 * (ax + ay)))
    x, y = _sample_rect(rng, n, (x0, x1), (y0, y1))
    x = np.where(face == 0, x0, np.where(face == 1, x1, x))
    y = np.where(face == 2, y0, np.where(face == 3, y1, y))
    nv = np.array([[-1.0, 0, 0], [1.0, 0, 0], [0, -1.0, 0], [0, 1.0, 0]])[face]
    return np.column_stack([x, y, rng.uniform(z0, z1, n)]), nv


def _box_layers(rng, box, n_face, n_side, n_mid, sigma):
    """Top, bottom, side and middle points of a box, as [(points, normals), ...]."""
    x0, x1, y0, y1, z0, z1 = box
    out = []
    for z, nz in ((z1, 1.0), (z0, -1.0)):
        x, y = _sample_rect(rng, n_face, (x0, x1), (y0, y1))
        out.append((np.column_stack([x, y, z + rng.normal(0.0, sigma, n_face)]), np.tile([0.0, 0.0, nz], (n_face, 1))))
    out.append(_box_side_points(rng, n_side, *box))
    x, y = _sample_rect(rng, n_mid, (x0, x1), (y0, y1))
    out.append((np.column_stack([x, y, rng.uniform(z0, z1, n_mid)]), np.tile([0.0, 0.0, 1.0], (n_mid, 1))))
    return out


def pic_view_cloud(p, rng, noise=True):
    """Simulated detection cloud of the whole PIC (same frame as pic_cloud).

    Dense: top layer, bottom layer and waveguide cores (index step to the cladding). Sparse: the side
    faces and the clean bulk, which the system does not focus on (CD, 2026-12-23)."""
    N, pitch = p.value("pic", "waveguide_count"), p.value("pic", "channel_pitch_um")
    L, hy = p.value("pic", "chip_length_um"), p.value("pic", "chip_width_um") / 2.0
    wgH, wgW = p.value("pic", "waveguide_height_um"), p.value("pic", "waveguide_width_um")
    wgF, taper = p.value("pic", "waveguide_facet_width_um"), p.value("pic", "waveguide_taper_length_um")
    core = p.value("pic", "core_height_um")
    uc = max(0.05, core - wgH / 2.0)
    depth = uc + wgH + p.value("pic", "lower_cladding_um") + p.value("pic", "chip_thickness_um")
    sigma = sigma_from_sq(p.value("pic", "roughness_Sq_nm")) if noise else 0.0
    n_face, n_wg, n_side, n_mid = _share_counts(p, "waveguide_share")
    groups = _box_layers(rng, (-L, 0.0, -hy, hy, -depth, 0.0), n_face, n_side, n_mid, sigma)
    labels = [LABEL_PIC_TOP, LABEL_PIC_BOTTOM, LABEL_PIC_SIDE, LABEL_PIC_MIDDLE]

    # points on the four long faces of every core, spread by face width
    x = rng.uniform(-L, 0.0, n_wg)
    ys, up = core_yz(p, "pic")
    k = rng.integers(0, N, n_wg)
    yc = ys[k]
    w = np.full(n_wg, float(wgW))
    if taper > 0:
        w = wgF + (wgW - wgF) * np.clip(-x / taper, 0.0, 1.0)
    face = rng.choice(4, n_wg, p=np.array([wgW, wgW, wgH, wgH]) / (2.0 * (wgW + wgH)))
    u, v = rng.uniform(-0.5, 0.5, n_wg), rng.uniform(-0.5, 0.5, n_wg)
    v = np.where(face == 0, 0.5, np.where(face == 1, -0.5, v))
    u = np.where(face == 2, -0.5, np.where(face == 3, 0.5, u))
    nv = np.array([[0, 0, 1.0], [0, 0, -1.0], [0, -1.0, 0], [0, 1.0, 0]])[face]
    groups.append((np.column_stack([x, yc + u * w, -(uc + wgH / 2.0) + up[k] + v * wgH]), nv))
    labels.append(LABEL_PIC_CHANNEL)
    return _stack([g[0] for g in groups], [g[1] for g in groups],
                  [np.full(len(g[0]), k) for g, k in zip(groups, labels)])


def fau_view_cloud(p, rng, noise=True):
    """Simulated detection cloud of the FAU, made the same way as the PIC one (CD, 2026-12-27).
    Frame of fau_cloud: end face at x = 0, block toward -x (so +x points to the PIC), y = row, z = up from the fibre row.

    Dense: top layer, bottom layer and fibre cores. Sparse: the side faces and the clean glass."""
    N = p.value("fau", "fiber_count")
    L, hy = p.value("fau", "block_length_um"), fau_half_y(p)
    top = p.value("fau", "axis_below_top_um")           # lid side above the fibres, V-groove base below
    bottom = top - p.value("fau", "block_height_um")
    a = p.value("fau", "core_diameter_um") / 2.0
    sigma = sigma_from_ra(p.value("fau", "roughness_Ra_nm")) if noise else 0.0
    n_face, n_core, n_side, n_mid = _share_counts(p, "waveguide_share")
    groups = _box_layers(rng, (-L, 0.0, -hy, hy, bottom, top), n_face, n_side, n_mid, sigma)
    labels = [LABEL_FAU_LID, LABEL_FAU_BOTTOM, LABEL_FAU_SIDE, LABEL_FAU_MIDDLE]

    ys, up = core_yz(p, "fau")
    k = rng.integers(0, N, n_core)
    x, th = rng.uniform(-L, 0.0, n_core), rng.uniform(0.0, 2 * math.pi, n_core)
    nv = np.column_stack([np.zeros(n_core), np.sin(th), np.cos(th)])
    groups.append((np.column_stack([x, ys[k], up[k]]) + a * nv, nv))
    labels.append(LABEL_FAU_FIBER)
    return _stack([g[0] for g in groups], [g[1] for g in groups],
                  [np.full(len(g[0]), k) for g, k in zip(groups, labels)])


def mla_view_cloud(p, rng, noise=True):
    """Simulated detection cloud of the MLA, in the frame of mla_cloud: local x = up (Z in the scene),
    y = lens row, local z = optical axis toward the PIC (front face at 0, back face at -substrate thickness).

    Dense: top and bottom layers and the lenses. Sparse: the other faces and the clean bulk."""
    N, pitch = p.value("mla", "lens_count"), p.value("mla", "lens_pitch_um")
    R, a = p.value("mla", "lens_radius_um"), p.value("mla", "lens_base_diameter_um") / 2.0
    H, thk = p.value("mla", "plate_height_um"), p.value("mla", "substrate_thickness_um")
    if R <= a:
        raise ValueError("lens_radius_um must exceed half the base diameter")
    hy = (N - 1) * pitch / 2.0 + pitch / 2.0
    sigma = sigma_from_ra(p.value("mla", "lens_roughness_Ra_nm")) if noise else 0.0
    sigma_sub = sigma_from_sq(p.value("mla", "substrate_roughness_Sq_nm")) if noise else 0.0
    n_face, n_lens, n_side, n_mid = _share_counts(p, "lens_share")
    # box in (optical axis, row, up), then swapped to the local frame
    box = _box_layers(rng, (-thk, 0.0, -hy, hy, -H / 2.0, H / 2.0), n_face, n_side, n_mid, sigma_sub)
    groups = [(q[:, ::-1], n[:, ::-1]) for q, n in box]
    labels = [LABEL_MLA_TOP, LABEL_MLA_BOTTOM, LABEL_MLA_SIDE, LABEL_MLA_MIDDLE]

    zc = -math.sqrt(R * R - a * a)
    ys, up = core_yz(p, "mla")
    k = rng.integers(0, N, n_lens)
    r, th = a * np.sqrt(rng.uniform(0.0, 1.0, n_lens)), rng.uniform(0.0, 2 * math.pi, n_lens)
    n_vec = np.column_stack([r * np.cos(th), r * np.sin(th), np.sqrt(R * R - r * r)]) / R
    pts = n_vec * R + np.column_stack([up[k], ys[k], np.full(n_lens, zc)])
    groups.append((_displace(pts, n_vec, rng, sigma), n_vec))
    labels.append(LABEL_MLA_LENS)
    return _stack([g[0] for g in groups], [g[1] for g in groups],
                  [np.full(len(g[0]), k) for g, k in zip(groups, labels)])


def _stack(pts, nrm, lab):
    return (
        np.vstack(pts),
        np.vstack(nrm),
        np.concatenate(lab),
    )
