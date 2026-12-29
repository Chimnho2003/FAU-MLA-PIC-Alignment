# Fibre-to-chip alignment simulator (FAU and MLA to PIC)

This project develops software to align optical fibres with a photonic chip automatically. The software will take one image with an infrared holographic microscope, work out where the parts are, and then move them into place on six axes. Today it does this in simulation: it models the parts, simulates the microscope images, and finds the chip's waveguides and the fibres in 3D from the simulated images. The next step is to do the same with real microscope images. The coarse and the fine alignment follow over the three years of the project.

![First the microlens array moves up to the chip while the alignment check changes from too far to OK, then the fibre block follows](docs/images/demo.gif)

*The microlens array (MLA) starts 1.5 mm away from its place, 300 µm to the side and turned by 5°. As it moves in, the alignment check on the right changes to "All inside the limits". Then the fibre block follows. Here the positions are typed in; moving the parts automatically is a later step.*

| How it works | Code | Values and sources | Windows app |
|---|---|---|---|
| [Operating flow](docs/operating-flow.md) · [Technical notes](docs/technical-notes.md) | [src/fau_pic_sim](src/fau_pic_sim) | [default.json](params/default.json) | [PML-CPO-Setup.exe](https://github.com/Chimnho2003/FAU-MLA-PIC-Alignment-in-CPO/releases/download/desktop-latest/PML-CPO-Setup.exe) |

## Why alignment is hard

Co-packaged optics (CPO) places optical connections next to the processor or switch chip, so data travels as light over most of its path. That light must pass between waveguides about 6 µm wide and optical fibres. A small error in position or angle loses much of it.

Three parts must line up:

| Part | Full name | Role |
|---|---|---|
| **PIC** | Photonic integrated circuit | The chip. Its waveguides carry the light to the chip edge. |
| **MLA** | Microlens array | A row of tiny lenses that guides the light between the chip and the fibres. |
| **FAU** | Fibre array unit | A glass block that holds the optical fibres in a row. It is part of the connector. |

![3D point model of a photonic chip with 16 waveguides, two microlens arrays and a fibre block with 16 fibre cores](docs/images/parts-3d.png)

*The parts as the app shows them, drawn as 3D points at true scale. The first MLA belongs to the chip side. A second MLA sits in front of the fibres and moves with them. The chip is 5 mm long and the fibre block 12 mm.*

Alignment happens in two steps. The coarse step brings the MLA to its place in front of the chip. The fine step then moves the connector until the most light comes through. The app now checks the position of the MLA, with these calculated limits:

| Direction | Limit for 1 dB loss (about 20 % of the light) |
|---|---|
| Sideways and up or down | 1.44 µm |
| Along the light | 22 µm |
| Pitch and yaw | 0.24° |
| Roll, over 16 channels | 0.043° |

These limits assume a 6 µm light spot at the chip and two equal, ideal lenses with a focal length of 350 µm. Each one applies to a single axis with all others perfect. We have not measured the limits yet, and we have not calculated limits for the connector.

## Project plan

The project runs for three years.

![Three-year plan. Year 1: preliminary data and simulated 3D reconstruction, waveguide directions and motion planning, first moves of the microlens array. Year 2: coarse alignment and gluing of the microlens array, fine alignment and gluing of the connector. Year 3: heat test and faster coarse alignment, faster fine alignment and curing](docs/images/workflow.svg)

**Year 1: prepare**

- **1a.** Collect preliminary data and simulate the 3D reconstruction.
- **1b.** Estimate the directions of the waveguides and plan the motion.
- **1c.** Test the first moves of the microlens array (MLA) on the stage and measure its angle.

**Year 2: align and glue**

- **2a.** Validate the coarse alignment of the MLA and fix it with UV glue.
- **2b.** Develop the fine alignment of the connector, glue it, and show the full alignment.

**Year 3: make it stable and fast**

- **3a.** Test the glued device under heat and speed up the coarse alignment.
- **3b.** Speed up the fine alignment and the UV curing.

Today the app covers the simulated 3D reconstruction in 1a. The other items are planned.

## How the alignment will work

![Side view: infrared light passes up through the chip edge and the microlens array into a camera. The microlens array and then the connector move on six axes](docs/images/concept.svg)

A digital holographic microscope (DHM) looks at the chip edge and the MLA from above, and its light passes through them from below (transmission). It uses short-wave infrared (SWIR) light with a wavelength of 1310 nm. It records phase as well as brightness. Phase shows how much the glass delays the light, so it reveals waveguides that are almost invisible in a normal image.

The chip stays fixed. The other two parts follow one after the other:

1. **Coarse alignment of the MLA.** The microscope takes one image. It gives the 3D positions of the waveguides and the lenses, and from them the correction on six axes. An auto collimator measures the angle of the MLA. UV glue then fixes it.
2. **Fine alignment of the connector.** Light runs through the fibres, the lenses and the chip to a detector. The connector moves in small steps until the detector reads the most light. UV glue then fixes it.

The hardware is not final, and this layout is our current assumption.

## Next step: real images

Simulation shows whether the method can work. Only real SWIR DHM images can show whether it does. The work on real images has four parts:

1. **Read** the recorded amplitude and phase.
2. **Analyse** the image: remove the background, measure the noise and find the height at which the waveguides and fibres are in focus.
3. **Reconstruct** the waveguides and fibres in 3D, starting from the method that the app uses on simulated images.
4. **Check** the result against the design values and against a simulated image of the same parts. The differences show what the simulation must correct, for example the noise or the refractive index of the glue.

None of this is in the app yet. We are waiting for the first SWIR images from the lab, and their file format is not confirmed. In a first trial outside the app, the waveguide method worked on real DHM images of a glass sample, with the larger scatter described below. We have not tried it on SWIR images.

## What works today

**1. Simulate the microscope images.** The app calculates the amplitude and phase images that the microscope would record. You can choose the lens, the noise and the position of each part.

![Simulated amplitude and phase images of the chip edge, the air gap and the lenses of the microlens array](docs/images/dhm-simulated.png)

*Simulated view of the chip edge and the first MLA with a 10x lens. The waveguides hardly appear in the amplitude image but stand out in the phase image. Grey areas at the lenses are too steep to resolve. The second MLA and the fibre block are not in this image.*

**2. Find the waveguides and fibres in 3D.** For this search the app simulates two images, one of the chip end and one of the fibre block end. Finding the lenses of the MLA, which the plan needs, is not built yet. It fits a model to each waveguide and each fibre, and returns their positions and heights. The [operating flow](docs/operating-flow.md) shows each step.

![Found positions on top of the true positions for chip and fibre block, with the two microlens arrays between them and a table of errors](docs/images/waveguides-found.png)

*The app found all 6 waveguides and all 6 fibres in the camera view. The typical error was 0.004 µm sideways and 0.25 µm in height for the waveguides, and 0.003 µm and 0.14 µm for the fibres.*

> [!IMPORTANT]
> These errors come from an ideal simulation: the same kind of model makes the image and reads it. On real images of a glass sample, the scatter of the waveguide positions was about 12 times larger than a simulation like this predicts. The fibre search has not been tried on real images.

The fibre result also rests on three assumptions:

- **Glue:** its refractive index at 1310 nm is not published. The app uses 1.544, the value of an uncured fibre-array epoxy in visible light. This value changes the image strongly.
- **Fibre core:** the app finds each fibre as a whole and takes the core to be at its centre.
- **Fibre height:** the datasheet does not say how high the fibres sit in the block. The app assumes 1.0 mm below the top.

**3. Move the parts and check the result.** You can move each part on six axes in the 3D view. Click the blue arrow of a waveguide or fibre, or choose its number from the list under **Move part**, and the part turns around that core. The second MLA moves with the fibre block. The alignment check compares the position of the first MLA with the limits above.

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

## Where the values come from

Each input in [`params/default.json`](params/default.json) has a unit, a source and a tag that says how reliable it is, for example sourced, assumed or guess. The main sources are:

- **Chip:** Huang et al. (2023), [Robust Edge Coupling Probe Applied in Wafer-Level Optical Testing](https://doi.org/10.1109/ECTC51909.2023.00300). Waveguide size, depth and pitch.
- **Microlens array:** Sumita, [microlens array catalogue](https://www.sumita-opt.co.jp/download_files/en/product/202611_microlens_array.pdf). Lens pitch, diameter and focal length at 1550 nm. The distances between the parts are our assumptions.
- **Fibre block:** Browave, [fibre array datasheet B1](https://www.browave.com/uploads/images/Datasheet%20B1_FA%20%20Rev%20B.pdf). Size of the 16-channel block.
- **Fibre:** Corning, [SMF-28e+ product information](https://www.corning.com/media/worldwide/coc/documents/Fiber/product-information-sheets/PI-1463-AEN.pdf). Core, cladding and light spot size.
- **Glue:** Epoxy Technology, [EPO-TEK 302-3M-R](https://meridianadhesives.com/products/epo-tek-302-3m-r/). Refractive index before curing.
- **Glass of the block:** SCHOTT, [BOROFLOAT 33](https://www.schott.com/en-gb/products/borofloat/technical-details). Refractive index, extended to 1310 nm by us.
- **Focus method:** Dubois et al. (2006), [Focus plane detection criteria in digital holography microscopy by amplitude analysis](https://doi.org/10.1364/OE.14.005895).

Where no source gives a value, we made an assumption, and the app marks it.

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
