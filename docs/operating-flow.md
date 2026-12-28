# Operating flow

This page follows the code of version 1.30 from the settings to the result. File names refer to `src/fau_pic_sim/`.

## The app

The app runs a small web server on your own computer. The page in `web/index.html` shows the parts and sends each request to the server.

| Button or action | Request | Code | Result |
|---|---|---|---|
| Open the app, change a setting | `/api/generate` | `geometry.py` | 3D points of the PIC and the FAU |
| **DHM images** | `/api/dhm` | `dhm.py` | Simulated amplitude and phase images |
| **Find cores** | `/api/waveguides`, once for each part | `waveguide_find.py`, `waveguide_fit.py` | 3D positions of waveguides and fibres, and their errors |
| **Move part**: type a value, drag a handle, or choose a fibre or waveguide by its number | none, runs in the page | `web/index.html` | The part moves on six axes, around the chosen core |
| **Analyse surface** | `/api/analyze` | `analysis.py` | Surface normals, roughness and edges |
| **Alignment check** | `/api/alignment-check` | limits in `dhm.py` | Position compared with the coarse limits |

PIC is the photonic chip. FAU is the fibre array unit, the glass block that holds the fibres.

## Find cores

The app makes one simulated image of the PIC end and one of the FAU end, and searches each with its own method. The real machine will take only one image that shows both ends; the app does not search such an image yet.

```mermaid
flowchart TD
    A["Settings and part positions"] --> B["Simulate the light through each waveguide or fibre"]
    B --> C["Add the lens, the camera pixels and noise"]
    C --> D["Complex image: amplitude and phase"]
    D --> E["Measure the sideways drift and straighten the image"]
    E --> F["Take the median along the cores"]
    F --> P{"Which part?"}
    P -- PIC --> G["Search the focus: largest summed amplitude"]
    G --> H["Find the phase peaks: one per waveguide"]
    H --> I["Fit all waveguides together: position, height, phase, radius"]
    P -- FAU --> Q["Slide the calculated picture of one fibre over the image, at every focus height"]
    Q --> R["Keep the best matches: one per fibre"]
    R --> S["Fit all fibres together: position and height"]
    I --> J["Repeat the fit for each 64 µm of length"]
    S --> J
    J --> K["3D points of each waveguide or fibre"]
    K --> L["Compare with the true positions"]
    A -. "true positions, used only here" .-> L
    L --> M["Table of errors"]
```

The fibres need their own method. A fibre is 125 µm wide at a pitch of 127 µm, so the fibres fill the image and leave no empty background to measure from.

The search (the steps after the complex image) receives the image, the pixel size, the wavelength, the numerical aperture (NA), the focus range and the core pitch. For the fibres it also receives their size and the refractive indices of core, cladding and glue. It never sees the true positions. The code uses those only at the end, to calculate the errors.

## Limits of the method

- Each fibre is found as a whole, cladding and core together. The core is taken to be at the fibre centre.
- The fibre search uses the same light model as the simulated image, so its errors are optimistic. It has not been tried on real images.
- The refractive index of the glue is assumed (1.544). It changes the fibre image strongly.
- The V-grooves and the path of the light through the thick block are not modelled.
- The waveguide search has been tested for tilts up to about 1°. The app warns above 2°.
- It searches the focus 150 µm above and below the expected height.
- Height is measured from the focus plane of the camera, so a real machine must know where that plane is.
- Without a lens, the height is not usable on real data.

## Alignment check

```mermaid
flowchart TD
    A["Position of the FAU relative to the PIC"] --> B{"Every axis inside its coarse limit?"}
    B -- yes --> C["All inside the limits"]
    B -- no --> D["Shows which axis is too far"]
```

The check compares one axis at a time. Errors on several axes add up, so a position close to several limits loses more than 2 dB.

The limits for gap, pitch, yaw and roll each stand for 2 dB of loss. The sideways limit of 9.2 µm does not: at that distance the fibres only just receive light, about 17 dB below the best position.

## Project plan

The sections above describe steps 1 and 2, which work today. The other steps follow in this order:

```mermaid
flowchart TD
    A["1. Model the parts and simulate the DHM images"] --> B["2. Reconstruct in 3D from simulated images"]
    B --> C["3. Reconstruct in 3D from real SWIR DHM images"]
    C --> D["4. Design the mechanical and optical parts and the control"]
    D --> E
    subgraph T["In simulation and on the real system at the same time"]
        E["5. Plan the move"] --> F["6. Move the stage"]
        F --> G["7. Fine alignment"]
    end
```

## Step 3, not built yet: real SWIR DHM images

Today every image in the app is simulated. After the tests on simulated 3D points, real short-wave infrared (SWIR) images from the lab go through the reconstruction.

```mermaid
flowchart TD
    A["Real SWIR DHM image: amplitude and phase"] --> B["Read the file and check wavelength, pixel size and lens"]
    B --> C["Remove the background"]
    C --> D["Measure the noise"]
    D --> E["Find the focus and keep the parts that are in focus"]
    E --> F["Reconstruct the waveguides and fibres in 3D"]
    F --> G["Compare with the design values"]
    F --> H["Compare with a simulated image of the same parts"]
    G --> I["Accuracy on real images"]
    H --> J["Correct the simulation: noise, refractive indices"]
```

What we still need from the lab:

- the images and their file format,
- the wavelength, the lens (magnification and numerical aperture) and the camera pixel size,
- if possible, a background image without the part.

Two things make real images harder than simulated ones. The refractive index of the glue is not known, and it changes the fibre image strongly. The light path through the thick fibre block is also not in the simulation.

## Step 4, planned: design of the real system

This step covers what the real machine needs before anything can move:

- **Mechanical parts:** a holder that fixes the PIC, and a six-axis motion system that carries the FAU.
- **Optical parts:** the infrared light source, the microscope lens and the camera, and the light source and detector for the fine alignment.
- **Control:** software that reads the position sensors and the detector, and drives the motors.

The hardware is not final.

## Steps 5 to 7, planned: alignment in simulation and on the real system

Both run the same steps at the same time. In simulation, the app moves the model parts and calculates the light. On the real system, the motors move the FAU and the detector measures the light. Comparing the two after each step shows what to correct.

The microscope takes one image, at the start. After that, position sensors track the moves and the measured light guides the fine step.

```mermaid
flowchart TD
    A["Take one DHM image of the PIC end and the FAU end"] --> B["Find the waveguides and fibres in 3D"]
    B --> C["Calculate the correction on six axes"]
    C --> D["Move the FAU, in the model and on the real stage"]
    D --> E["Position sensors track the real move"]
    E --> F{"At the calculated position?"}
    F -- no --> D
    F -- yes --> G["Measure the light, and calculate it in the model"]
    G --> H{"More light after a small step?"}
    H -- yes --> I["Keep the step and try the next one"]
    I --> G
    H -- no --> J["Best position found"]
```

The single image has to serve the whole alignment, so an error in it stays until the fine step corrects it. Height is the weaker direction: in simulation, one image with the 10x lens gives it to about 1 to 3 µm, after allowing for the larger scatter seen on real images. How far the fine step can search is not calculated yet.
