"""Find the first lens array (MLA) in 3D from ONE DHM image that shows the PIC end and the first lenses.

The image is a complex field (amplitude and phase), camera looking along the height axis. Steps:
  1. PIC: facet edge fitted to a wave model of the chip edge; waveguide cores with the project's core finder (focus:
     largest summed amplitude over all cores together, Dubois 2006).
  2. MLA: each lens pitch is fitted to a 3D wave model (mla_wave.py): sideways, along the light, height, pitch angle,
     and the unknown glass phase. Depth comes from this fit, not from a sharpness rule.
  3. The lenses together give yaw (along-light position across the row) and roll (height across the row).
  4. The window starts one pitch before lens 1: an empty pitch there shows that lens numbers are right.

Model frame (as in the rest of the app): x along the light from the PIC, y along the row, z up.
Nothing about the true position enters the fit.
"""
import base64
import io

import numpy as np

from . import alignment, axes, dhm, geometry, mla_wave, waveguide_find, waveguide_fit

PX = 0.5                    # um on the part, per camera pixel of the simulated example (10x lens, 5 um SWIR pixel)
CELLS = (-1, 0, 1, 2, 3)    # lens pitches in the window, counted from lens 1
FACET = -mla_wave.FACET_Z   # wave z + FACET = model x (light)
LENS_WIN = (-75.0, 145.0)   # lens fit window, um from the planned lens apex
IMG_Z = (-320.0, 320.0)     # wave z covered by the image (640 um field)
CORE_ROWS = (-320.0, -200.0)
EDGE_WIN = (-230.0, -120.0)
SEARCH_LIGHT_UM, SEARCH_UP_UM = 50.0, 30.0
MIN_EXPLAINED = 0.5
PIC_FLOOR_LIGHT_UM, PIC_FLOOR_SIDE_UM, PIC_FLOOR_UP_UM = 0.1, 0.1, 0.3
ZERO = dict.fromkeys(("x", "y", "z", "p", "yw", "r"), 0.0)


def z_grid():
    z = np.arange(mla_wave.NZ) * mla_wave.DZ - mla_wave.NZ / 2 * mla_wave.DZ
    zc = (z[0::2] + z[1::2]) / 2
    return zc[(zc > IMG_Z[0]) & (zc < IMG_Z[1])]


def layout(p):
    """Where the lenses sit in the model frame: lens 1 y, step to the next lens, y of every cell centre."""
    y1 = axes.first_y(p.value("mla", "lens_count"), p.value("mla", "lens_pitch_um"))
    step = -np.sign(axes.first_y(2, 1.0)) * p.value("mla", "lens_pitch_um")
    return y1, float(step), {k: y1 + k * step for k in CELLS}


def y_grid(p):
    _, step, cen = layout(p)
    lo, hi = min(cen.values()) - abs(step) / 2, max(cen.values()) + abs(step) / 2
    return np.arange(lo + PX / 2, hi, PX)


class Model:
    """The stored wave model, ready to evaluate at any place."""

    def __init__(self, stored, s):
        self.s = s
        k = 2 * np.pi / s["lam"]
        fy = np.fft.fftfreq(mla_wave.NY, s["pitch"] / mla_wave.NY)[stored["rows"]]
        fz = np.fft.fftfreq(mla_wave.NZ, mla_wave.DZ)[stored["cols"]]
        self.ky, self.kz = 2 * np.pi * fy, 2 * np.pi * fz
        self.ka = np.sqrt(np.maximum(k * k - self.ky[:, None] ** 2 - self.kz[None, :] ** 2, 0)) - k
        self.ka0 = np.sqrt(np.maximum(k * k - self.kz ** 2, 0)) - k
        G = stored["G"].astype(complex)
        self.C = np.fft.fft(G, axis=0) / len(G)
        self.m = np.fft.fftfreq(len(G), 1 / len(G))
        self.dT = stored["dT"].astype(complex)
        B = stored["blank"].astype(complex)
        self.CB = np.fft.fft(B, axis=0) / len(B)
        self.y0 = -s["pitch"] / 2                                 # wave y of array sample 0
        self.z0 = -mla_wave.NZ / 2 * mla_wave.DZ

    def _mix(self, C, phi):
        half = len(self.m) / 2
        w = np.where(np.abs(self.m) == half, np.cos(half * phi), np.exp(1j * self.m * phi))
        return np.tensordot(w, C, 1)

    def _ez(self, zc, dz):
        q = mla_wave.DZ / 2
        a = self.kz[:, None] * (zc[None, :] - self.z0 - dz)
        return np.exp(1j * a) * np.cos(self.kz * q / 2)[:, None]

    def lens(self, yw, zc, dy, dz, h, phi, pitch):
        """Field at wave y yw and z zc for a lens cell moved by dy, dz, height h, turned by pitch (deg)."""
        F = self._mix(self.C, phi) + pitch * self.dT
        F = F * np.exp(-1j * self.ka * h)                         # the part is h higher: the camera plane is h lower in it
        Ey = np.exp(1j * np.outer(yw - self.y0 - dy, self.ky))
        return Ey @ (F @ self._ez(zc, dz)) / (mla_wave.NY * mla_wave.NZ)

    def blank(self, zc, dz, h, phi):
        """The plate where there is no lens: one line along z."""
        F = self._mix(self.CB, phi) * np.exp(-1j * self.ka0 * h)
        return (F @ self._ez(zc, dz)) / mla_wave.NZ


def _fit(model_fn, data, q0, step, free, iters=30):
    """Damped Gauss-Newton; the complex gain of the reference is solved at every try. Returns (q, cost, cov)."""
    def resid(q):
        m = model_fn(q).ravel()
        g = np.vdot(m, data) / np.vdot(m, m).real
        r = data - g * m
        return r, float(np.vdot(r, r).real), m, g

    q = np.array(q0, float)
    r, cost, m, g = resid(q)
    lm = 1e-3
    J = None
    for _ in range(iters):
        D = []
        for i in free:
            a, b = q.copy(), q.copy()
            a[i] += step[i]
            b[i] -= step[i]
            D.append(g * (model_fn(a) - model_fn(b)).ravel() / (2 * step[i]))
        D += [m, 1j * m]
        J = np.array(D).T
        A = (J.conj().T @ J).real
        v = (J.conj().T @ r).real
        better = False
        while lm < 1e8:
            st = np.linalg.solve(A + lm * np.diag(np.diag(A) + 1e-12), v)
            q2 = q.copy()
            q2[free] += st[:len(free)]
            r2, c2, m2, g2 = resid(q2)
            if c2 < cost:
                better = True
                break
            lm *= 10
        if not better:
            break
        done = cost - c2 < 1e-6 * cost
        q, r, cost, m, g, lm = q2, r2, c2, m2, g2, max(lm / 10, 1e-6)
        if done:
            break
    A = (J.conj().T @ J).real
    cov = np.linalg.pinv(A) * cost / (2 * data.size)       # noise split over the real and imaginary parts
    return q, cost, cov[:len(free), :len(free)]


STEP = np.array([0.1, 0.1, 0.5, 0.05, 0.03])               # dy, dz, h, phi, pitch


def _start(mod, data, yw, zc):
    """Coarse search for one cell: along the light and height from the row average, sideways by correlation."""
    line = data.mean(0)
    best = None
    for h in np.arange(-SEARCH_UP_UM, SEARCH_UP_UM + 1, 10.0):
        for phi in np.arange(8) * np.pi / 4:
            F = mod._mix(mod.C, phi)[np.argmin(np.abs(mod.ky))] * np.exp(-1j * mod.ka[np.argmin(np.abs(mod.ky))] * h)
            dzs = np.arange(-SEARCH_LIGHT_UM, SEARCH_LIGHT_UM + 0.1, 0.5)
            base = F[:, None] * mod._ez(zc, 0.0)
            M = (np.exp(-1j * np.outer(dzs, mod.kz)) @ base) / mla_wave.NZ
            g = (M.conj() @ line) / (np.abs(M) ** 2).sum(1)
            cost = (np.abs(line[None, :] - g[:, None] * M) ** 2).sum(1)
            i = int(cost.argmin())
            if best is None or cost[i] < best[0]:
                best = (cost[i], dzs[i], h, phi)
    _, dz, h, phi = best
    tmpl = mod.lens(yw, zc, 0.0, dz, h, phi, 0.0)
    a = data - data.mean(0)
    b = tmpl - tmpl.mean(0)
    c = np.fft.ifft((np.fft.fft(a, axis=0) * np.conj(np.fft.fft(b, axis=0))).sum(1)).real
    j = int(c.argmax())
    n = len(c)
    dy = (j - n if j > n // 2 else j) * mod.s["pitch"] / n
    return [dy, dz, h, phi, 0.0]


def _interp_rows(field, y, want):
    i = np.clip(np.searchsorted(y, want) - 1, 0, len(y) - 2)
    t = ((want - y[i]) / (y[i + 1] - y[i]))[:, None]
    return field[i] * (1 - t) + field[i + 1] * t


def _interp_cols(field, z, want):
    i = np.clip(np.searchsorted(z, want) - 1, 0, len(z) - 2)
    t = (want - z[i]) / (z[i + 1] - z[i])
    return field[:, i] * (1 - t) + field[:, i + 1] * t


def find_lenses(p, mod, field, y, x, say=lambda *_: None):
    """Fit every cell of the window. field[y, x]: model frame y and x (light)."""
    y1, step, cen = layout(p)
    zc = z_grid()
    apex = mod.s["apex"]
    zc = zc[(zc > apex + LENS_WIN[0]) & (zc < apex + LENS_WIN[1])]
    n = mla_wave.NY
    yw = mod.y0 + np.arange(n) * mod.s["pitch"] / n
    cells = {}
    for k in CELLS:
        say(f"Fitting lens pitch {CELLS.index(k) + 1} of {len(CELLS)}")
        want = cen[k] + yw
        if want.min() < y[0] - 1 or want.max() > y[-1] + 1 or (zc + FACET)[-1] > x[-1] + 1:
            raise ValueError("The image does not cover the window of the first lenses.")
        data = _interp_cols(_interp_rows(field, y, want), x, zc + FACET)
        q0 = _start(mod, data, yw, zc)
        d = data.ravel()
        q, cost, cov = _fit(lambda q: mod.lens(yw, zc, *q), d, q0, STEP, [0, 1, 2, 3, 4])
        bm = lambda b: np.repeat(mod.blank(zc, b[0], b[1], b[2])[None, :], n, 0)
        qb, cost_b, _ = _fit(bm, d, [q[1], q[2], q[3]], STEP[1:4], [0, 1, 2])
        with_lens = mod.lens(yw, zc, *q)
        signal = float((np.abs(with_lens - with_lens.mean(0)) ** 2).sum())
        flat = d - d.mean()
        explained = 1 - cost / float(np.vdot(flat, flat).real)
        lens = cost_b - cost > 0.5 * signal and explained >= MIN_EXPLAINED
        plate = lens or 1 - cost_b / float(np.vdot(flat, flat).real) >= MIN_EXPLAINED
        cells[k] = dict(lens=bool(lens), plate=bool(plate), dy=float(q[0]), dx=float(q[1]), up=float(q[2]),
                        pitch=float(q[4]), sd=np.sqrt(np.maximum(np.diag(cov), 0))[[0, 1, 2, 4]].tolist(),
                        explained=float(explained))
    return cells


def _line(v, d, sd):
    """Weighted straight line d = a + b v. Returns a, b and their standard deviations (scatter included)."""
    v, d, w = np.asarray(v), np.asarray(d), 1 / np.maximum(np.asarray(sd), 1e-3) ** 2
    A = np.column_stack([np.ones_like(v), v])
    cov = np.linalg.inv(A.T @ (w[:, None] * A))
    sol = cov @ (A.T @ (w * d))
    chi = float((w * (d - A @ sol) ** 2).sum() / max(len(v) - 2, 1))
    cov *= max(chi, 1.0)
    return sol[0], sol[1], np.sqrt(cov[0, 0]), np.sqrt(cov[1, 1])


def _mean(d, sd):
    d, w = np.asarray(d), 1 / np.maximum(np.asarray(sd), 1e-3) ** 2
    m = float((w * d).sum() / w.sum())
    chi = float((w * (d - m) ** 2).sum() / max(len(d) - 1, 1))
    return m, float(np.sqrt(max(chi, 1.0) / w.sum()))


def mla_from_cells(p, cells):
    """Pose of the MLA (model frame, change from its original place, counted at lens 1) and its uncertainty."""
    _, step, _ = layout(p)
    have = [k for k in CELLS if cells[k]["lens"]]
    if len(have) < 3:
        return None, None, "Fewer than 3 lenses were recognised. The MLA is outside the search range or not in view."
    lens1 = have[0]
    if lens1 != -1 and cells[lens1 - 1]["plate"] is False:
        return None, None, "The pitch before the first lens shows no clear plate, so lenses cannot be numbered."
    off = lens1                                   # the MLA sits `off` whole pitches away from where it should
    v = [(k - off) * step for k in have]          # distance of each lens from lens 1, model y
    sd = np.array([cells[k]["sd"] for k in have])
    y, sy = _mean([cells[k]["dy"] + off * step for k in have], sd[:, 0])
    x, bx, sx, sbx = _line(v, [cells[k]["dx"] for k in have], sd[:, 1])
    z, bz, sz, sbz = _line(v, [cells[k]["up"] for k in have], sd[:, 2])
    pit, spit = _mean([cells[k]["pitch"] for k in have], sd[:, 3])
    deg = 180 / np.pi
    pose = {"x": float(x), "y": y, "z": float(z), "p": pit, "yw": float(-bx * deg), "r": float(bz * deg)}
    err = {"x": float(sx), "y": sy, "z": float(sz), "p": spit, "yw": float(sbx * deg), "r": float(sbz * deg)}
    return pose, err, ""


# ---- the PIC in the same image ----------------------------------------------------------------------------------

def _apparent(p):
    """How much higher a core appears than it is, seen through the glass above it."""
    return p.value("pic", "core_height_um") * (1 - 1 / p.value("materials", "sio2_n_1310"))


def _edge_model(p):
    """1D wave model of the chip edge (a glass wall): spectra for 8 values of the unknown glass phase."""
    lam = p.value("wavelength_nm") / 1000.0
    n, T = p.value("materials", "sio2_n_1310"), p.value("pic", "chip_thickness_um")
    k = 2 * np.pi / lam
    N, dz = mla_wave.NZ, mla_wave.DZ
    z = np.arange(N) * dz - N / 2 * dz
    q = 2 * np.pi * np.fft.fftfreq(N, dz)
    absz = np.clip((np.abs(z) - 850) / 174, 0, 1)
    ka = np.sqrt((k * k - q * q).astype(complex))
    kg = np.sqrt(((n * k) ** 2 - q * q).astype(complex))
    fr = np.clip((mla_wave.FACET_Z - z) / dz + 0.5, 0, 1) * np.clip((z + 900) / dz, 0, 1)
    turn = lam / (n - 1)
    keep = np.abs(q) <= k * p.value("dhm", "lens_na")
    G = []
    for j in range(8):
        thick = T + j * turn / 8
        steps = int(np.ceil(thick))
        d = thick / steps
        u = np.ones(N, complex)
        fa, fg, damp = np.exp(1j * (ka - k) * d), np.exp(1j * (kg - k) * d), np.exp(-0.05 * absz ** 2 * d)
        for _ in range(steps):
            F = np.fft.fft(u * damp)
            a = np.fft.ifft(F * fa)
            u = a + fr * (np.fft.ifft(F * fg) - a)
        # refocus to the nominal core height (the camera plane)
        back = T - p.value("pic", "core_height_um")
        F = np.fft.fft(u) * np.exp(-1j * (np.real(ka) - k) * (thick - back))
        G.append(F[keep])
    G = np.array(G)
    return dict(q=q[keep], C=np.fft.fft(G, axis=0) / 8, m=np.fft.fftfreq(8, 1 / 8), z0=z[0], N=N)


def edge_field(e, zc, shift, phi):
    w = np.where(np.abs(e["m"]) == 4, np.cos(4 * phi), np.exp(1j * e["m"] * phi))
    F = np.tensordot(w, e["C"], 1)
    E = np.exp(1j * np.outer(zc - e["z0"] - shift, e["q"])) * np.cos(e["q"] * mla_wave.DZ / 2)
    return (E @ F) / e["N"]


def _refocus(field, px, lam, na, up):
    """Move the camera plane of a field [rows, across] `up` um higher, digitally (free air, within the lens NA)."""
    n = field.shape[1]
    m = int(2 ** np.ceil(np.log2(n + 512)))
    f = np.fft.fftfreq(m, px)
    h = np.where(np.abs(f) < na / lam, np.exp(1j * 2 * np.pi * (np.sqrt(np.maximum(0, 1 / lam ** 2 - f ** 2)) - 1 / lam) * up), 0)
    v = np.zeros((len(field), m), complex)
    v[:, :n] = field - 1
    return 1 + np.fft.ifft(np.fft.fft(v, axis=1) * h, axis=1)[:, :n]


def find_pic(p, field, y, x, say=lambda *_: None):
    """PIC offset from its place on the holder: facet along the light and yaw, cores sideways, height and roll."""
    say("Fitting the PIC facet edge")
    e = _edge_model(p)
    zc = z_grid()
    zc = zc[(zc > EDGE_WIN[0]) & (zc < EDGE_WIN[1])]
    data = _interp_cols(field, x, zc + FACET)
    y1_pic = dhm.first_core_y(p, "pic")
    strips = np.array_split(np.arange(len(y)), 5)
    ys, shifts, sds = [], [], []
    for rows in strips:
        line = np.median(data[rows].real, 0) + 1j * np.median(data[rows].imag, 0)
        best = None
        for s in np.arange(-40, 40.1, 1.0):
            for phi in np.arange(8) * np.pi / 4:
                m = edge_field(e, zc, s, phi)
                g = np.vdot(m, line) / np.vdot(m, m).real
                c = float(np.linalg.norm(line - g * m))
                if best is None or c < best[0]:
                    best = (c, s, phi)
        q, cost, cov = _fit(lambda q: edge_field(e, zc, q[0], q[1]), line, best[1:], np.array([0.1, 0.05]), [0, 1])
        flat = line - line.mean()
        if 1 - cost / float(np.vdot(flat, flat).real) < MIN_EXPLAINED:
            raise ValueError("The PIC facet edge was not found in the image.")
        ys.append(float(y[rows].mean()))
        shifts.append(float(q[0]))
        sds.append(float(np.sqrt(max(cov[0, 0], 0))))
    xoff, slope, sx, sslope = _line(np.array(ys) - y1_pic, shifts, sds)

    say("Finding the PIC waveguides")
    rows = (x - FACET > CORE_ROWS[0]) & (x - FACET < CORE_ROWS[1])
    part = field[:, rows].T                                   # [along the light, across]
    part = part / np.median(part.real)                        # background of the chip to 1
    lam = p.value("wavelength_nm") / 1000.0
    pitch = p.value("pic", "channel_pitch_um")
    px_y, px_x = float(y[1] - y[0]), float(x[1] - x[0])
    block = max(1, int(round(waveguide_find.BLOCK_UM / px_x)))
    # look FOCUS_UM above the core, as "Find cores" does: in focus a phase-only core fixes its height badly
    focus = waveguide_find.FOCUS_UM
    part = _refocus(part, px_y, lam, p.value("dhm", "lens_na"), focus)
    pts, info = waveguide_fit.reconstruct(part, px_y, lam, p.value("dhm", "lens_na"), (focus - 40.0, focus + 40.0),
                                          block, pitch / 2, max_dx=0.25)
    if not pts or info["explained"] < waveguide_find.MIN_EXPLAINED:
        raise ValueError("No clear PIC waveguide in the image.")
    nominal = np.array([dhm.part_origin_xy(p, "pic")[1] + i * -np.sign(axes.first_y(2, 1.0)) * pitch
                        for i in range(int(p.value("pic", "waveguide_count")))])
    v, dys, ups = [], [], []
    for w in sorted({r["wg"] for r in pts}):
        mine = [r for r in pts if r["wg"] == w]
        yf = float(np.mean([r["across_um"] for r in mine])) + y[0] - px_y / 2
        up = focus - float(np.mean([r["z_air_um"] for r in mine])) - _apparent(p)     # glass above the core lifts it
        i = int(np.argmin(np.abs(nominal - yf)))
        if abs(nominal[i] - yf) > pitch / 4:
            continue
        v.append(nominal[i] - y1_pic)
        dys.append(yf - nominal[i])
        ups.append(up)
    if len(v) < 3:
        raise ValueError("Fewer than 3 PIC waveguides found where they should be.")
    # part values give 0.5 um sd of core position error: no core can be trusted more than that
    each = np.full(len(v), max(float(p.value("pic", "core_error_um")), 0.05))
    yoff, sy = _mean(dys, each)
    zoff, broll, sz, sroll = _line(v, ups, each)
    # smallest errors the core finder showed in simulation at random positions: no uncertainty may be below them
    sx, sy, sz = np.hypot(sx, PIC_FLOOR_LIGHT_UM), np.hypot(sy, PIC_FLOOR_SIDE_UM), np.hypot(sz, PIC_FLOOR_UP_UM)
    deg = 180 / np.pi
    pose = {"x": float(xoff), "y": yoff, "z": float(zoff), "p": 0.0, "yw": float(-slope * deg), "r": float(broll * deg)}
    err = {"x": float(sx), "y": sy, "z": float(sz), "p": 0.0, "yw": float(sslope * deg), "r": float(sroll * deg)}
    return pose, err


# ---- the simulated example --------------------------------------------------------------------------------------

def example(p, mod, mla_pose, pic_pose, seed=None):
    """The one DHM image of the parts at these poses (model frame), with camera noise. Returns (field, y, x)."""
    y1, step, cen = layout(p)
    mp, pp = {**ZERO, **(mla_pose or {})}, {**ZERO, **(pic_pose or {})}
    y = y_grid(p)
    zc = z_grid()
    x = zc + FACET
    field = np.ones((len(y), len(x)), complex)
    rad = np.pi / 180
    # lenses: one cell each, numbered from lens 1 as the MLA now sits
    half = abs(step) / 2
    errs = geometry.core_offsets(p, "mla")
    count = int(p.value("mla", "lens_count"))
    order = range(count) if axes.first_y(2, 1.0) < 0 else range(count - 1, -1, -1)
    order = list(order)
    right = zc > 0
    for k in range(-4, 8):
        centre = y1 + k * step + mp["y"]
        inside = (y >= centre - half) & (y < centre + half)
        if not inside.any():
            continue
        v = k * step
        dz = mp["x"] - mp["yw"] * rad * v
        h = mp["z"] + mp["r"] * rad * v
        if 0 <= k < count:
            ey, eu = errs[order[k]]
            field[np.ix_(inside, right)] = mod.lens(y[inside] - centre - ey, zc[right], 0.0, dz, h + eu, 1.3, mp["p"])
        else:
            field[np.ix_(inside, right)] = mod.blank(zc[right], dz, h, 1.3)[None, :]
    # PIC: chip edge, then the waveguides on the chip
    e = _edge_model(p)
    left = np.where(~right)[0]
    fine = np.arange(zc[left][0] - 60, zc[left][-1] + 60, 0.25)
    wall = edge_field(e, fine, 0.0, 2.1)
    shift = pp["x"] - pp["yw"] * rad * (y - dhm.first_core_y(p, "pic"))
    for i in range(len(y)):
        at = zc[left] - shift[i]
        field[i, left] = np.interp(at, fine, wall.real) + 1j * np.interp(at, fine, wall.imag)
    far = IMG_Z[0] - 5
    view = (PX, p.value("dhm", "lens_na"), 0.0, (far + FACET, -8.0), (y[0] - PX / 2, y[-1] + PX / 2))
    pose = dict(pp, z=pp["z"] + _apparent(p))          # the camera sees the core through 16.5 um of glass
    cores, m = waveguide_find.camera_field(p, {k: pose[k] for k in ZERO}, part="pic", view=view)
    along = m["along"]
    at = (x[left] >= along[0]) & (x[left] <= along[-1])
    cores = _interp_cols(cores.T.astype(complex), along, x[left][at])       # [y, x]
    field[np.ix_(np.arange(len(y)), left[at])] *= _interp_rows(cores, y[0] + PX * np.arange(cores.shape[0]), y)
    rng = np.random.default_rng(p.value("sampling", "seed") if seed is None else seed)
    amp = 1 + p.value("dhm", "amp_noise_frac") * rng.standard_normal(field.shape)
    ph = p.value("dhm", "phase_noise_rad") * rng.standard_normal(field.shape)
    return (field * amp * np.exp(1j * ph)).astype(np.complex64), y, x


def to_mat(p, field, y, x):
    from scipy.io import savemat
    buf = io.BytesIO()
    savemat(buf, {"amplitude": np.abs(field).astype(np.float32), "phase_wrapped": np.angle(field).astype(np.float32),
                  "pixel_um": float(PX), "wavelength_um": p.value("wavelength_nm") / 1000.0,
                  "y0_um": float(y[0]), "x0_um": float(x[0])}, do_compression=True)
    return buf.getvalue()


def from_mat(p, data):
    """Read a DHM image file: amplitude, phase_wrapped (rows along the lens row, columns along the light), pixel_um,
    wavelength_um; optional y0_um, x0_um = position of the first pixel (else the planned window is assumed)."""
    from scipy.io import loadmat
    try:
        m = loadmat(io.BytesIO(data))
        amp = np.asarray(m["amplitude"], float)
        ph = np.asarray(m["phase_wrapped"], float)
        px = float(np.squeeze(m["pixel_um"]))
        lam = float(np.squeeze(m["wavelength_um"]))
    except KeyError as e:
        raise ValueError(f"The file has no '{e.args[0]}'. It needs amplitude, phase_wrapped, pixel_um, wavelength_um.")
    except Exception as e:
        raise ValueError(f"This is not a readable Matlab .mat file (version 7 or older): {e}")
    if amp.ndim != 2 or amp.shape != ph.shape or min(amp.shape) < 64:
        raise ValueError("amplitude and phase_wrapped must be two images of the same size.")
    if not (0.05 <= px <= 2.0):
        raise ValueError(f"pixel_um = {px:g} is not usable: 0.05 to 2 um on the part.")
    if abs(lam - p.value("wavelength_nm") / 1000.0) > 0.005:
        raise ValueError(f"The image is at {lam * 1000:g} nm, the app is set to {p.value('wavelength_nm'):g} nm.")
    y0 = float(np.squeeze(m["y0_um"])) if "y0_um" in m else float(y_grid(p)[0])
    x0 = float(np.squeeze(m["x0_um"])) if "x0_um" in m else float(z_grid()[0] + FACET)
    field = amp * np.exp(1j * ph)
    return field, y0 + px * np.arange(amp.shape[0]), x0 + px * np.arange(amp.shape[1])


def _png(field, y, x):
    from PIL import Image
    a = np.abs(field)
    lo, hi = np.percentile(a, (0.5, 99.5))
    img = (np.clip((a - lo) / max(hi - lo, 1e-9), 0, 1) * 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


# ---- everything together ----------------------------------------------------------------------------------------

def glass_measured(p):
    try:
        return bool(p.value("mla", "glass_measured"))
    except KeyError:
        return False


def load_model(p):
    """The wave model for these part values, or None if it has to be computed first."""
    s = mla_wave.spec(p)
    stored = mla_wave.load(s)
    return None if stored is None else Model(stored, s)


def solve(p, mod, field, y, x, true_pose=None, say=lambda *_: None):
    """The result for one image. true_pose: {mla, pic} in the model frame, only for a simulated example."""
    pic, pic_sd = find_pic(p, field, y, x, say)
    cells = find_lenses(p, mod, field, y, x, say)
    mla, mla_sd, message = mla_from_cells(p, cells)
    simulated = true_pose is not None
    out = {"simulated": simulated, "message": message, "glass_measured": glass_measured(p),
           "lenses": sum(c["lens"] for c in cells.values()), "image": _png(field, y, x), "rows": [], "notes": [],
           "warnings": [], "verdict": "NOT FOUND"}
    if mla is None:
        return out
    user = lambda q, part: axes.pose_to_user(q, part)
    sds = lambda q, part: {k: abs(v) for k, v in axes.pose_to_user(q, part).items()}
    found = {"mla": user(mla, "mla"), "pic": user(pic, "pic")}
    rel = alignment.relative_pose(p, found)
    sd_m, sd_p = sds(mla_sd, "mla"), sds(pic_sd, "pic")
    # PIC axes point the other way on two axes, so its uncertainties are swapped into the MLA's names the same way
    sd = {k: float(np.hypot(sd_m[k], sd_p[k])) for k in sd_m}
    truth = None
    if simulated:
        truth = alignment.relative_pose(p, {k: user({**ZERO, **(true_pose.get(k) or {})}, k) for k in ("mla", "pic")})
    lim = alignment.limits(p)
    names = {"x": "X (height)", "y": "Y (along the row)", "z": "Z (light)", "p": "Pitch", "yw": "Yaw", "r": "Roll"}
    checks = {r["key"]: r for r in lim["rows"]}
    ok = True
    for key in ("x", "y", "z", "p", "yw", "r"):
        row = checks.get("xy" if key in ("x", "y") else key)
        unit = "um" if key in ("x", "y", "z") else "deg"
        value, spread = float(rel[key]), float(sd[key])
        limit = row["limit"] if row else None
        if key in ("x", "y"):             # X and Y count together, as distance from the light axis
            worst = float(np.hypot(abs(rel["x"]) + 2 * sd["x"], abs(rel["y"]) + 2 * sd["y"]))
        else:
            worst = abs(value) + 2 * spread
        state = "-" if limit is None else "PASS" if worst <= limit else "FAIL"
        if key == "x" and not simulated and not out["glass_measured"]:
            state = "NOT CONFIRMED"
        light_on = key != "r"
        ok = ok and (not light_on or state in ("PASS", "-"))
        out["rows"].append(dict(key=key, name=names[key], unit=unit, found=value, sd=spread, limit=limit, state=state,
                                light_on=light_on, true=None if truth is None else float(truth[key]),
                                move=-value))
    out["verdict"] = "PASS" if ok else "FAIL"
    if not out["glass_measured"]:
        out["warnings"].append("Glass index and thickness of the MLA are ASSUMED, not measured. A wrong index of 0.012 "
                               "makes X (height) wrong by about 5 um.")
    if abs(mla["p"]) > 0.5:
        out["warnings"].append("Pitch is above 0.5 deg: the model is not tested there.")
    first = min(k for k, c in cells.items() if c["lens"])
    if first == -1:
        ok = False
        out["verdict"] = "FAIL"
        out["warnings"].append("A lens is also seen one pitch before where lens 1 should be. The lens numbers cannot be "
                               "confirmed: the MLA may be one whole pitch (or more) off.")
    elif first != 0:
        out["warnings"].append(f"The MLA is {first} whole lens pitch(es) off sideways (first lens seen there).")
    out["notes"] = [
        ("SIMULATED image: there is no real image of an MLA yet. The image is made with the same kind of wave model "
         "that reads it, so real errors will be larger.") if simulated else
        "Image from a file. The method was tested on simulated MLA images only.",
        "Uncertainty: from camera noise and the scatter between lenses. It does not include glass, radius or model "
        "errors.",
        "Pass: error plus 2 x uncertainty inside the limit. Roll is shown but is corrected later with light on.",
        "PIC pitch is taken as 0 (chip flat on its holder): one top view cannot measure it.",
    ]
    return out
