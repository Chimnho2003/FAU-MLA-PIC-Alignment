"""Transmission DHM forward model for the PIC (stage 3a, assumed setup).

Setup (CD, 2026-12-22): IR source below, light goes up through the chip to a lensless
sensor on top; top view. Object = PIC only for now (MLA and FAU later).

Object: complex transmittance on a grid in the x-y plane (top view).
  OPD(x,y) = sum_layers (n_layer(x,y) - 1) * t_layer(x,y)        [um]  (total, not height)
  phase    = 2 pi OPD / lambda                                    [rad] (wrapped on the sensor)
  amp      = exp(-alpha/2 * t_total)
Propagation: angular spectrum over sensor_distance_um, sensor pixel pitch.
Sensor: intensity |U|^2 plus Gaussian noise (assumed). No phase retrieval yet.

Physical limits (printed by summary()):
  - phase wraps: total OPD / lambda cycles through the chip (hundreds of cycles);
  - one transmission image gives total OPD only: top and bottom surfaces cannot be told apart.
All values come from params; assumed ones are tagged in params/default.json.
"""
import math

import numpy as np

from .params import Params


def _n(p, key):
    return p.value("materials", key)


def _waveguide_halfwidth(x, G):
    """Half width of the waveguide at x (x <= 0): facet width at 0, linear taper, channel width."""
    w1, w2, L = G["wgF"], G["wgW"], G["taperL"]
    t = np.clip(-x / L, 0.0, 1.0) if L > 0 else np.ones_like(x)
    return 0.5 * (w1 + (w2 - w1) * t)


def pic_object(p, pixel_um=None):
    """Return (x, y, opd_um, amp) for the PIC field of view (facet region, top view)."""
    lam = p.value("wavelength_nm") / 1000.0
    fov = p.value("dhm", "fov_x_um")
    dx = pixel_um if pixel_um else p.value("dhm", "pixel_um")
    N = p.value("pic", "waveguide_count")
    pitch = p.value("pic", "channel_pitch_um")
    halfY = (N - 1) * pitch / 2 + 2 * pitch
    G = {
        "wgF": p.value("pic", "waveguide_facet_width_um"),
        "wgW": p.value("pic", "waveguide_width_um"),
        "taperL": p.value("pic", "waveguide_taper_length_um"),
    }
    chipT = p.value("pic", "chip_thickness_um")
    lc = p.value("pic", "lower_cladding_um")
    wgH = p.value("pic", "waveguide_height_um")
    coreDepth = p.value("pic", "core_height_um")
    uc = max(0.05, coreDepth - wgH / 2)

    x = -fov + dx * (np.arange(int(round(fov / dx))) + 0.5)      # x from -fov to 0
    y = -halfY + dx * (np.arange(int(round(2 * halfY / dx))) + 0.5)
    X, Y = np.meshgrid(x, y, indexing="xy")                      # shape (ny, nx)

    nSi, nOx = _n(p, "silicon_n_1310"), _n(p, "sio2_n_1310")
    # core layer: silicon under each waveguide (area coverage by linear sub-pixel estimate), SiO2 elsewhere
    core_cov = np.zeros_like(X)
    hw = _waveguide_halfwidth(X, G)
    for i in range(N):
        yc = (i - (N - 1) / 2) * pitch
        d = hw - np.abs(Y - yc)                                  # >0 inside waveguide
        core_cov = np.maximum(core_cov, np.clip(d / dx + 0.5, 0.0, 1.0))
    opd = ((nSi - 1) * chipT + (nOx - 1) * lc + (nOx - 1) * uc
           + ((nSi - 1) * core_cov + (nOx - 1) * (1 - core_cov)) * wgH)
    alpha = p.value("dhm", "alpha_per_cm") * 1e-4               # 1/um
    amp = np.exp(-0.5 * alpha * (chipT + lc + wgH + uc)) * np.ones_like(opd)
    return x, y, opd, amp, lam


def phase_wrapped(opd_um, lam_um):
    return np.angle(np.exp(1j * 2 * np.pi * opd_um / lam_um))


def angular_spectrum(field, dx_um, z_um, lam_um):
    """Free-space propagation of a sampled field over z (angular spectrum, evanescent cut)."""
    ny, nx = field.shape
    fx = np.fft.fftfreq(nx, d=dx_um)
    fy = np.fft.fftfreq(ny, d=dx_um)
    FX, FY = np.meshgrid(fx, fy, indexing="xy")
    arg = (1.0 / lam_um) ** 2 - FX ** 2 - FY ** 2
    prop = arg > 0
    kz = np.sqrt(np.where(prop, arg, 0.0))
    H = np.where(prop, np.exp(1j * 2 * np.pi * z_um * kz), 0.0)
    return np.fft.ifft2(np.fft.fft2(field) * H)


def simulate(p, seed=None, pixel_um=None):
    """Return dict with object amplitude/phase and sensor intensity (noisy) on the grid."""
    x, y, opd, amp, lam = pic_object(p, pixel_um)
    dx = float(x[1] - x[0])
    field_obj = amp * np.exp(1j * 2 * np.pi * opd / lam)
    z = p.value("dhm", "sensor_distance_um")
    field_s = angular_spectrum(field_obj, dx, z, lam)
    I = np.abs(field_s) ** 2
    rng = np.random.default_rng(p.value("sampling", "seed") if seed is None else seed)
    sigma = p.value("dhm", "noise_frac") * I.mean()
    I_noisy = np.clip(I + rng.normal(0.0, sigma, I.shape), 0.0, None)
    return {
        "x": x, "y": y, "dx_um": dx, "lam_um": lam,
        "opd_um": opd, "obj_amp": amp, "obj_phase_wrapped": phase_wrapped(opd, lam),
        "sensor_I": I, "sensor_I_noisy": I_noisy, "z_um": z,
    }


def summary(p, out):
    lam = out["lam_um"]
    opd = out["opd_um"]
    cycles = opd.max() / lam
    cycles_min = opd.min() / lam
    return {
        "wavelength_nm": lam * 1000,
        "grid_dx_um": out["dx_um"],
        "grid_shape": list(out["opd_um"].shape),
        "opd_um_min": float(opd.min()), "opd_um_max": float(opd.max()),
        "phase_cycles_max": float(cycles), "phase_cycles_min": float(cycles_min),
        "sensor_distance_um": out["z_um"],
        "nyquist_period_um": 2 * out["dx_um"],
        "limit_note": "one image gives total OPD only: top and bottom surfaces are not separable",
        "assumed": ["fov_x_um", "pixel_um", "sensor_distance_um", "noise_frac", "alpha_per_cm"],
    }


def to_png_gray(path, arr):
    """Save a 2-D array as an 8-bit grey PNG (min-max scaled)."""
    from PIL import Image
    a = np.asarray(arr, dtype=float)
    lo, hi = np.nanmin(a), np.nanmax(a)
    img = np.zeros(a.shape, dtype=np.uint8) if hi <= lo else ((a - lo) / (hi - lo) * 255).astype(np.uint8)
    Image.fromarray(img[::-1]).save(path)   # y up
