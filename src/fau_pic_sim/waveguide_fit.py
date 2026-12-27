"""Find straight waveguides in 3D from one complex DHM field (already divided by the reference).

Method and sources: see STEPS in waveguide_find.py (Dubois 2006 focus rule, fit of a round-core model to the
hologram). It sees only the field, never the known positions.

Input  field[along, across] : complex, background about 1, waveguides running roughly along axis 0.
Output one point per waveguide and per row band: across position, position along, focus distance z
       (um, air equivalent, positive = further along the refocus operator exp(+i kz z) of the model),
       peak phase (rad) and fitted radius (um).

The model says: field = 1 + sum over waveguides of [exp(i*phi*sqrt(1-((x-x0)/R)^2)) - 1], refocused by z.
So z is the distance from the waveguide to the recorded plane.  Depth below a surface at z_surf is
n_glass * (z - z_surf) (sign convention: see the report, it depends on the camera's polarizer layout).
"""
import numpy as np
from scipy.ndimage import gaussian_filter1d, shift as ndshift


class Optics:
    def __init__(self, n_px, px_um, lam_um, na, pad=1024, max_dx=0.25):
        self.n, self.px, self.lam = n_px, px_um, lam_um
        self.os = max(1, int(np.ceil(px_um / max_dx)))           # fine samples per camera pixel
        self.dx = px_um / self.os
        self.M = int(2 ** np.ceil(np.log2((n_px + 2 * pad) * self.os)))
        self.P = (self.M - n_px * self.os) // 2
        self.x = (np.arange(self.M) - self.P + 0.5) * self.dx    # um, 0 = left edge of pixel 0
        f = np.fft.fftfreq(self.M, self.dx)
        self.kz = 2 * np.pi * np.sqrt(np.maximum(0, 1 / lam_um ** 2 - f ** 2)) - 2 * np.pi / lam_um
        self.pas = np.abs(f) < na / lam_um

    def bins(self, u):                                            # camera pixel integration
        return u[self.P:self.P + self.n * self.os].reshape(self.n, self.os).mean(1)

    def refocus(self, profile, z, taper_px=40):
        """Bring a measured 1D profile back by z (object plane = recorded plane - z)."""
        t = np.ones(self.n)
        r = np.sin(np.linspace(0, np.pi / 2, taper_px)) ** 2
        t[:taper_px] = r
        t[-taper_px:] = r[::-1]
        v = np.zeros(self.M, complex)
        v[self.P:self.P + self.n * self.os] = np.repeat((profile - 1) * t, self.os)
        return self.bins(1 + np.fft.ifft(np.fft.fft(v) * self.pas * np.exp(-1j * self.kz * z)))

    def part(self, q, sub=4):
        """What one waveguide q = (x0, z, phi, R) adds to the recorded profile."""
        x0, z, phi, R = q
        R = abs(R)
        off = (np.arange(sub) + 0.5) / sub - 0.5
        u = np.zeros(self.M, complex)
        i0 = max(0, int((x0 - R - self.x[0]) / self.dx) - 2)
        i1 = min(self.M, int((x0 + R - self.x[0]) / self.dx) + 3)
        xf = self.x[i0:i1, None] + off * self.dx - x0
        u[i0:i1] = (np.exp(1j * phi * np.sqrt(np.clip(1 - (xf / R) ** 2, 0, None))) - 1).mean(1)
        return self.bins(np.fft.ifft(np.fft.fft(u) * np.exp(1j * self.kz * z) * self.pas))

    def model(self, p):
        """Recorded profile for waveguides p = [[x0, z, phi, R], ...]."""
        return 1 + sum(self.part(q) for q in np.reshape(p, (-1, 4)))


def line_profile(rows):
    """Median along the waveguide (ignores dust), background scaled to 1."""
    u = np.median(rows.real, 0) + 1j * np.median(rows.imag, 0)
    return u / (np.median(u.real) + 1j * np.median(u.imag))


def estimate_tilt(field, bands=8, max_lag=40):
    """Sideways drift of the waveguides in pixels per row."""
    H = field.shape[0]
    ref, ys, sh = None, [], []
    lags = np.arange(-max_lag, max_lag + 1)
    for b in range(bands):
        a = np.abs(line_profile(field[b * H // bands:(b + 1) * H // bands]))
        a = a - gaussian_filter1d(a, 60)
        if ref is None:
            ref = a
        c = np.array([np.dot(ref[max_lag:-max_lag], np.roll(a, l)[max_lag:-max_lag]) for l in lags])
        i = int(c.argmax())
        d = 0.0
        if 0 < i < len(c) - 1:
            d = 0.5 * (c[i - 1] - c[i + 1]) / (c[i - 1] - 2 * c[i] + c[i + 1])
        ys.append((b + 0.5) * H / bands)
        sh.append(-(lags[i] + d))
    return float(np.polyfit(ys, sh, 1)[0])


def straighten(field, k):
    H = field.shape[0]
    out = np.empty_like(field)
    for y in range(H):
        d = -k * (y - H / 2)
        out[y] = (ndshift(field[y].real, d, order=1, mode="nearest")
                  + 1j * ndshift(field[y].imag, d, order=1, mode="nearest"))
    return out


def find_focus(opt, profile, z_range, step=2.0):
    """Dubois, Schockaert, Callens, Yourassowsky, Opt. Express 14, 5895 (2006):
    for a pure phase object the integrated amplitude is MAXIMUM in focus."""
    zs = np.arange(z_range[0], z_range[1] + step, step)
    s = [np.abs(opt.refocus(profile, z)).sum() for z in zs]
    return float(zs[int(np.argmax(s))])


def detect(opt, focused, min_sep_um, rel=0.35, edge_um=10.0):
    """Waveguide positions in the refocused profile: phase peaks, strongest first."""
    ph = gaussian_filter1d(np.angle(focused), max(1.0, 1.0 / opt.px))
    ph = ph - np.median(ph)
    a = np.abs(ph)
    a[: int(edge_um / opt.px)] = 0
    a[-int(edge_um / opt.px):] = 0
    top, found = a.max(), []
    sep = int(min_sep_um / opt.px)
    while a.max() > rel * top:
        j = int(a.argmax())
        found.append(((j + 0.5) * opt.px, float(ph[j])))
        a[max(0, j - sep):j + sep] = 0
    return sorted(found)


def _highpass(v, sig):
    return v - (gaussian_filter1d(v.real, sig) + 1j * gaussian_filter1d(v.imag, sig))


def _split(v):
    return np.concatenate([v.real, v.imag])


def fit(opt, profile, p0, highpass_um=80.0, iters=40):
    """Damped Gauss-Newton. A smooth background is removed from data and model (high-pass)."""
    step = np.array([2e-3, 2e-2, 1e-4, 2e-3])
    sig = highpass_um / opt.px
    data = _highpass(profile - 1, sig)

    def resid(p):
        return _split(_highpass(opt.model(p) - 1, sig) - data)

    p = np.array(p0, float).ravel()
    r, mu = resid(p), 1e-3
    for _ in range(iters):
        J = []
        for i in range(p.size):                 # only the waveguide that owns this number changes
            w, k = i // 4, i % 4
            q = p[4 * w:4 * w + 4]
            e = np.zeros(4)
            e[k] = step[k]
            J.append(_split(_highpass(opt.part(q + e) - opt.part(q - e), sig)) / (2 * step[k]))
        J = np.array(J).T
        A, g = J.T @ J, J.T @ r
        while True:
            dp = -np.linalg.solve(A + mu * np.diag(np.diag(A) + 1e-9), g)
            r2 = resid(p + dp)
            if r2 @ r2 < r @ r or mu > 1e8:
                break
            mu *= 10
        if r2 @ r2 >= r @ r:
            break
        p, r, mu = p + dp, r2, max(mu / 10, 1e-7)
        if np.all(np.abs(dp) < np.tile(step, p.size // 4) * 0.1):
            break
    d2 = _split(data)
    return p.reshape(-1, 4), float(1 - r @ r / (d2 @ d2))


def reconstruct(field, px_um, lam_um, na, z_range, rows_per_point, min_sep_um, radius0_um=3.0, max_dx=0.25):
    """Full chain. Returns (points, info)."""
    H, W = field.shape
    opt = Optics(W, px_um, lam_um, na, max_dx=max_dx)
    k = estimate_tilt(field)
    S = straighten(field, k)
    whole = line_profile(S)
    z0 = find_focus(opt, whole, z_range)
    wg = detect(opt, opt.refocus(whole, z0), min_sep_um)
    if not wg:
        return [], dict(tilt_px_per_row=k, focus_z_um=z0, n_waveguides=0, explained=0.0, whole=[])
    p0 = [[x, z0, ph, radius0_um] for x, ph in wg]
    p_all, expl = fit(opt, whole, p0)
    points = []
    for s in range(H // rows_per_point):
        y0, y1 = s * rows_per_point, (s + 1) * rows_per_point
        p, e = fit(opt, line_profile(S[y0:y1]), p_all)
        yc = (y0 + y1) / 2
        for w, (x0, z, phi, R) in enumerate(p):
            points.append(dict(wg=w + 1, along_um=yc * px_um, across_um=x0 + k * (yc - H / 2) * px_um,
                               z_air_um=z, phi=phi, radius_um=abs(R), explained=e))
    info = dict(tilt_px_per_row=k, focus_z_um=z0, n_waveguides=len(wg), explained=expl,
                whole=[dict(across_um=a, z_air_um=b, phi=c, radius_um=abs(d)) for a, b, c, d in p_all])
    return points, info


def reconstruct_fibres(field, px_um, lam_um, na, z_range, rows_per_point, min_sep_um, light, n_medium, height_um,
                       max_dx=0.25, z_step=5.0, rel=0.4, edge_um=10.0):
    """Fibres of known size and index (light(x, dx, kz) gives the light leaving one fibre of outer diameter height_um at x = 0).
    Matched filter for the start values, then a damped Gauss-Newton fit of sideways and focus for all fibres.
    The field must already be divided by the bare block: fibres fill the view, so no background is taken from it."""
    H, W = field.shape
    opt = Optics(W, px_um, lam_um, na, max_dx=max_dx)
    f = np.fft.fftfreq(opt.M, opt.dx)
    kz_m = 2 * np.pi * np.sqrt(np.maximum(0, (n_medium / lam_um) ** 2 - f ** 2)) - 2 * np.pi * n_medium / lam_um
    mid = opt.x[opt.M // 2]
    core = np.fft.fft(light(opt.x - mid, opt.dx, kz_m) - 1) * np.exp(-0.5j * kz_m * height_um)  # back to the centre

    def one(x0, z):
        return opt.bins(np.fft.ifft(core * np.exp(-2j * np.pi * f * (x0 - mid) + 1j * opt.kz * z) * opt.pas))

    k = estimate_tilt(field)
    S = straighten(field, k)
    flat = lambda rows: np.median(rows.real, 0) + 1j * np.median(rows.imag, 0) - 1
    data = flat(S)
    # start values: slide the picture of one fibre over the data (FFT correlation), for every focus height
    shifts = (np.arange(W) + 0.5) * px_um
    at = (W // 2 + 0.5) * px_um
    L = 2 ** int(np.ceil(np.log2(2 * W)))
    D = np.fft.fft(data, L)
    best = None
    for z in np.arange(z_range[0], z_range[1] + z_step, z_step):
        T = one(at, z)
        c = np.fft.ifft(D * np.conj(np.fft.fft(T, L)))
        score = c[(np.arange(W) - W // 2) % L].real / np.sqrt((np.abs(T) ** 2).sum())
        score[(shifts < edge_um) | (shifts > W * px_um - edge_um)] = -np.inf
        if best is None or score.max() > best[0]:
            best = (score.max(), z, score)
    _, z0, score = best
    s, found = score.copy(), []
    sep = int(min_sep_um / px_um)
    while s.max() > rel * score.max():
        j = int(s.argmax())
        found.append(shifts[j])
        s[max(0, j - sep):j + sep] = -np.inf
    p0 = np.array([[x, z0] for x in sorted(found)])

    def fit_xz(d, p, iters=30):
        step = np.array([2e-3, 2e-2])
        resid = lambda q: _split(sum(one(*r) for r in q.reshape(-1, 2)) - d)
        p = p.ravel().copy()
        r, mu = resid(p), 1e-3
        for _ in range(iters):
            J = []
            for i in range(p.size):
                q = p[i - i % 2:i - i % 2 + 2]
                e = np.zeros(2)
                e[i % 2] = step[i % 2]
                J.append(_split(one(*(q + e)) - one(*(q - e))) / (2 * e[i % 2]))
            J = np.array(J).T
            A, g = J.T @ J, J.T @ r
            while True:
                dp = -np.linalg.solve(A + mu * np.diag(np.diag(A) + 1e-9), g)
                r2 = resid(p + dp)
                if r2 @ r2 < r @ r or mu > 1e8:
                    break
                mu *= 10
            if r2 @ r2 >= r @ r:
                break
            p, r, mu = p + dp, r2, max(mu / 10, 1e-7)
            if np.all(np.abs(dp) < np.tile(step, p.size // 2) * 0.1):
                break
        d2 = _split(d)
        return p.reshape(-1, 2), float(1 - r @ r / (d2 @ d2))

    p_all, _ = fit_xz(data, p0)
    points = []
    for n in range(H // rows_per_point):
        y0, y1 = n * rows_per_point, (n + 1) * rows_per_point
        p, e = fit_xz(flat(S[y0:y1]), p_all, iters=8)
        yc = (y0 + y1) / 2
        for w, (x0, z) in enumerate(p):
            points.append(dict(wg=w + 1, along_um=yc * px_um, across_um=x0 + k * (yc - H / 2) * px_um,
                               z_air_um=z, explained=e))
    return points
