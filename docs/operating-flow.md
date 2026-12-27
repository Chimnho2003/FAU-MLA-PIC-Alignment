# Operating flow

This page follows the code of version 1.22 from the settings to the result. File names refer to `src/fau_pic_sim/`.

## The app

The app runs a small web server on your own computer. The page in `web/index.html` shows the parts and sends each request to the server.

| Button or action | Request | Code | Result |
|---|---|---|---|
| Open the app, change a setting | `/api/generate` | `geometry.py` | 3D points of the PIC and the FAU |
| **DHM images** | `/api/dhm` | `dhm.py` | Simulated amplitude and phase images |
| **Find cores** | `/api/waveguides`, once for each part | `waveguide_find.py`, `waveguide_fit.py` | 3D positions of waveguides and fibres, and their errors |
| **Analyse surface** | `/api/analyze` | `analysis.py` | Surface normals, roughness and edges |
| **Alignment check** | `/api/alignment-check` | limits in `dhm.py` | Position compared with the coarse limits |

PIC is the photonic chip. FAU is the fibre array unit, the glass block that holds the fibres.

## Find cores

The app makes one simulated image of the PIC end and one of the FAU end, and searches each with its own method.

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
