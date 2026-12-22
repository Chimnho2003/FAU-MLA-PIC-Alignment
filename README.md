# FAU/MLA to PIC 6-DOF alignment simulator

Software to simulate FAU/MLA-to-PIC alignment in 6 DOF with SWIR DHM and 3D point clouds.

Status: stage 1 only. Synthetic point clouds of a PIC edge and a FAU fiber block, with parameters you can edit.

## Stage 1 (done)

- `params/default.json`: every input with value, unit, source and tag.
  - `sourced`: from the CPO vault.
  - `verify`: literature value, not yet checked against a primary source.
  - `guess`: my assumption. Replace with real data.
- `src/fau_pic_sim/geometry.py`: PIC and FAU surfaces, sampled with ground-truth normals and roughness noise.
- `src/fau_pic_sim/cli.py`: writes `pic.ply`, `fau.ply`, CSV copies and `summary.json` (lists unverified inputs).

Run:

```bash
PYTHONPATH=src python -m fau_pic_sim.cli --out out/run1
PYTHONPATH=src python -m unittest discover -s tests -v
```

Roughness: Gaussian height noise. PIC uses Sq directly. FAU uses Ra, converted with Rq = sqrt(pi/2) * Ra.

## Not yet

- Lab SWIR DHM reader (waiting for data format).
- Elmo motion layer (waiting for PLC and drive models).
- Edge detection, normals from real clouds, pose estimation (later steps).
