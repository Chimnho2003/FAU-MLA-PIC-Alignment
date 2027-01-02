"""Find the PIC waveguides, or the FAU fibre cores, in 3D from a simulated DHM image and compare them with where
they really are.

Two separate parts:
  camera_field()  builds what the camera records: a step-by-step wave calculation through the SQUARE core of each
                  waveguide (ROUND core for a fibre), the lens (or the free path to the sensor), and noise.
  find()          gives that image, and nothing about the waveguide positions, to waveguide_fit.reconstruct.
The true positions are used only afterwards, for the error table.

Model frame: x along the light (PIC is x < 0, FAU is x > its end face), y along the row, z up (the camera looks down).
"""
import numpy as np

from . import axes, dhm, geometry, waveguide_fit

FOCUS_UM = 30.0       # with a lens the camera focuses this far above the nominal core centre (our choice)
Z_HALF_UM = 150.0     # the finder searches the focus this far above and below that
SENSOR_PX_UM = 5.0    # without a lens: a SWIR sensor pixel, as in the 1310 nm simulation report
BLOCK_UM = 64.0       # one 3D point per waveguide for each 64 um of its length
MAX_TILT_DEG = 2.0    # the method was tested for tilts below this
# How much of the recorded signal the fitted cores must explain (1 = all) to be reported. Measured in this simulation:
# 0.4 or more with cores in view (also at 0.2 rad phase noise), below 0.2 on noise alone.
MIN_EXPLAINED = 0.4

SOURCES = [
    ("Complex image (amplitude and phase)", "DHM team thesis (S. Valderrama Quintero), sections 3.4 and 4.3; paper 72"),
    ("Divide by the bare chip (background)", "thesis 4.3.2; paper 45"),
    ("Straighten, then combine rows along the waveguide", "paper 45; the median and the tilt estimate are our choice"),
    ("Focus: where the summed amplitude is largest", "paper 6 (Dubois et al. 2006)"),
    ("Positions: phase peaks in the focused line", "our own choice, no paper"),
    ("Fit all waveguides together: sideways, height, phase, radius",
     "paper 56 (fit a model to the hologram); round core: papers 48, 71, 73"),
    ("One fit for each 64 um of length gives the 3D points", "round core and uniform index: papers 48, 73"),
]


def _describe(p, part):
    """What the search needs to know about the part's cores."""
    zc = -p.value("pic", "core_height_um")
    if part == "fau":
        d, face = p.value("fau", "core_diameter_um"), geometry.fau_face_x(p)
        return dict(count=p.value("fau", "fiber_count"), pitch=p.value("fau", "pitch_um"), w=d, h=d, round=True,
                    n0=p.value("materials", "fau_glue_n_1310"), n_core=p.value("materials", "fiber_core_n_1310"),
                    n_clad=p.value("materials", "smf28_clad_n_1310"), d_clad=p.value("fau", "cladding_diameter_um"),
                    face=face, side=1, length=p.value("fau", "block_length_um"))
    return dict(count=p.value("pic", "waveguide_count"), pitch=p.value("pic", "channel_pitch_um"),
                w=p.value("pic", "waveguide_width_um"), h=p.value("pic", "waveguide_height_um"), round=False,
                n0=p.value("materials", "sio2_n_1310"), n_core=p.value("materials", "pic_core_n_1310"),
                face=0.0, side=-1, length=p.value("pic", "chip_length_um"))


def _optics(p, part="pic"):
    """(pixel on the part, NA, distance core to recorded plane, field along, field across) in um."""
    lens = dhm.lens_setup(p)
    c = _describe(p, part)
    # rows along the light: from 5 um inside the part's end, away from the gap
    span = lambda length: (-5.0 - length, -5.0) if c["side"] < 0 else (c["face"] + 5.0, c["face"] + 5.0 + length)
    if lens:
        # the camera is aimed at the end of the part for this search, so the gap does not matter
        return lens["dx_um"], lens["NA"], FOCUS_UM, span(lens["fov_z_um"]), (-lens["fov_y_um"] / 2, lens["fov_y_um"] / 2)
    lam = p.value("wavelength_nm") / 1000.0
    half = (c["count"] + 3) * c["pitch"] / 2
    far = p.value("dhm", "fov_x_um")
    return (SENSOR_PX_UM, lam / (2 * SENSOR_PX_UM), p.value("dhm", "sensor_distance_um"),
            (-far, 0.0) if c["side"] < 0 else (c["face"], c["face"] + far), (-half, half))


def true_lines(p, pose, along, part="pic"):
    """Where each core really is, seen from above at the camera rows `along` (model x, um):
    (y, z, inside), each of shape (cores, rows). pose is that part's pose in the model frame."""
    c = _describe(p, part)
    ys, up = geometry.core_yz(p, part)
    zc = -p.value("pic", "core_height_um")
    R = dhm.rot_matrix(pose)
    piv = np.array([c["face"], dhm.first_core_y(p, part), zc])
    first = 0 if piv[1] == ys[0] else len(ys) - 1
    piv[2] += up[first]                                    # same turning centre as the 3D view
    t = np.array([pose["x"], pose["y"], pose["z"]])
    Y, Z, inside = [], [], []
    for yk, uk in zip(ys, up):
        dy, dz = yk - piv[1], zc + uk - piv[2]
        du = (along - piv[0] - t[0] - R[0, 1] * dy - R[0, 2] * dz) / R[0, 0]     # point of the core seen at x
        Y.append(piv[1] + t[1] + R[1, 0] * du + R[1, 1] * dy + R[1, 2] * dz)
        Z.append(piv[2] + t[2] + R[2, 0] * du + R[2, 1] * dy + R[2, 2] * dz)
        depth = c["side"] * (piv[0] + du - c["face"])      # distance from the end face into the part
        inside.append((depth >= 0) & (depth <= c["length"]))
    return np.array(Y), np.array(Z), np.array(inside)


def _fibre_light(c, x, dx, lam, kgl, step):
    """Light leaving one fibre (cladding and core, in glue), seen from above, after split steps through the fibre."""
    R, a = c["d_clad"] / 2, c["w"] / 2
    steps = int(np.ceil(c["d_clad"] / step))
    dz = c["d_clad"] / steps
    u = np.ones(x.size, complex)
    disc = lambda r, h: np.clip((np.sqrt(max(0.0, r * r - h * h)) - np.abs(x)) / dx + 0.5, 0, 1) if abs(h) < r else 0.0
    for k in range(steps):
        h = (k + 0.5) * dz - R
        dn = (c["n_clad"] - c["n0"]) * disc(R, h) + (c["n_core"] - c["n_clad"]) * disc(a, h)
        u = np.fft.ifft(np.fft.fft(u) * np.exp(1j * kgl * dz)) * np.exp(1j * 2 * np.pi / lam * dn * dz)
    return u


def camera_field(p, pose, seed=None, part="pic", view=None):
    """The simulated image: complex field divided by the bare chip or block, [rows along the core, pixels across].

    view: (pixel, NA, recorded plane above the nominal core, (along0, along1), (across0, across1)) in um, for a camera
    other than the one of "Find cores". No noise is added for it: the caller adds its own."""
    c = _describe(p, part)
    px, na, D0, (a0, a1), (b0, b1) = view or _optics(p, part)
    lam = p.value("wavelength_nm") / 1000.0
    n0 = c["n0"]
    w, h = c["w"], c["h"]
    if c["side"] < 0:
        a1 = min(a1, c["face"] - 5.0)                                             # 5 um off the edge
    else:
        a0 = max(a0, c["face"] + 5.0)
    along = a0 + px * (np.arange(max(0, int((a1 - a0) / px))) + 0.5)
    if along.size < 16:
        raise ValueError(f"The camera does not see enough of the {part.upper()} to look for cores.")
    ncam = int(round((b1 - b0) / px))
    os_ = max(1, int(np.ceil(px / (0.2 if view or dhm.lens_setup(p) else 0.5))))
    dx, pad = px / os_, 1024.0
    M = int(2 ** np.ceil(np.log2((ncam * px + 2 * pad) / dx)))
    P = (M - ncam * os_) // 2
    x = b0 + (np.arange(M) - P + 0.5) * dx
    f = np.fft.fftfreq(M, dx)
    kair = 2 * np.pi * np.sqrt(np.maximum(0, 1 / lam ** 2 - f ** 2)) - 2 * np.pi / lam
    kgl = 2 * np.pi * np.sqrt(np.maximum(0, (n0 / lam) ** 2 - f ** 2)) - 2 * np.pi * n0 / lam
    if part == "fau":
        u, h = _fibre_light(c, x - x[M // 2], dx, lam, kgl, 0.5), c["d_clad"]
    else:
        # light leaving one square core (split steps through its height), referred back to the core centre
        steps = max(1, int(np.ceil(h / 0.5)))
        inside = np.clip((w / 2 - np.abs(x - x[M // 2])) / dx + 0.5, 0, 1)
        u = np.ones(M, complex)
        for k in range(steps):
            u = np.fft.ifft(np.fft.fft(u) * np.exp(1j * kgl * h / steps)) * np.exp(
                1j * 2 * np.pi / lam * (c["n_core"] - n0) * inside * h / steps)
    core = np.fft.fft(u - 1) * np.exp(-1j * kgl * h / 2)
    Y, Z, on = true_lines(p, pose, along, part)
    near = [k for k in range(len(Y)) if np.any(on[k] & (Y[k] > b0 - 100) & (Y[k] < b1 + 100))]
    D = D0 - (Z + p.value("pic", "core_height_um"))         # distance from each core to the recorded plane
    pas = np.abs(f) < na / lam
    field = np.empty((along.size, ncam), np.complex64)
    for row in range(along.size):
        V = np.zeros(M, complex)
        for k in near:
            if on[k, row]:
                V += core * np.exp(-2j * np.pi * f * (Y[k, row] - x[M // 2]) + 1j * kair * D[k, row])
        out = 1 + np.fft.ifft(V * pas)
        field[row] = out[P:P + ncam * os_].reshape(ncam, os_).mean(1)
    if view:
        return field, dict(px_um=px, lam_um=lam, na=na, D0_um=D0, along0_um=a0, across0_um=b0, along=along, near=near)
    rng = np.random.default_rng(p.value("sampling", "seed") if seed is None else seed)
    amp = 1 + p.value("dhm", "amp_noise_frac") * rng.standard_normal(field.shape, dtype=np.float32)
    ph = p.value("dhm", "phase_noise_rad") * rng.standard_normal(field.shape, dtype=np.float32)
    field *= amp * np.exp(1j * ph)
    return field, dict(px_um=px, lam_um=lam, na=na, D0_um=D0, along0_um=a0, across0_um=b0, along=along, near=near)


def find(p, pose=None, seed=None, part="pic"):
    """Run the finder on a simulated image and compare. pose: {part: {x, y, z, p, r, yw}} in the model frame."""
    if part not in ("pic", "fau"):
        raise ValueError("part must be pic or fau")
    q = (pose or {}).get(part) or dict.fromkeys(("x", "y", "z", "p", "r", "yw"), 0.0)
    field, m = camera_field(p, q, seed, part)
    px, D0, core_h = m["px_um"], m["D0_um"], p.value("pic", "core_height_um")
    pitch = _describe(p, part)["pitch"]
    L = field.shape[0] * px
    blocks = max(1, int(round(L / BLOCK_UM)))
    z_range, rows = (D0 - Z_HALF_UM, D0 + Z_HALF_UM), field.shape[0] // blocks
    max_dx = 0.25 if dhm.lens_setup(p) else 0.5
    if part == "fau":
        # the finder makes its own fibre picture from the data sheet values, with coarser steps than the camera model
        c = _describe(p, part)

        def light(x, dx, kz_medium):
            return _fibre_light(c, x, dx, m["lam_um"], kz_medium, 1.0)

        pts = waveguide_fit.reconstruct_fibres(field, px, m["lam_um"], m["na"], z_range, rows, 0.75 * pitch, light,
                                               c["n0"], c["d_clad"], max_dx=max_dx)
    else:
        pts, info = waveguide_fit.reconstruct(field, px, m["lam_um"], m["na"], z_range, rows, pitch / 2,
                                              max_dx=max_dx)
    quality = (np.median([r["explained"] for r in pts]) if part == "fau" else info["explained"]) if pts else 0.0
    empty = not quality >= MIN_EXPLAINED                    # only noise was fitted
    if empty:
        pts = []
    for r in pts:                                           # image coordinates -> model frame
        r["x"] = m["along0_um"] + r["along_um"]
        r["y"] = m["across0_um"] + r["across_um"]
        r["z"] = -core_h + D0 - r["z_air_um"]
    xs = np.array(sorted({r["x"] for r in pts}))
    Y, Z, on = true_lines(p, q, m["along"], part)
    mid = m["along"].size // 2
    lo, hi = m["across0_um"] + 10.0, m["across0_um"] + field.shape[1] * px - 10.0
    gy, gz = axes.basis("global")[1, 1], axes.basis("global")[0, 2]     # global Y and X (up) from model y and z
    n = len(Y)
    order = sorted(range(n), key=lambda k: gy * Y[k, mid])              # number 1 = lowest global Y
    found = {w: float(np.mean([r["y"] for r in pts if r["wg"] == w])) for w in sorted({r["wg"] for r in pts})}
    free = dict(found)
    table, points, truth = [], [], []
    for number, k in enumerate(order, 1):
        in_view = bool(on[k, mid] and lo <= Y[k, mid] <= hi)
        row = dict(number=number, status="out of view", sideways_um=None, height_um=None, points=0)
        best = min(free, key=lambda w: abs(free[w] - Y[k, mid]), default=None)
        if in_view:
            row["status"] = "not found"
        seen = bool(on[k].any() and lo - 10.0 <= Y[k, mid] <= hi + 10.0)     # a core outside the picture cannot be found
        if seen and best is not None and abs(free[best] - Y[k, mid]) < pitch / 4:
            free.pop(best)
            mine = [r for r in pts if r["wg"] == best]
            ey = [gy * (r["y"] - np.interp(r["x"], m["along"], Y[k])) for r in mine]
            ez = [gz * (r["z"] - np.interp(r["x"], m["along"], Z[k])) for r in mine]
            row.update(status="found", sideways_um=float(np.mean(ey)), height_um=float(np.mean(ez)), points=len(mine),
                       sideways_spread_um=float(np.std(ey)), height_spread_um=float(np.std(ez)))
            if "radius_um" in mine[0]:
                row["radius_um"] = float(np.mean([r["radius_um"] for r in mine]))
            points += [[r["x"], r["y"], r["z"], number] for r in mine]
        table.append(row)
        for x in xs:                                         # true points at the same places along the chip
            y, z = float(np.interp(x, m["along"], Y[k])), float(np.interp(x, m["along"], Z[k]))
            truth.append([float(x), y, z, number])
    lens = dhm.lens_setup(p)
    good = [r for r in table if r["status"] == "found"]
    rms = lambda key: float(np.sqrt(np.mean([r[key] ** 2 for r in good]))) if good else None
    notes = ["Simulation only. On real images of a glass sample the scatter was about 12 times larger than a "
             "simulation like this predicts.",
             "Height is measured from the camera focus plane, so that plane must be known on a real machine.",
             "The finder gets only the image and the pixel size, wavelength, NA and core pitch.",
             f"For this search the camera looks at the {part.upper()} end only, so the view differs from the one in "
             "DHM images."]
    if part == "fau":
        notes.append("Each fibre is found as a whole (cladding and core): the core is taken to be at the fibre "
                     "centre. The glue changes the picture strongly and its index is not confirmed. The V-grooves "
                     "and the light's path through the thick block are not modelled.")
    if not lens:
        notes.append(f"Without a lens this uses a {SENSOR_PX_UM:g} um sensor pixel, not the pixel of the DHM images. "
                     "The height is then not usable on real data (about 50 um expected). Choose a lens.")
    if max(abs(q["p"]), abs(q["r"]), abs(q["yw"])) > MAX_TILT_DEG:
        notes.append(f"Turned by more than {MAX_TILT_DEG:g} deg: the method is not tested there, do not trust it.")
    if abs(q["z"]) > Z_HALF_UM - 20:
        notes.append("Moved too far up or down: outside the height the finder searches.")
    message = (f"No clear {'fibre core' if part == 'fau' else 'waveguide'} in the camera image, so nothing is "
               f"reported. Move the {part.upper()} back into view.") if empty else ""
    how = f"lens {lens['M']:g}x NA {lens['NA']:g}" if lens else "no lens"
    return {"table": table, "message": message, "points": points, "truth": truth, "sources": SOURCES, "notes": notes,
            "found": len(good), "in_view": sum(r["status"] != "out of view" for r in table), "count": n,
            "false": len(free), "rms_sideways_um": rms("sideways_um"), "rms_height_um": rms("height_um"),
            "setup": f"{how}, pixel {px:.2f} um, phase noise {p.value('dhm', 'phase_noise_rad'):g} rad"}
