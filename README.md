# Fibre-to-chip alignment simulator (FAU to PIC)

This project develops software to align optical fibres with a photonic chip automatically. The software will take one image with an infrared holographic microscope, work out where the parts are, and then move them into place on six axes. Today it does this in simulation: it models the parts, simulates the microscope images, and finds the chip's waveguides and the fibres in 3D from the simulated images. The next step is to do the same with real microscope images. After that come the design of the real system and the alignment itself, in simulation and on the real system at the same time.

![The fibre block moves up to the chip edge while the alignment check changes from too far to OK](docs/images/demo.gif)

*The fibre block starts 1.5 mm away from the chip, 300 µm to the side and turned by 5°. As it moves in, the alignment check on the right changes to "All inside the limits". Here the position is typed in; moving the parts automatically is a later step.*

| How it works | Code | Values and sources | Windows app |
|---|---|---|---|
| [Operating flow](docs/operating-flow.md) · [Technical notes](docs/technical-notes.md) | [src/fau_pic_sim](src/fau_pic_sim) | [default.json](params/default.json) | [PML-CPO-Setup.exe](https://github.com/Chimnho2003/FAU-MLA-PIC-Alignment-in-CPO/releases/download/desktop-latest/PML-CPO-Setup.exe) |

## Why alignment is hard

Co-packaged optics (CPO) places optical connections next to the processor or switch chip, so data travels as light over most of its path. That light must pass between waveguides about 6 µm wide and optical fibres. A small error in position or angle loses much of it.

Two parts must line up, edge to edge:

| Part | Full name | Role |
|---|---|---|
| **PIC** | Photonic integrated circuit | The chip. Its waveguides carry the light to the chip edge. |
| **FAU** | Fibre array unit | A glass block that holds the optical fibres in a row. |

![3D point model of a photonic chip with 16 waveguides facing a fibre block with 16 fibre cores](docs/images/parts-3d.png)

*The two parts as the app shows them, drawn as 3D points at true scale. The app builds both in the same way: top surface, bottom surface and light-carrying cores. The chip is 5 mm long and the fibre block 12 mm.*

Alignment happens in two steps. The coarse step must bring the fibres close enough to see light through the waveguides. The fine step then maximises that light. The app now checks the coarse step, with these calculated limits:

| Direction | Coarse limit | What the limit means |
|---|---|---|
| Gap between chip and fibres | 17.6 ± 2.36 µm | 2 dB loss (about 37 % of the light) |
| Pitch | 0.271° | 2 dB loss |
| Yaw | 0.139° | 2 dB loss |
| Roll, over 16 channels | 0.082° | 2 dB loss |
| Sideways and up or down | 9.2 µm | First light only: 9.2 µm alone loses about 17 dB |

The sideways direction is the hardest. By our calculation, two equal 9.2 µm light spots already lose 1 dB when they are 2.2 µm apart, so the fine step has to correct what the coarse step leaves.

These limits assume a standard single-mode fibre with a 9.2 µm light spot, glued to the chip edge. Each one applies to a single axis with all others perfect. The model chip has an assumed 6 µm spot, so its real loss would be larger. We have not measured the limits yet.

## Project plan

The project moves in one line, from simulation to the real machine. Each step builds on the one before.

![Seven steps in one line: model and simulate, reconstruct simulated images, reconstruct real SWIR DHM images, design the real system, plan the move, move the stage, fine alignment](docs/images/workflow.svg)

| Step | What we do | Status |
|---|---|---|
| **1. Model and simulate** | Build 3D point clouds of the parts and simulate the DHM images. | Works today |
| **2. Reconstruct simulated images** | Find the waveguides and fibres in 3D from the simulated images, to test the method. | Works today, one image per part |
| **3. Reconstruct real images** | Analyse real SWIR DHM images and find the waveguides and fibres in 3D. | Next, waiting for images from the lab |
| **4. Design the real system** | Design the mechanical and optical parts and the control of the motion system. | Planned |
| **5. Plan the move** | Calculate the six-axis correction from the 3D positions. | Planned |
| **6. Move the stage** | Move the fibre block to the chip while position sensors track each move. | Planned |
| **7. Fine alignment** | Move in small steps until the most light comes through. | Planned |

We will do steps 5, 6 and 7 in simulation and on the real system at the same time. The simulation shows what each move should do, and the real system shows what it did. The difference tells us what to correct.

SWIR DHM stands for short-wave infrared digital holographic microscopy, explained below. The work starts with the fibre block facing the chip directly. Microlens arrays (MLA) between the two come later.

## How the alignment will work

![Side view: infrared light passes up through the chip edge, the gap and the fibre block into a camera, while the fibre block moves on six axes](docs/images/concept.svg)

A digital holographic microscope (DHM) looks at the gap between the parts from above, and its light passes through them from below (transmission). It uses short-wave infrared (SWIR) light with a wavelength of 1310 nm. It records phase as well as brightness. Phase shows how much the glass delays the light, so it reveals waveguides that are almost invisible in a normal image.

The plan uses the microscope only once:

1. **One image at the start.** It gives the 3D positions of the waveguides and the fibres, and from them the first correction.
2. **Move the fibre block.** The chip stays fixed. The block moves in X, Y, Z, pitch, yaw and roll, and position sensors track the move. The microscope takes no second image.
3. **Fine alignment.** Light runs through the fibres and the chip to a detector. The block moves in small steps until the detector reads the most light.

The hardware is not final, and this layout is our current assumption.

## Next step: real images

Simulation shows whether the method can work. Only real SWIR DHM images can show whether it does. Step 3 of the plan therefore has four parts:

1. **Read** the recorded amplitude and phase.
2. **Analyse** the image: remove the background, measure the noise and find the height at which the waveguides and fibres are in focus.
3. **Reconstruct** the waveguides and fibres in 3D, starting from the method that the app uses on simulated images.
4. **Check** the result against the design values and against a simulated image of the same parts. The differences show what the simulation must correct, for example the noise or the refractive index of the glue.

None of this is in the app yet. We are waiting for the first SWIR images from the lab, and their file format is not confirmed. In a first trial outside the app, the waveguide method worked on real DHM images of a glass sample, with the larger scatter described below. We have not tried it on SWIR images.

## What works today

**1. Simulate the microscope images.** The app calculates the amplitude and phase images that the microscope would record. You can choose the lens, the noise and the position of each part.

![Simulated amplitude and phase images of the chip edge, the gap and the fibre block](docs/images/dhm-simulated.png)

*Simulated view with a 10x lens. The waveguides hardly appear in the amplitude image but stand out in the phase image. The fibres show as stripes: phase repeats after each full wavelength of delay, and the round fibre and the glue around it differ by several wavelengths.*

**2. Find the waveguides and fibres in 3D.** For this search the app simulates two images, one of the chip end and one of the fibre block end. Doing it from a single image that shows both, as planned, is not built yet. It fits a model to each waveguide and each fibre, and returns their positions and heights. The [operating flow](docs/operating-flow.md) shows each step.

![Found positions on top of the true positions for chip and fibre block, with a table of errors](docs/images/waveguides-found.png)

*The app found all 6 waveguides and all 6 fibres in the camera view. The typical error was 0.004 µm sideways and 0.25 µm in height for the waveguides, and 0.003 µm and 0.14 µm for the fibres.*

> [!IMPORTANT]
> These errors come from an ideal simulation: the same kind of model makes the image and reads it. On real images of a glass sample, the scatter of the waveguide positions was about 12 times larger than a simulation like this predicts. The fibre search has not been tried on real images.

The fibre result also rests on three assumptions:

- **Glue:** its refractive index at 1310 nm is not published. The app uses 1.544, the value of an uncured fibre-array epoxy in visible light. This value changes the image strongly.
- **Fibre core:** the app finds each fibre as a whole and takes the core to be at its centre.
- **Fibre height:** the datasheet does not say how high the fibres sit in the block. The app assumes 1.0 mm below the top.

**3. Move the parts and check the result.** You can move each part on six axes in the 3D view. Click the blue arrow of a waveguide or fibre, or choose its number from the list under **Move part**, and the part turns around that core. The alignment check compares its position with the coarse limits above.

## Try it

**On Windows:** download [PML-CPO-Setup.exe](https://github.com/Chimnho2003/FAU-MLA-PIC-Alignment-in-CPO/releases/download/desktop-latest/PML-CPO-Setup.exe) and run it. The app then updates itself from this repository.

**From source**, with Python 3:

```bash
git clone https://github.com/Chimnho2003/FAU-MLA-PIC-Alignment-in-CPO.git
cd FAU-MLA-PIC-Alignment-in-CPO
pip install -r requirements.txt
python launcher.py
```

The viewer opens in your browser. To repeat the result above, open **DHM and focus layers**, set **DHM setup** to "with lens 10x, NA 0.28", and click **Find cores**.

## What comes next

1. **Finish the reconstruction in simulation:** find the waveguides and the fibres in one single image.
2. **Use real images:** read and analyse real SWIR DHM images, reconstruct the parts in 3D, and compare them with the simulation.
3. **Design the real system:** the mechanical and optical parts, the position sensors and the motor control.
4. **Align in simulation and on the real system together:** plan the move, move the stage, then fine-tune with the light measured through the waveguides. Microlens arrays follow later.

## Where the values come from

Each input in [`params/default.json`](params/default.json) has a unit, a source and a tag that says how reliable it is, for example sourced, assumed or guess. The main sources are:

- **Chip:** Huang et al. (2023), [Robust Edge Coupling Probe Applied in Wafer-Level Optical Testing](https://doi.org/10.1109/ECTC51909.2023.00300). Waveguide size, depth and pitch.
- **Fibre block:** Browave, [fibre array datasheet B1](https://www.browave.com/uploads/images/Datasheet%20B1_FA%20%20Rev%20B.pdf). Size of the 16-channel block.
- **Fibre:** Corning, [SMF-28e+ product information](https://www.corning.com/media/worldwide/coc/documents/Fiber/product-information-sheets/PI-1463-AEN.pdf). Core, cladding and light spot size.
- **Glue:** Epoxy Technology, [EPO-TEK 302-3M-R](https://meridianadhesives.com/products/epo-tek-302-3m-r/). Refractive index before curing.
- **Glass of the block:** SCHOTT, [BOROFLOAT 33](https://www.schott.com/en-gb/products/borofloat/technical-details). Refractive index, extended to 1310 nm by us.
- **Focus method:** Dubois et al. (2006), [Focus plane detection criteria in digital holography microscopy by amplitude analysis](https://doi.org/10.1364/OE.14.005895).

Where no source gives a value, we made an assumption, and the app marks it.

## Tools used

| Area | Tools |
|---|---|
| Simulation and analysis | Python, NumPy, SciPy |
| Images | Pillow |
| 3D view | HTML, JavaScript and Canvas, without a 3D library |
| Point cloud files | PLY and CSV |

## Repository structure

```text
src/fau_pic_sim/   simulation, waveguide and fibre finder, surface analysis, local web server
web/               the page with the 3D view
params/            all input values with their sources, and chip presets
tests/             automatic tests
scripts/           an earlier study of how well a part's position can be read back
docs/              operating flow, technical notes, figures
launcher.py        starts the app and keeps it up to date
CHANGELOG.md       what changed in each version
```
