"""3D wave model of the first lens array as the DHM sees it (light upward through the 2 mm glass).

Method: wave propagation method (Brenner and Singer, Appl. Opt. 32, 4984, 1993), scalar, one way, coherent,
checked in the project's simulation against the exact solution for a glass cylinder (2027-01-02). One lens pitch is
computed; the row of lenses repeats it.

Wave frame: x = height (toward the camera), y = along the lens row, z = along the light from the PIC. The PIC facet
is at z = -175 um. What is stored ("model") is the camera-side field, limited to the lens NA:
  G[j]  the field for glass height H0 + j/8 of one phase turn (the unknown glass phase is fitted later)
  dT    change per degree of MLA pitch
"""
import hashlib
import json
import os
from pathlib import Path

import numpy as np
from scipy import fft

NY, NZ, DZ = 256, 8192, 0.25
FACET_Z = -175.0
TILT_DEG = 0.24
STEPS = 8
SHIPPED = Path(__file__).resolve().parent / "data"
VERSION = 1          # raise when the model itself changes: stored models are then computed again


def spec(p):
    """The part values the model depends on."""
    v = lambda *k: float(p.value(*k))
    if v("mla", "lens_radius_um") < v("mla", "lens_base_diameter_um") / 2:
        raise ValueError("MLA: the lens radius cannot be smaller than half the lens diameter.")
    if not 1.0 < v("mla", "lens_n_1310") < 4.0:
        raise ValueError("MLA: the lens glass index must be between 1 and 4.")
    return {"version": VERSION, "lam": v("wavelength_nm") / 1000.0, "na": v("dhm", "lens_na"),
            "n": v("mla", "lens_n_1310"), "height": v("mla", "plate_height_um"), "radius": v("mla", "lens_radius_um"),
            "base": v("mla", "lens_base_diameter_um"), "pitch": v("mla", "lens_pitch_um"),
            "length": v("mla", "substrate_thickness_um"),
            "apex": v("mla", "gap_to_pic_um") - v("mla", "lens_sag_um") + FACET_Z}


def key(s):
    return hashlib.sha256(json.dumps(s, sort_keys=True).encode()).hexdigest()[:16]


def _grid(s):
    dy = s["pitch"] / NY
    y = (np.arange(NY) - NY / 2) * dy
    z = (np.arange(NZ) - NZ / 2) * DZ
    return y, z, dy


def _wave(s, H, tilt=0.0, lens=True, dxb=0.25, dxw=2.0):
    """Exit field at height H over one lens pitch (NY x NZ), or (1 x NZ) without a lens."""
    n, R, A = s["n"], s["radius"], s["base"] / 2.0
    k = 2 * np.pi / s["lam"]
    y, z, dy = _grid(s)
    ky = 2 * np.pi * fft.fftfreq(NY, dy)[:, None]
    kz = 2 * np.pi * fft.fftfreq(NZ, DZ)[None, :]
    wave_kx = lambda m: np.sqrt(((m * k) ** 2 - ky ** 2 - kz ** 2).astype(complex))
    absz = np.clip((np.abs(z) - 850) / (1024 - 850), 0, 1)
    sag = R - np.sqrt(R * R - A * A)
    zv = s["apex"]
    zb, zfar = zv + sag, zv + s["length"]
    th, xc = np.radians(tilt), s["height"] / 2.0
    ka, kg = wave_kx(1.0), wave_kx(n)

    def wall(xm):                                    # glass fraction of each z cell for the flat plate
        off = th * (xm - xc)
        return np.clip((z - (zb + off)) / DZ + 0.5, 0, 1) * np.clip(((zfar + off) - z) / DZ + 0.5, 0, 1)

    def slab(u, x0, x1, step, kA, kG):
        m = max(1, int(np.ceil((x1 - x0) / step)))
        d = (x1 - x0) / m
        fa = np.exp(1j * (kA - k) * d).astype(np.complex64)
        fg = np.exp(1j * (kG - k) * d).astype(np.complex64)
        damp = np.exp(-0.05 * absz ** 2 * d).astype(np.float32)
        for i in range(m):
            fr = wall(x0 + (i + .5) * d).astype(np.float32)[None, :]
            F = fft.fft2(u * damp, workers=-1)
            a = fft.ifft2(F * fa, workers=-1)
            u = a + fr * (fft.ifft2(F * fg, workers=-1) - a)
        return u

    u = np.ones((1, NZ), np.complex64)
    if not lens:
        return slab(u, 0.0, H, dxw, ka[:1], kg[:1])
    u = slab(u, 0.0, xc - A, dxw, ka[:1], kg[:1])    # below the lenses nothing depends on y
    u = np.repeat(u, NY, 0)
    m = int(round(2 * A / dxb))
    d = 2 * A / m
    fa = np.exp(1j * (ka - k) * d).astype(np.complex64)
    fg = np.exp(1j * (kg - k) * d).astype(np.complex64)
    damp = np.exp(-0.05 * absz ** 2 * d).astype(np.float32)
    sub = (np.arange(4) + .5) / 4 - .5
    yy = (y[:, None] + sub * dy).ravel()
    for i in range(m):
        x = xc - A + (i + .5) * d
        off = th * (x - xc)
        fr = np.repeat(wall(x).astype(np.float32)[None, :], NY, 0)
        j = np.where((z > zv + off - 1) & (z < zb + off + 1))[0]
        zz = (z[j][:, None] + sub * DZ - off).ravel()
        r2 = (x - xc) ** 2 + yy[:, None] ** 2 + (zz[None, :] - (zv + R)) ** 2
        inside = ((r2 <= R * R) & (zz[None, :] >= zv) & (zz[None, :] < zb)) | (zz[None, :] >= zb)
        fr[:, j] = inside.reshape(NY, 4, len(j), 4).mean((1, 3))
        F = fft.fft2(u * damp, workers=-1)
        a = fft.ifft2(F * fa, workers=-1)
        u = a + fr * (fft.ifft2(F * fg, workers=-1) - a)
    return slab(u, xc + A, H, dxw, ka, kg)


def build(s, progress=None, **steps):
    """Compute the model for the values s. About 5 minutes on 4 processor cores."""
    k = 2 * np.pi / s["lam"]
    y, z, dy = _grid(s)
    ky = 2 * np.pi * fft.fftfreq(NY, dy)[:, None]
    kz = 2 * np.pi * fft.fftfreq(NZ, DZ)[None, :]
    keep = (ky ** 2 + kz ** 2) <= (k * s["na"]) ** 2
    rows, cols = keep.any(1), keep.any(0)
    ka = np.sqrt(np.maximum(k * k - ky ** 2 - kz ** 2, 0))
    H0 = s["height"]
    turn = s["lam"] / (s["n"] - 1.0)               # glass height for one turn of phase

    def camera(u, H):                              # NA-limited, refocused to the reference height H0
        F = fft.fft2(u, workers=-1)
        F[~keep[:len(F)]] = 0
        return (F * np.exp(-1j * (ka[:len(F)] - k) * (H - H0)))

    jobs = [(H0 + j * turn / STEPS, 0.0) for j in range(STEPS)] + [(H0, TILT_DEG)]
    out, blank = [], []
    for i, (H, tilt) in enumerate(jobs):
        out.append(camera(_wave(s, H, tilt, **steps), H)[np.ix_(rows, cols)])
        if tilt == 0.0:                            # the same plate without a lens: tells the end of the row
            b = camera(_wave(s, H, lens=False, **steps), H)[0, cols]
            blank.append(b)
        if progress:
            progress(i + 1, len(jobs))
    G = np.array(out[:STEPS], np.complex64)
    dT = ((out[STEPS] - out[0]) / TILT_DEG).astype(np.complex64)
    return {"G": G, "dT": dT, "blank": np.array(blank, np.complex64), "rows": np.where(rows)[0],
            "cols": np.where(cols)[0], "spec": json.dumps(s, sort_keys=True)}


def cache_dir():
    return Path(os.environ.get("FAU_PIC_RUNTIME_DIR") or Path(__file__).resolve().parents[2] / "runtime") / "mla_models"


def load(s):
    """The stored model for these values (shipped with the app, or computed earlier), else None."""
    name = f"mla_{key(s)}.npz"
    for folder in (SHIPPED, cache_dir()):
        if (folder / name).is_file():
            with np.load(folder / name) as d:
                return {k: d[k] for k in d.files}
    return None


def save(model, folder=None):
    folder = Path(folder or cache_dir())
    folder.mkdir(parents=True, exist_ok=True)
    s = json.loads(str(model["spec"]))
    path = folder / f"mla_{key(s)}.npz"
    tmp = path.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, **model)
    os.replace(tmp, path)
    return path
