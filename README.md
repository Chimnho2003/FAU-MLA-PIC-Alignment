# Fibre-to-chip alignment simulator (FAU/MLA to PIC)

This project develops software to align optical fibres with a photonic chip automatically. The software will measure where the parts are with an infrared holographic microscope, then move them into place on six axes. Today it does this in simulation: it models the parts, simulates the microscope images, and finds the chip's waveguides in 3D from one image.

![The lens array moves back into line with the chip while the alignment check changes from too far to OK](docs/images/demo.gif)

*The lens array starts 400 µm to the side and turned by 6°. As it moves back, the alignment check on the right changes to "All inside the limits". Here the position is typed in; moving the parts automatically is a later step.*

| How it works | Code | Values and sources | Windows app |
|---|---|---|---|
| [Operating flow](docs/operating-flow.md) · [Technical notes](docs/technical-notes.md) | [src/fau_pic_sim](src/fau_pic_sim) | [default.json](params/default.json) | [PML-CPO-Setup.exe](https://github.com/Chimnho2003/FAU-MLA-PIC-Alignment/releases/download/desktop-latest/PML-CPO-Setup.exe) |

## Why alignment is hard

Co-packaged optics (CPO) places optical connections next to the processor or switch chip, so data travels as light over most of its path. That light must pass between waveguides about 6 µm wide and optical fibres. A small error in position or angle loses much of it.

Three parts must line up:

| Part | Full name | Role |
|---|---|---|
| **PIC** | Photonic integrated circuit | The chip. Its waveguides carry the light to the chip edge. |
| **MLA** | Microlens array | A row of tiny lenses that collects the light from each waveguide. |
| **FAU** | Fibre array unit | A block that holds the optical fibres in a row. |

![3D point model of a photonic chip with 16 waveguides, a microlens array and a fibre array](docs/images/parts-3d.png)

*The three parts as the app shows them, drawn as 3D points at true scale. The small arrows show the direction of each waveguide, lens and fibre.*

We calculated how far the MLA can move from its ideal position before 1 dB of light (about 20 %) is lost:

| Direction | Limit for 1 dB loss |
|---|---|
| Sideways and up or down | 1.44 µm |
| Along the light | 22 µm |
| Pitch and yaw | 0.24° |
| Roll, over 16 channels | 0.043° |

These limits assume a 6 µm light spot and two equal, ideal lenses. Each one applies to a single axis with all others perfect. We have not measured them yet.

## How it will work

![Side view: infrared light passes up through the gap between chip and lenses into a camera, while the fibre side moves on six axes](docs/images/concept.svg)

A digital holographic microscope (DHM) looks at the gap between the parts from above. It uses short-wave infrared (SWIR) light with a wavelength of 1310 nm. It records phase as well as brightness. Phase shows how much the glass delays the light, so it reveals waveguides that are almost invisible in a normal image.

The chip stays fixed. The lens and fibre side moves in X, Y, Z, pitch, yaw and roll. The hardware is not final, and this layout is our current assumption.

![Six steps: model the parts, simulate DHM and find waveguides work today; plan the move, move the stage and fine alignment are planned](docs/images/workflow.svg)

## What works today

**1. Simulate the microscope images.** The app calculates the amplitude and phase images that the microscope would record. You can choose the lens, the noise and the position of each part.

![Simulated amplitude and phase images of the chip edge and the lens array](docs/images/dhm-simulated.png)

*Simulated view with a 10x lens. The waveguides hardly appear in the amplitude image but stand out in the phase image. Grey areas at the lens rims are too steep to resolve.*

**2. Find the waveguides in 3D.** The app searches the simulated image for waveguides, fits a model to each one, and returns its position and height. The [operating flow](docs/operating-flow.md) shows each step.

![Found waveguide positions on top of the true positions, with a table of errors](docs/images/waveguides-found.png)

*The app found all 6 waveguides in the camera view. The typical error was 0.004 µm sideways and 0.25 µm in height.*

> [!IMPORTANT]
> These errors come from an ideal simulation. On real images of a glass sample, the scatter was about 12 times larger than a simulation like this predicts.

**3. Move the parts and check the result.** You can move each part on six axes in the 3D view. The alignment check compares its position with the 1 dB limits above.

## Try it

**On Windows:** download [PML-CPO-Setup.exe](https://github.com/Chimnho2003/FAU-MLA-PIC-Alignment/releases/download/desktop-latest/PML-CPO-Setup.exe) and run it. The app then updates itself from this repository.

**From source**, with Python 3:

```bash
git clone https://github.com/Chimnho2003/FAU-MLA-PIC-Alignment.git
cd FAU-MLA-PIC-Alignment
pip install -r requirements.txt
python launcher.py
```

The viewer opens in your browser. To repeat the result above, open **DHM and focus layers**, set **DHM setup** to "with lens 10x, NA 0.28", and click **Find waveguides**.

## What comes next

- Read real SWIR DHM images from the lab.
- Calculate the six-axis correction from the 3D points.
- Add the second lens array on the fibre side.
- Connect the motor drives.
- Fine-tune the position with the light power measured through the waveguides.

## Where the values come from

Each input in [`params/default.json`](params/default.json) has a unit, a source and a tag that says whether it is sourced or a guess. The main sources are:

- **Chip:** Huang et al. (2023), [Robust Edge Coupling Probe Applied in Wafer-Level Optical Testing](https://doi.org/10.1109/ECTC51909.2023.00300). Waveguide size, depth and pitch.
- **Lenses:** Sumita Optical Glass, [microlens array catalogue](https://www.sumita-opt.co.jp/download_files/en/product/202611_microlens_array.pdf). Lens size, pitch and focal length.
- **Focus method:** Dubois et al. (2006), [Focus plane detection criteria in digital holography microscopy by amplitude analysis](https://doi.org/10.1364/OE.14.005895).

The chip and lens dimensions that no source gives are assumptions, and the app marks them as such.

## Tools used

| Area | Tools |
|---|---|
| Simulation and analysis | Python, NumPy, SciPy |
| Images | Pillow |
| 3D view | HTML, JavaScript and Canvas, without a 3D library |
| Point cloud files | PLY and CSV |

## Repository structure

```text
src/fau_pic_sim/   simulation, waveguide finder, surface analysis, local web server
web/               the page with the 3D view
params/            all input values with their sources, and chip presets
tests/             automatic tests
scripts/           a study of how well the MLA position can be read back
docs/              operating flow, technical notes, figures
launcher.py        starts the app and keeps it up to date
CHANGELOG.md       what changed in each version
```
