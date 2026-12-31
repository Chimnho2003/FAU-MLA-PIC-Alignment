# Technical notes

Details for people who work on the code. Start with the [README](../README.md) for what the project does. File paths and commands start from the main folder of the repository.

Since v1.34 the app shows the PIC, the MLA and the FAU, with a second MLA on the FAU side. Set `mla.enabled` to false in `params/default.json` to see the FAU facing the PIC directly, as in v1.22 to v1.33.

## Inputs and 3D points

- `params/default.json`: every input with value, unit, source and tag.
  - `sourced`: project notes, or a cited primary/manufacturer source.
  - `verify`: value from a cited source, not re-checked against the original.
  - `guess`: my assumption. Replace with real data.
  - `unknown`: no value found (value null, not used).
- Refractive indices (1310 nm): Si 3.5020 (Green 2008), SiO2 1.4468 (Malitson 1965), Si3N4 2.0031 (Luke 2015). The Si, SiO2 and Si3N4 values were read from the refractiveindex.info database or computed from its Sellmeier formulas. SMF-28 effective group index 1.4677 is from the Corning datasheet, not a core index. SMF-28 core index is unknown.
- `src/fau_pic_sim/geometry.py`: PIC edge, FAU fiber block, MLA (1D row of spherical lenses). Ground-truth normals and roughness noise.
- MLA defaults: Sumita catalogue (202611), 127 um pitch, 125 um lens diameter, 10 um sag, 0.76 mm substrate, Ra 30 nm (lens). Radius (about 200 um) and index (about 1.57 at 1550 nm) are calculated, not vendor data. Design wavelength 1550 nm is kept beside the simulator's 1310 nm. Focal length, NA, conic, coating and 1310 nm index are unknown or inconsistent (NA 0.14 vs 0.18 implied) and are marked as such.
- Lens roughness is Ra (mean |h|), so Rq = sqrt(pi/2) * Ra. The substrate top under each lens is hidden and not sampled.
- `src/fau_pic_sim/cli.py`: writes `pic.ply` and `fau.ply` (and `mla.ply` when the MLA is on), CSV copies and `summary.json`.
- `src/fau_pic_sim/app.py`: local web app on 127.0.0.1. Edit every parameter, generate, view in 3D, save to `params/user.json`.

Run:

```bash
PYTHONPATH=src python -m fau_pic_sim.cli --out out/run1
PYTHONPATH=src python -m fau_pic_sim.app          # opens http://127.0.0.1:8765
pip install pytest
python -m pytest tests                             # the older tests switch the MLA on (tests/conftest.py)
```

Roughness: Gaussian height noise. PIC uses Sq directly. FAU uses Ra, converted with Rq = sqrt(pi/2) * Ra.

## Surface analysis (in progress)

- `src/fau_pic_sim/analysis.py`: normals (PCA on k-NN, oriented toward a viewpoint), roughness (global plane, local patch with unbiased RMS, sphere fit for lenses), edges (surface variation or normal jump). Each method is a name you can swap in `AnalysisConfig`.
- Validation against simulated truth: normal angle error, edge precision/recall (truth = part-label boundary), roughness vs input.
- The app's "Analyse surface" button shows the results and colours points by label, edge flag or normal error.
- Roughness is applied along the true surface normal. With the Sumita MLA (Ra 30 nm), lens Ra reads 29.96 nm against a 30 nm input.
- Edge threshold: surface variation 0.001 (default). 0.02 misses the 18 deg MLA rim.
- FAU fiber ends are flat disks (not rings), and fiber boundaries are excluded from the edge score (no height step).
- Known bias: `local_patch` reads about +9% (k=12), +5% (k=20), +2% (k=40) above input on flat noise, because the sqrt(k/(k-3)) correction does not account for noise-dependent neighbour selection. Use k=40 for a closer estimate.

## Not yet

- Reader for real SWIR DHM images from the lab (waiting for the images and the data format).
- Analysis of real images (background, noise, focus) and 3D reconstruction from them. See [operating-flow.md](operating-flow.md).
- Elmo motion layer (waiting for PLC and drive models).
- Normals from real point clouds, and the pose from the found waveguides (later steps).
- The MLA geometry is an assumption: a 1D row of spherical lens caps.

## 3D view

Run: `PYTHONPATH=src python -m fau_pic_sim.app` (opens http://127.0.0.1:8765).

- FAU: size of the Browave B1 array with 16 channels, 3.2 mm wide, 12 mm long, 2.5 mm high. Fibre axis 1000 um below the top (assumed: 1.0 mm lid on a 1.5 mm V-groove base). Gap to the PIC 17.64 um.
- FAU indices at 1310 nm: fibre core 1.452, cladding 1.4468, block glass 1.459 (assumed), glue 1.544 (EPO-TEK 302-3M-R, uncured, at 589 nm; not confirmed).
- Find cores: finds the PIC waveguides and the FAU fibres in 3D from simulated DHM images, one image per part (waveguide_fit.py: method; waveguide_find.py: image, comparison, sources). Tests in tests/test_waveguide.py and tests/test_fau_mode.py.
- DHM setup: lensless (default) or with a microscope lens ("DHM and focus layers"). With the lens: ideal coherent lens in air, pixel = camera pixel / magnification, finest detail = wavelength / NA, focus depth = wavelength / (2 NA^2), field of view = camera size x pixel. Choices: 10x NA 0.28 (default; with 3.45 um, 2448 x 2048 the DHM team's, from 638 nm; at 1310 nm assumptions) and 20x NA 0.40 (our assumption). A tilted part is calculated on 2 x 2 camera pixels.
- Only points are drawn. Dense: top layer, bottom layer, waveguides (PIC) and, less, lenses (MLA). Sparse: side faces and the clean bulk. Shares and total are settings under "Point cloud" (`sampling` in `params/default.json`).
- App axes, right-handed. X = up toward the DHM sensor for all. +Z on the PIC and +Z on the MLA both mean closer together: the PIC's own Z points to the MLA, the Z of MLA and FAU points to the PIC. Y runs along the row; the PIC's Y is opposite to the Y of MLA and FAU. The global axes, the DHM images and all exported files have the directions of the MLA. Number 1 of waveguides and lenses is at the lowest global Y. Moves are typed along the part's own axes. Yaw about X, pitch about Y, roll about Z. One setting, `FRAME` in `src/fau_pic_sim/axes.py`, can switch to one shared direction from the PIC to the MLA. The simulation code keeps its own model frame (x light, y row, z up). Origins: PIC = core centre of waveguide 1 at the facet, MLA = tip of lens 1.
- Every waveguide, lens and fibre core has a small blue +Z arrow (light blue on the PIC, dark blue on MLA and FAU). Click one: the six handles appear at that core, nothing moves. Drag a handle (or type numbers) to move the whole part; turns go around the selected core, and the panel numbers are that core's change. A click on empty space hides the handles. The arrows and handles have a real size, like the parts, and grow with zoom: +Z arrow 108 um long, move axes 1 mm, rings 0.65 mm radius. When you zoom out they keep a minimum size on screen: arrows 16 px, move axes 70 px. When the arrows are too close together to click, choose the core by its number in the list in the "Axes" panel. The PIC still needs Unlock.
- Each core has its own position error in X and Y (`core_error_um`, a guess of 0.5 um sd per part, fixed by the random seed, 0 = perfect). It is carried into the point clouds, the DHM images and the global positions. The part origin is core 1.
- Moving a part shows its original origin, a faint copy, a line, and the change on all six axes. Confirm (button or Enter) hides them; the numbers always count from the first original position. Undo: button or Ctrl+Z.
- Global axes ("Global" button, on by default): fixed X, Y, Z. The origin lies on the ground, 5 mm from the nearest part along each axis (the FAU counts too, also when hidden), so every part lies at positive X, Y and Z at its original position. Two main grid lines cross there, drawn in the Y and Z colours. It never moves with a part. The "Axes" panel shows the global position of each part's origin. Its place comes from the part sizes: a taller MLA changes the global X values, a longer PIC the global Z values. Exported files keep their origin at the PIC top, facet, row centre.
- View cube (top right): click a side, edge or corner, drag it to orbit, or use the 90 degree arrows. Top = X+ (up), Left = PIC side, Right = FAU side, Front = global Y-, Back = global Y+. Turns keep the zoom.
- Orbit centre, as in Fusion: the point under the pointer when Shift + middle button is pressed on a part, otherwise the middle of the box around the visible parts. Right-click a part to set a fixed centre, or to reset it. The cube always uses the middle of the parts.
- Ground grid: fixed level plane 5 mm below the lowest part at the original positions, not drawn from below, main lines every 1 mm, faint lines every 0.2 mm, fainter with distance, spacing fixed at every zoom.
- Perspective / Flat switch under the view cube. Perspective: far parts look smaller, and the scale bar holds at the origin of the selected part. Flat: same size at any distance.
- Focus layers: one layer = points in focus at one height. Thickness = depth of field, 2 lambda / NA^2.
- Alignment check (off by default): MLA pose relative to the PIC against the 1 dB limits with lenses, calculated from the part values (`src/fau_pic_sim/alignment.py`). With the default values: 1.44 um sideways, 22 um along the light, 0.24 deg pitch and yaw, 0.043 deg roll. With the MLA off, it checks the FAU pose against the 2 dB coarse case: gap 17.6 +/- 2.36 um, pitch 0.271 deg, yaw 0.139 deg, roll 0.082 deg. Sideways 9.2 um (X and Y together) is for first light only, not a 2 dB limit. Assumes a 9.2 um fibre spot at 1310 nm, glued, no lens array.
- DHM limits: parts are thin sheets in the model. At the assumed 2 mm MLA height real edges can shift by several um, and at exactly 2000 um the plate edge has almost no phase contrast.
