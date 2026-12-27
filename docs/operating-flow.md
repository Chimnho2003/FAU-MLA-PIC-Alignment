# Operating flow

This page follows the code of version 1.21 from the settings to the result. File names refer to `src/fau_pic_sim/`.

## The app

The app runs a small web server on your own computer. The page in `web/index.html` shows the parts and sends each request to the server.

| Button or action | Request | Code | Result |
|---|---|---|---|
| Open the app, change a setting | `/api/generate` | `geometry.py` | 3D points of the three parts |
| **DHM images** | `/api/dhm` | `dhm.py` | Simulated amplitude and phase images |
| **Find waveguides** | `/api/waveguides` | `waveguide_find.py`, `waveguide_fit.py` | 3D positions and their errors |
| **Analyse surface** | `/api/analyze` | `analysis.py` | Surface normals, roughness and edges |
| **Alignment check** | `/api/alignment-check` | limits in `dhm.py` | Position compared with the 1 dB limits |

## Find waveguides

```mermaid
flowchart TD
    A["Settings and part positions"] --> B["Simulate the light through each waveguide core"]
    B --> C["Add the lens, the camera pixels and noise"]
    C --> D["Complex image: amplitude and phase"]
    D --> E["Measure the sideways drift and straighten the image"]
    E --> F["Take the median along the waveguides"]
    F --> G["Search the focus: largest summed amplitude"]
    G --> H["Find the phase peaks: one per waveguide"]
    H --> I["Fit all waveguides together: position, height, phase, radius"]
    I --> J["Repeat the fit for each 64 µm of length"]
    J --> K["3D points of each waveguide"]
    K --> L["Compare with the true positions"]
    A -. "true positions, used only here" .-> L
    L --> M["Table of errors"]
```

The search part (steps after the complex image) receives only the image, the pixel size, the wavelength, the numerical aperture (NA), the focus range and the core pitch. It never sees the true positions. The code uses those only at the end, to calculate the errors.

## Limits of the method

- It has been tested for tilts up to about 1°. The app warns above 2°.
- It searches the focus 150 µm above and below the expected height.
- Height is measured from the focus plane of the camera, so a real machine must know where that plane is.
- Without a lens, the height is not usable on real data.

## Alignment check

```mermaid
flowchart TD
    A["Position of the MLA relative to the PIC"] --> B{"Every axis inside its 1 dB limit?"}
    B -- yes --> C["All inside the limits"]
    B -- no --> D["Shows which axis is too far"]
```

The check compares one axis at a time. Errors on several axes add up, so a position close to several limits can lose more than 1 dB.
