# PML CPO: what changed in each version

Newest on top. Times are Taipei time (when the version was saved to GitHub).

## v1.39 (2027-01-02 16:30 Taipei)

- New button "Find MLA in 3D" in step 4. From one DHM image it finds the first lens array on all six axes, with the
  uncertainty, PASS or FAIL against the limits, and the move that would be needed. The app does not move the MLA yet.
- It works on a simulated example (the MLA where you moved it in the app, shown next to the true values) or on a
  Matlab image file with amplitude, phase, pixel size and wavelength.
- Glass index and thickness of the lens array are marked as assumed until you tick that they are measured.
- All results are from simulation: there is no real image of a lens array yet.

## v1.38 (2027-01-02 13:07 Taipei)

- The alignment limits now follow your part values: light spot at the PIC, lens focal length, channel count, channel
  pitch and wavelength. The app shows which values it used. With the default values the limits are the same as before.
- New setting: "Light spot at the facet (um)" in the PIC values (assumed 6 um).
- The alignment check is now calculated by the program, not by the screen. "Enlarge small features" no longer changes
  its numbers.
- The FAU step no longer gets a tick just because you pressed Confirm. The FAU has no limits behind the MLAs yet.
- "Find cores" no longer reports cores when the image holds only noise or the part is out of view.
- A value that cannot work (for example wavelength 0 or an empty box) is now refused with a plain message.
- Tests run automatically on GitHub for every change.

## v1.37 (2026-12-30 19:35 Taipei)

- The GitHub page no longer names an auto collimator. The SWIR DHM image gives the position of the MLA on all six axes.
- The app works as in v1.36.

## v1.36 (2026-12-30 17:35 Taipei)

- New screen. Alignment steps on the left, the 3D view in the middle, all six axes on the right, events and warnings
  at the bottom.
- The axis table shows each limit and says OK, NEAR (from 80 % of the limit) or OUT. Only the MLA has limits.
- "Record run" saves a run and "Replay" plays it again. Replay does not change your part values.
- "Start over" puts the parts back and resets the steps. Part values stay.
- Settings and mouse help open with a button. Panels can be hidden and resized ("Panels" at the top).
- "DHM images" and "Find cores" are now in steps 2 and 3. The simulation and its numbers are unchanged.

## v1.35 (2026-12-29 20:38 Taipei)

- The GitHub page shows the MLA again: new pictures, a new moving picture and new text for PIC, MLA and FAU.
- The page describes the MLA first and the connector second, both fixed with UV glue. The app works as in v1.34.

## v1.34 (2026-12-29 20:30 Taipei)

- The MLA is back. The app shows the PIC, the MLA and the FAU together, with a second MLA on the FAU side.
- You can move the MLA on its own, then the FAU. The second MLA moves with the FAU.
- The MLA values can be changed in the app, including the gap between the two MLAs and which way the second MLA's
  lenses face. Both are assumed.
- "Alignment check" compares the MLA with the PIC (1 dB). The FAU has no limits of its own yet.
- "DHM images" shows the PIC and the first MLA. "Find cores" finds the PIC waveguides and the FAU fibres.

## v1.33 (2026-12-29 14:31 Taipei)

- The project plan on the GitHub page now covers three years with seven items, 1a to 3b, and has a new picture.
- The list "What comes next" is gone, because the plan replaces it. The app works as in v1.32.

## v1.32 (2026-12-28 20:45 Taipei)

- The plan picture on the GitHub page has no purple box any more. "on simulation and real system" now stands
  below "Coarse alignment" and "Fine alignment".
- The source notes of the values are worded more clearly. All values and results stay the same.

## v1.31 (2026-12-28 20:34 Taipei)

- The plan on the GitHub page now has four steps in one line: model and reconstruct simulated images,
  reconstruct real SWIR DHM images, coarse alignment, fine alignment.
- Coarse alignment covers planning the move, simulating it and designing the real system. The app works as in v1.30.

## v1.30 (2026-12-28 20:26 Taipei)

- The plan on the GitHub page now has seven steps in one line. Plan the move, Move the stage and Fine alignment are back.
- These last three steps are planned in simulation and on the real system at the same time. The app works as in v1.29.

## v1.29 (2026-12-28 20:23 Taipei)

- The plan on the GitHub page is now one straight line of four steps: simulate, reconstruct from real SWIR DHM images,
  design the mechanical and optical parts and the control, align on the real motion system.
- The workflow picture shows this line instead of two parallel paths. The app works as in v1.28.
- The links on the page use the new repository name, FAU-MLA-PIC-Alignment-in-CPO.

## v1.28 (2026-12-28 18:29 Taipei)

- The plan on the GitHub page now includes real SWIR DHM images: read them, analyse them, reconstruct the waveguides and
  fibres in 3D, and compare with the simulation. This is planned, not built.
- The workflow picture shows both paths, simulated and real images. The app works as in v1.27.

## v1.27 (2026-12-28 17:53 Taipei)

- Two pictures on the GitHub page (3D view and side view) no longer show the gap value. The app works as in v1.26.

## v1.26 (2026-12-27 21:01 Taipei)

- The GitHub page now shows the plan: one DHM image at the start, then position sensors, then the measured light.
- It shows the two stages: FAU to PIC now, the lens arrays later.
- New pictures and a new moving picture with the larger arrows and the fibre list of v1.24 and v1.25.
- The app works as in v1.25.

## v1.25 (2026-12-27 17:45 Taipei)

- The blue arrows stay big enough to click when you zoom out.
- New list under "Move part": choose a fibre or waveguide by its number. Use it when the arrows are too close together.

## v1.24 (2026-12-27 14:55 Taipei)

- The six move handles no longer become tiny when you zoom out: they keep a minimum size on screen.
- Removed MLA wording and files you could still see while the MLA is hidden (DHM image caption, saved data text,
  command line files, one setting).

## v1.23 (2026-12-27 14:37 Taipei)

- The GitHub page, its pictures, the moving picture and the docs pages now show the FAU facing the PIC, without the MLA.
- The page says what is assumed for the FAU: the glue index, the core at the fibre centre, and the fibre height in the block.
- The app works as in v1.22.

## v1.22 (2026-12-27 14:10 Taipei)

- The MLA is hidden. The app now shows the FAU facing the PIC. The MLA part of the program is kept and can come back.
- The FAU has the size of the Browave B1 array (16 channels): 3.2 mm wide, 12 mm long, 2.5 mm high.
- The FAU's 3D points are made like the PIC's: top, bottom and fibre cores.
- "DHM images" shows the FAU fibres, and "Find cores" finds the fibres on both the PIC and the FAU. The glass, glue and
  fibre have their own refractive index (the glue value is not confirmed).
- "Alignment check" uses the 2 dB coarse case of the Coupling Loss and Handoff deck, slide 14. The sideways row
  (9.2 um) is only for seeing first light, not a 2 dB limit.
- The gap between FAU and PIC is 17.64 um.

## v1.21 (2026-12-27 12:45 Taipei)

- The README now starts with a short moving picture of the app, and has links, tools and the folder structure.
- New page docs/operating-flow.md: how the app works, step by step. The app works as in v1.20.

## v1.20 (2026-12-27 11:35 Taipei)

- The GitHub page has a new README with figures that explain the project. The app works as in v1.19.
- The old README text is now in docs/technical-notes.md.

## v1.19 (2026-12-25 10:35 Taipei)

- Fixed: "DHM images" with the 20x lens failed since v1.17 (the wider gap moved the PIC out of the camera view).
- With 20x, "DHM images" now shows the PIC end with its waveguides. The lenses are out of that view. 10x still shows both.
- "DHM images" also works when the PIC is moved out of the view; the phase is then measured from the air.

## v1.18 (2026-12-25 10:45 Taipei)

- "Alignment check" has new limits, for 1 dB loss through the two lenses: 1.44 um sideways, 22 um along the light, 0.24 deg pitch and yaw, 0.043 deg roll (before: 9.2 um, 2.37 um, 0.27, 0.139 and 0.056 deg from the handoff, which was worked out for another layout).
- "Where each limit comes from" lists the reason for each number. They are calculated with an assumed 6 um light spot, not measured.

## v1.17 (2026-12-25 10:25 Taipei)

- The gap between PIC and MLA is now 350 um from the lens tip to the PIC (360 um to the flat lens base). It was 90 um, a guess that lost almost all the light. The new value is the focal length of the lens (0.35 mm at 1550 nm; not yet calculated for 1310 nm).
- A gap you typed and saved yourself is kept. A saved old default moves to the new value.
- The blue arrows keep their size. With the wider gap the PIC and MLA arrows no longer cross.
- With the 10x lens, "DHM images" shows the PIC edge and the lenses together. With 20x the view starts just past the PIC edge and does not show it.

## v1.16 (2026-12-25 05:45 Taipei)

- New button "Find waveguides". It makes a simulated DHM image of the PIC, finds the waveguides in that image and shows them as 3D points: red dots (found) inside black rings (true position).
- A table gives the sideways and height error of each waveguide. A waveguide it cannot find, or that the camera does not see, is shown as such.
- It works with each lens choice, phase noise, and a moved or tilted PIC (tested for turns up to about 1 deg).
- "Where each step comes from" lists the paper behind each step.
- These are simulation errors. On real images expect about 10 times more. Without a lens the height is not usable.

## v1.15 (2026-12-25 00:55 Taipei)

- DHM: a second lens choice, 20x (NA 0.40), next to 10x. It shows finer detail (3.3 um instead of 4.7 um) and has less focus depth (4.1 um instead of 8.4 um), but sees only half the width: about 4 of 16 waveguides instead of 6.
- If you type your own magnification or NA, the list shows "with lens, your values".
- 10x is the DHM team's lens. 20x and NA 0.40 are our assumption.

## v1.14 (2026-12-25 00:19)

- The simulated DHM can now be "lensless" or "with lens" (under "DHM and focus layers"). The lens starts from the DHM team's 10x, NA 0.28, and you can change it. Pixel size, focus depth, field of view and the DHM images change with it.
- With the lens, the camera sees only about 6 of the 16 waveguides.

## v1.13 (2026-12-24 22:22)

- DHM phase noise is now 0.05 rad by default. You can switch to 0.03 rad (best case) under "DHM and focus layers". The 0.05 value comes from the DHM team's setup with a lens, not from ours.
- "DHM images" did not work in the installed app before. It works after a new program update: click "Update now" once when the app offers it.

## v1.12 (2026-12-24 17:51)

- The core arrows have two colours: light blue on the PIC, dark blue on the MLA and FAU, so you can tell crossing arrows apart.

## v1.11 (2026-12-24 16:11)

- The blue arrows on the cores are 3 times larger. They still grow and shrink when you zoom. The PIC and MLA arrows now cross each other in the gap.

## v1.10 (2026-12-24 15:00)

- Versions now have numbers (v1.1, v1.2, ...) instead of codes. The number is at the top right.
- The app deletes old versions by itself and keeps only the running one and the one before it.
- Update messages and folder names show the number.
- This change needs a new program: click "Update now" once when the app offers it.

## v1.9 (2026-12-24 14:01)

- The arrows on the cores and the move handles have a real size, like the parts: they grow and shrink when you zoom.

## v1.8 (2026-12-24 12:57)

- A small +Z arrow on every core. Click one to get the move handles at that core; turning goes around it.
- Each core has its own small position error (a guess of 0.5 um).

## v1.7 (2026-12-24 03:12)

- PIC has its own axes: +Z on PIC and on MLA both mean "closer together".
- The global axes moved 5 mm away from the parts, so every part has positive X, Y and Z.

## v1.6 (2026-12-24 02:38)

- New axes: X up, Y sideways, Z along the light.
- Fixed global axes on the ground, and the part's global position in the panel.

## v1.5 (2026-12-24 00:23)

- Removed the background behind the view cube.

## v1.4 (2026-12-23 23:49)

- Orbit works like in Fusion, with a new view cube (names, coloured axes, smooth turns).
- A Confirm button for moves; the ground stays fixed.

## v1.3 (2026-12-23 22:48)

- Ground grid and perspective view, with a button for a flat view.
- Points only (no solid covers), the move from the original position is shown, view cube at the top right.
- Part sizes updated: MLA height 2 mm, PIC width 5 mm.

## v1.2 (2026-12-23 22:12)

- Parts are drawn as clouds of points.
- PIC default size: 0.5 mm thick, 5 mm long (assumed).

## v1.1 (2026-12-23 21:32)

- First version you had: the parts in 3D, the settings, and the DHM images that read back where the MLA is.
