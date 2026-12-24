# FAU/MLA to PIC 6-DOF alignment simulator

Software to simulate FAU/MLA-to-PIC alignment in 6 DOF with SWIR DHM and 3D point clouds.

Status: stage 1 only. Synthetic point clouds of a PIC edge and a FAU fiber block, with parameters you can edit.

## Stage 1

- `params/default.json`: every input with value, unit, source and tag.
  - `sourced`: CPO vault, or a cited primary/manufacturer source.
  - `verify`: value from a cited source, not re-checked against the original.
  - `guess`: my assumption. Replace with real data.
  - `unknown`: no value found (value null, not used).
- Refractive indices (1310 nm): Si 3.5020 (Green 2008), SiO2 1.4468 (Malitson 1965), Si3N4 2.0031 (Luke 2015). The Si, SiO2 and Si3N4 values were read from the refractiveindex.info database or computed from its Sellmeier formulas. SMF-28 effective group index 1.4677 is from the Corning datasheet, not a core index. SMF-28 core index is unknown.
- `src/fau_pic_sim/geometry.py`: PIC edge, FAU fiber block, MLA (1D row of spherical lenses). Ground-truth normals and roughness noise.
- MLA defaults: Sumita catalogue (202611), 127 um pitch, 125 um lens diameter, 10 um sag, 0.76 mm substrate, Ra 30 nm (lens). Radius (about 200 um) and index (about 1.57 at 1550 nm) are calculated, not vendor data. Design wavelength 1550 nm is kept beside the simulator's 1310 nm. Focal length, NA, conic, coating and 1310 nm index are unknown or inconsistent (NA 0.14 vs 0.18 implied) and are marked as such.
- Lens roughness is Ra (mean |h|), so Rq = sqrt(pi/2) * Ra. The substrate top under each lens is hidden and not sampled.
- `src/fau_pic_sim/cli.py`: writes `pic.ply`, `fau.ply`, `mla.ply`, CSV copies and `summary.json`.
- `src/fau_pic_sim/app.py`: local web app on 127.0.0.1. Edit every parameter, generate, view in 3D, save to `params/user.json`.

Run:

```bash
PYTHONPATH=src python -m fau_pic_sim.cli --out out/run1
PYTHONPATH=src python -m fau_pic_sim.app          # opens http://127.0.0.1:8765
PYTHONPATH=src python -m unittest discover -s tests -v
```

Roughness: Gaussian height noise. PIC uses Sq directly. FAU uses Ra, converted with Rq = sqrt(pi/2) * Ra.

## Stage 2 (in progress): surface analysis

- `src/fau_pic_sim/analysis.py`: normals (PCA on k-NN, oriented toward a viewpoint), roughness (global plane, local patch with unbiased RMS, sphere fit for lenses), edges (surface variation or normal jump). Each method is a name you can swap in `AnalysisConfig`.
- Validation against simulated truth: normal angle error, edge precision/recall (truth = part-label boundary), roughness vs input.
- The app's "Analyse surface" button shows the results and colours points by label, edge flag or normal error.
- Roughness is applied along the true surface normal. With the Sumita MLA (Ra 30 nm), lens Ra reads 29.96 nm against a 30 nm input.
- Edge threshold: surface variation 0.001 (default). 0.02 misses the 18 deg MLA rim.
- FAU fiber ends are flat disks (not rings), and fiber boundaries are excluded from the edge score (no height step).
- Known bias: `local_patch` reads about +9% (k=12), +5% (k=20), +2% (k=40) above input on flat noise, because the sqrt(k/(k-3)) correction does not account for noise-dependent neighbour selection. Use k=40 for a closer estimate.

## Not yet

- Lab SWIR DHM reader (waiting for data format).
- Elmo motion layer (waiting for PLC and drive models).
- Edge detection, normals from real clouds, pose estimation (later steps).
- MLA geometry is an assumption (1D row, spherical lens caps). CD has not defined the MLA yet.

## 2.5D viewer and DOF layers

Run: `PYTHONPATH=src python -m fau_pic_sim.app` (opens http://127.0.0.1:8765).

- Views: PIC, MLA and FAU are separate solids. PIC shows substrate, lower cladding, waveguide layer (orange, display width) and upper cladding. MLA shows lens layer and substrate with lens caps. FAU is off by default.
- DOF focus layers (toolbar): one layer = points in focus at one SWIR DHM focus position. Thickness = depth of field, DOF = 2 lambda / NA^2 (air), from SWIR DHM handoff report v5, Sec. 5.2. Spacing = DOF + 2 um gap, or a 2 um focus step (setting). Step through layers with the slider; PIC points outside the current layer are hidden when "in-focus only" is on.
- Unknown and marked as guesses in `params/default.json` (`optics`): objective NA (0.14, guess), magnification and pixel pitch (not received, so the DOF detector term is not applied). Depth in glass/Si is apparent depth x n (not applied). Top view assumed.

## Desktop app (Windows)

Own window, own taskbar icon, no browser. Code: `desktop/`, packaging: `packaging/`, build: `.github/workflows/windows-build.yml`.

- Name: `desktop/config.py`. Icon: `assets/app.ico`, made from `assets/PML_logo.png`.
- Settings: `%APPDATA%\PML CPO\user.json` (not `params\user.json` in the old folder). An old settings file is copied once if it exists.
- Updates: new Python code from branch `UPDATE_BRANCH` is downloaded every 5 minutes. A new `.exe` is needed when `exe_build.txt` in the code is higher than the `.exe` build (`EXE_BUILD` in `desktop/config.py`). Then the app shows a message with the release link and keeps the current code.
- Versions: the number comes from `version.txt` in the update branch (top right in the app). Downloaded code is kept in `%APPDATA%\PML CPO\versions\vX.Y`; only the running version and the one before it are kept. Every version has an entry in `CHANGELOG.md`, or the Windows build fails.
- The program carries only the libraries listed in `packaging/app.spec`. `tests/test_desktop_spec.py` fails if the simulation imports one that is not listed (without it, "DHM images" failed in the installed app up to build 28).
- Install: download `PML-CPO-Setup.exe` from the `desktop-latest` release and run it. Later program versions show an "Update now" button in the app.
- From source (dev): `pip install -r requirements-desktop.txt`, then `python -m desktop.main`.
