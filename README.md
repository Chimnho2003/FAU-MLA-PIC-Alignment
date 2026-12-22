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
- Roughness is now applied along the true surface normal (fixed 2026-12-22). MLA lens roughness reads 1.99 nm against a 2.0 nm input.
- FAU fiber ends are flat disks (not rings), and fiber boundaries are excluded from the edge score (no height step).
- Known bias: `local_patch` reads about +9% (k=12), +5% (k=20), +2% (k=40) above input on flat noise, because the sqrt(k/(k-3)) correction does not account for noise-dependent neighbour selection. Use k=40 for a closer estimate.

## Not yet

- Lab SWIR DHM reader (waiting for data format).
- Elmo motion layer (waiting for PLC and drive models).
- Edge detection, normals from real clouds, pose estimation (later steps).
- MLA geometry is an assumption (1D row, spherical lens caps). CD has not defined the MLA yet.
