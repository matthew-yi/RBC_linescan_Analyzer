# RBC Linescan Analyzer

For setup and everyday use, see [SOP: RBC Linescan Analyzer](SOP_RBC_Linescan_Analyzer.md).

Lab sharing edition • November 11, 2026

Extract the ZIP and keep this entire folder together on your computer. Run setup once on each computer before launching. No experimental images, results, or computer-specific Python environment are included.

## 1. Install prerequisites

- **Python 3.10 or newer, with Tkinter/Tk:** https://www.python.org/downloads/
- **Fiji:** https://fiji.sc/

Python and Fiji are installed separately. The setup program installs Pillow and checks the application's Python imports; it needs internet access.

## 2. Run first-time setup

| Computer | Double-click |
| --- | --- |
| Mac | `First Time Setup.command` |
| Windows | `First Time Setup.bat` |

Wait for **Python setup complete**. Setup creates a local `.venv` for your computer. If setup is rerun, it backs up the old environment and restores it if installation fails.

## 3. Launch and analyze

| Computer | Double-click |
| --- | --- |
| Mac | `Launch RBC Analyzer.command` |
| Windows | `Launch RBC Analyzer.bat` |

1. Choose the **original experiment folder** containing the numbered scan subfolders. The app collects the OME images and XML automatically.
2. Select your **Fiji executable** using Browse. On Mac it is typically `/Applications/Fiji.app/Contents/MacOS/ImageJ-macosx`; on Windows, select `ImageJ-win64.exe` inside Fiji.
3. Leave **Simultaneous images** at **2** initially. You can choose 1–8 workers; higher values use more CPU and memory. Choose 1 for sequential processing.
4. Set the **Fallback duration** in seconds. It is used only when a frame period cannot be read from XML.
5. Click **Run entire folder**. The progress bar counts completed images across all workers. The editor opens when the batch finishes.

Inputs must be individual 2D grayscale linescans from any channel, with position across columns and time down rows. The expected raw filename pattern is `LineScan-*_Cycle*_Ch<number>_*.ome.tif`, with matching XML beside the raw images. An existing `collected_ome_tif` folder is also accepted when its XML is available in the neighboring `collected_xml` folder.

Results are saved beside the experiment in `<experiment> - RBC Analysis - <date and time>`. Raw inputs are preserved. Each image is analyzed once; review and exports retain scan order.

## 4. Review the lines

| Action | Control |
| --- | --- |
| Add a line | Left-click in Add / remove mode |
| Remove a line | Right-click; Control-click also works on Mac |
| Pan | Select Pan image and drag, or hold Space while dragging |
| Zoom | + / − keys, zoom buttons, or Ctrl + mouse wheel |
| Scroll | Mouse wheel anywhere in the editor |
| Save / Undo | Ctrl+S / Ctrl+Z; Command+S / Command+Z on Mac |

- **Brightness / Contrast** changes only the display. **Reset B&C** restores it.
- **Clear, edit manually** removes all lines and starts the count at zero. Click each RBC streak to count manually. Undo can restore the cleared lines.
- **Revert to original** restores the automatic lines/count and resets B&C. New runs preserve the first automatic TIFF for exact restoration when saved.
- **Save / Next**, Previous, Save, and closing the editor save the current review. Closing the editor leaves the analyzer open; **Open editor** brings it back.
- **Resume saved review** opens an existing run's `session.json`. Keep the entire run folder together.

## 5. Finish and get results

Click **Finish / export**, or Save / Next on the last image. If any image remains unreviewed, the app opens it. Once every image is reviewed, the app writes:

- **`RBC_Final_Results.xlsx`**: the Results sheet contains scan number, image dimensions, scan-line period, total frame time, final RBC count, and flux. Review Details contains filenames, automatic counts, net additions/removals, and final measurements.
- **`RBC_Final_Results.csv`**: the detailed final count/edit table.

**Final count = automatic count + lines added − lines removed.**

**Flux (RBCs/s) = final count ÷ frame period in seconds.**

The exported flux is already corrected for frame period; do not divide it again. Working CSVs and corrected TIFFs are saved throughout review. Later saved edits refresh final exports; an incomplete saved review removes stale final exports.

## Troubleshooting

- **Setup fails:** read the message in the setup window. Check Python/Tk installation and internet access.
- **App will not open:** run First Time Setup on this computer. To see the error, open a terminal in this folder and run `.venv/bin/python app/rbc_app.py` on Mac, or `.venv\Scripts\python.exe app\rbc_app.py` on Windows.
- **Analysis fails:** check `fiji.log` in the run folder. Parallel runs also have `fiji_worker_N.log`; the error identifies the relevant log. A failed worker stops the other workers.
- **Computer slows down:** lower Simultaneous images. More workers do not always finish sooner.

The `app/` folder and `requirements.txt` support the launchers and should stay in place.

Magnified editor views show sharp source pixels without smoothing, similar to Fiji. Zoomed-out views use Lanczos resampling. This changes display only; source resolution, detections, and exported annotations remain unchanged. Reopen the app and resume an existing session to use the updated display.

## Appearance

Choose **Appearance → Arasaka** in the analyzer window for a charcoal and red interface inspired by the reference PC. It applies to both the analyzer and linescan editor. Choose **Standard** to restore the original appearance. The theme affects interface colors only; linescan pixels, annotation colors, measurements, and exports are unchanged. Appearance defaults to Standard when the app launches.

Arasaka mode also includes small decorative code terminals in the analyzer header and editor sidebar: typed code, a pulsing link indicator, and a moving red trace. These are visual effects only. They never execute commands or read scan data. Switching to Standard removes them and stops their timers; hidden editor windows skip animation drawing.

Choose **Appearance → Ocean** for deep blue panels, turquoise accents, and small animated aquariums in the analyzer header and editor sidebar. Layered waves, rising bubbles, and animated pixel-art fish sprites animate only in Ocean mode. Switching themes stops and hides the aquarium. These decorations do not change scan images, measurements, or exports.

Ocean artwork now uses a reference-inspired four-species swimming sprite sheet and a pixel-art wave-painting vignette. Both are bundled in `app/assets/`; keep that folder with the app. Fish cycle through swimming frames, while the painting drifts gently beneath small water ripples and bubbles.

The Ocean editor now has a full-window animated background behind the controls and scan viewer: surface waves, water that darkens with depth, and a seabed with swaying seaweed. An open water area between the panels shows creatures passing at different levels. The scene retains the first four fish, adds eight fish varieties, and includes dolphins, orcas, humpbacks, and belugas in simplified flat-color pixel art. Ocean mode expands the editor to keep the controls and scan area usable; switching themes hides the scene and stops its animation.

Ocean mode’s top border now draws continuous rolling water with layered swells, shaded faces, crest foam, and light spray. It does not tile or distort the wave painting. Fish use stationary sprites in the editor; the analyzer header contains only water. Animation stops when switching away from Ocean.

The wave implementation is inspired by the painting’s indigo water and pale foam, rather than repeating the artwork. Fish remain at fixed positions and use a single frame; only water, bubbles and seaweed move.

Wave details include hollow curling lips, forked cream foam trails, fine water contours, and drifting spray inspired by woodblock wave shapes. The rendering remains continuous and uses no repeated painting tiles.

Current wave display: a single Great Wave pixel-art animation replaces the procedural wave curves. Eight aligned painting frames play forward and backward for a gentle loop. The painting retains its proportions, with proportional cropping to fill the banner. It is never tiled or warped into strips. Fish remain still.

The wave banner now fills its width using proportional scaling and cropping. It never stretches a single edge column into the margins. The taller analyzer banner shows more of the painting.

The large curling wave has been removed from the active Ocean animation. Smaller rolling waves, the warm sky, and Mount Fuji remain. Short banners crop toward the bottom to keep the waves visible.

Current Ocean behavior: water fills the entire background of both application windows, underneath the controls and scan viewer. The surface animation crops to water only, removing the remaining sky and mountain. Fish and marine mammals keep a single sprite pose but drift toward random destinations with smooth steering and direction changes, staying within decorative depth bands. Motion remains behind UI panels and never changes the scan image. Switching themes stops the animation.

Ocean now shows through the layout panels and text-label backgrounds in both windows. Panels reproduce the same animated scene at their screen position so water and fish remain aligned across boundaries. Input fields, dropdowns, buttons, boxed brightness controls, the log, and the scan image remain opaque and usable. Standard and Arasaka restore solid backgrounds.

Sprite color correction: nearest-neighbor resizing preserves the original visible palette and alpha; transparent magenta is no longer included in RGB palette reduction, and visible magenta key fringes are removed from marine mammals. The water surface now shows its full source width at proportional scale and fades into the depth gradient, avoiding a magnified strip and hard lower boundary.

Current theme fixes: Ocean uses simple gently rolling wave layers again; painting animation assets are retained but no longer displayed. Fish still drift behind the controls. Standard labels now use the native theme foreground and background, including macOS system colors, so text remains readable in light and dark appearance both on launch and after switching themes.

Ocean mode no longer displays any waves or painting animation. Both windows retain the continuous underwater depth gradient, drifting fish and marine mammals, bubbles, and seabed behind the controls.

Compact Ocean layout: the former wave header spacing, wide center gutter, and extra bottom padding are removed. The scan viewer and controls begin near the top of the editor and use the available window space. Theme selection no longer forces a larger editor size; backgrounds remain behind the UI.

## Seattle appearance

Choose **Appearance → Seattle** for a pixel-art adaptation of the supplied Seattle skyline photo, with the Space Needle, Mount Rainier, downtown buildings and foreground trees. The static artwork appears behind labels and between controls in both windows. The artwork fills each window edge to edge, preserves its proportions, and crops at the edges as needed. It is darkened slightly for readable labels. Navy and evergreen controls remain opaque. Theme changes do not alter scans, detections, measurements or exports.

Seattle backgrounds resize to fill both windows without borders or margins. Wide or tall windows may crop part of the skyline to preserve proportions.

## Tokyo and Seattle Rain

Choose **Appearance → Tokyo** for the supplied Tokyo skyline photo adapted to pixel art, with Tokyo Tower, Mount Fuji, sunset colors, and slowly drifting cherry blossom petals. Choose **Appearance → Seattle Rain** for the Seattle artwork in a cooler tone with slanted rain streaks. Both effects appear behind labels and layout areas in both windows, fill the window when resized, and leave control boxes and scan pixels unchanged. **Seattle** remains available without rain. Effects stop when changing themes; hidden windows skip particle updates.

Seattle Rain now uses its own overcast skyline artwork with layered grey storm clouds, muted wet-weather lighting, and haze around Mount Rainier. The rain is denser, faster, and longer, with differently weighted streaks for a pouring effect. Density adjusts to window area. Regular Seattle keeps its sunny artwork, and Tokyo petals are unchanged.

## Text log and themed progress

The command log is now borderless text over the theme background. Scroll with the mouse wheel; right-click (or Control-click on Mac) and choose **Copy log** to copy the complete log. Clicking the log also allows Ctrl+C / Command+C to copy it.

Analysis progress retains the actual image count and percentage. During collection it shows activity without claiming a percentage. **Arasaka** displays shifting code characters, **Seattle / Seattle Rain** use a salmon, **Tokyo** uses cherry blossom flowers, and **Ocean** uses a walking crab. The marker advances with completed images; animations stop when processing ends or fails. **Standard** uses its native progress bar.

Arasaka now uses a front-facing red/violet scan-bar background adapted from the supplied reference. It fills both windows as they resize, appears behind labels and the text log, and retains the existing red controls, code terminals, and shifting-code progress indicator. Artwork stays dark enough for interface readability; scan pixels and exports are unchanged.

Arasaka’s background light bars and energy glow now pulse gently in both windows. The pattern stays aligned, near-black areas remain dark, and UI text is not recolored. Individually randomized bar brightness provides a gradual pulse; animation pauses in hidden windows and stops when changing themes.

Arasaka now detects the vertical light bars and assigns each a separate random brightness target and wait time. Bars ease independently toward their targets, so adjacent bars can brighten and dim at once without a repeating whole-image pulse. Dark areas, alignment, labels, and scan pixels remain unchanged.

Arasaka line animation now uses visible neon segments rather than brightness modulation alone. Each detected vertical line has an independent random length, brightness, vertical center, and hold time. Original permanent bars are dimmed so segments visibly grow and shrink; soft glow preserves the reference style. Theme switching stops the animation, and scans and interface text are unchanged.

Current Arasaka motion: bar length, vertical position, and brightness follow a continuous wave traveling from left to right. Neighboring bars rise and fall in sequence, replacing independent random jumps while retaining the original red/violet background and glow.

## RBC speed in mm/s

The editor now shows **Speed (apparent)** in mm/s and a short **Speed QC** status. Click **metadata** for the full reasons, streak angle, spatial scale, and line period.

For raw images with distance across columns and time down rows:

`speed (mm/s) = scale (um/pixel) / [1000 × line period (s/row) × |tan(angle)|]`

Angle is measured from horizontal in original pixel coordinates; display zoom and brightness do not change it. The spatial scale must describe distance along the actual scan. The time calibration is the interval between successive image rows, including flyback. A fallback total frame duration calibrates flux, not speed. Example: 0.5 um/pixel, 0.001 s/row and 45 degrees gives 0.5 mm/s.

- **OK (basic checks):** the supplied values pass basic validity checks. This does not independently validate the angle fit or instrument calibration.
- **REVIEW:** near-horizontal angle (absolute angle ≤2°), angle near/outside the detector search boundary (≥79°), only one detection, or flagged detection QC. Finite estimates are retained for review. The angle thresholds are heuristic review rules, not published confidence intervals.
- **N/A:** missing, nonpositive or nonfinite scale/line period; invalid or horizontal angle; no RBC detections; or blank image. A vertical/invalid angle is not reported as zero speed.

Working CSVs and final CSVs include **Apparent RBC Speed (mm/s)**, angle, spatial scale, line period, Speed QC, and Speed Method. The final Excel **Results** sheet appends speed, angle, scale and Speed QC while preserving the existing count/flux columns. Speed cells include Excel formulas and cached values. **Review Details** contains the full audit fields; **Measurement Notes** explains the method, checks and references. The legacy `Velocity (um/s)` working column is retained.

This is an **unsigned, whole-image, slope-based apparent speed**, not a signed flow direction or time-resolved velocity trace. It uses the existing detector's fitted angle; it does not implement a new Radon-transform estimator, per-cell fits, or scanner-motion correction. Manual line additions/removals do not refit the angle. Stalls, curved streaks, changing flow, acquisition geometry, and scanner timing require further review.

Existing sessions are supported: reopen `session.json`, inspect the speed/calibration details, and save. New working columns are recalculated for the saved records; completed reviews also regenerate the final exports. No reanalysis is needed merely for unit conversion, provided the stored angle and calibration are suitable.

References: [Kleinfeld et al. (1998)](https://doi.org/10.1073/pnas.95.26.15741), [Drew et al. (2010)](https://doi.org/10.1007/s10827-009-0159-1), and [Chaigneau et al. (2019)](https://doi.org/10.3389/fnins.2019.00644). These support the inverse-slope measurement principle and its limitations; they do not constitute validation of this application's complete implementation.

## Lineal density

The editor now shows **Lineal density (RBCs/mm)**, calculated as reviewed RBC flux (RBCs/s) divided by apparent RBC speed (mm/s) for the same image. It updates when lines are added or removed. Final CSVs and both Excel result tables include **Lineal Density (RBCs/mm)**; the Excel Results sheet includes a formula and cached value.

Density is a derived interval-level estimate and inherits the speed calibration and **Speed QC** limitations. It is **N/A** when flux or speed is unavailable or speed is nonpositive; stalled flow cannot be assessed by dividing flux by speed. The working CSV's existing RBCs/um column remains available; multiply by 1000 to obtain RBCs/mm. Reopen an existing session and save to refresh its output columns; final exports require all images to be reviewed.

## Mouse and trackpad scrolling

The editor supports small macOS wheel deltas, standard mouse notches, and the separate high-resolution `TouchpadScroll` events available in newer Tk versions. Apple Magic Mouse/trackpad gestures and ordinary mice use pixel-based panning; fractional motion accumulates rather than being discarded. Sideways gestures or **Shift + wheel** pan horizontally, and **Ctrl + wheel** zooms in small grouped updates. These bindings work over the editor controls as well as the image. The text log also supports high-resolution vertical scrolling. Older Tk versions fall back to the wheel events they support.

Implementation reference: [Tk bind documentation](https://www.tcl-lang.org/man/tcl/TkCmd/bind.html), including the signed X/Y deltas in high-resolution scroll events. Tested with synthetic normal and high-resolution events; physical mouse behavior should be checked on the recipient computer.

## Acquisition date and time

The editor displays the metadata acquisition date and time above LINESCAN TOOLS. Final CSV and Excel results include Acquisition Date (YYYY-MM-DD) and Acquisition Time (24-hour instrument clock, with available fractional seconds). The metadata does not specify a timezone. Missing or unreadable values show N/A. Resume an existing review to load these fields from its collected XML, then save to refresh exports after all images are reviewed.

Arasaka now renders a dot-based infinity room in both windows. Perspective walls, floor, and ceiling recede toward a central vanishing point; each red/violet dot pulses with its own phase and rate. The scene resizes with the window and uses the existing theme animation lifecycle.




Seattle and Seattle Rain loading show the salmon bouncing back and forth on a white bar. A green fill below the white rail continues to indicate actual batch progress.

## Metadata browser and editor display

Click **metadata** in the editor to open the searchable metadata window. Each field has a **Show** switch. Date, time, RBC count, frame period, flux, lineal density, and velocity are enabled by default. Choices apply across the run and persist in `editor_fields.json`; **Default fields** resets them. The editor readings scroll, and double-clicking a reading opens its full value. Date and time remain above LINESCAN TOOLS when enabled.

The metadata tab includes computed measurements, complete available acquisition XML and ENV attributes/text, raw XML/ENV documents, TIFF header tags for each plane, and parsed OME metadata. Search matches names and values; use the page controls for long lists, and click any value to read or copy it in full. The Speed / calibration notes tab retains measurement formulas and limitations. Changing visibility affects only the editor display, not calculations or final export columns.

New runs preserve available environment files in `collected_env`. Metadata is extracted on first opening each scan and cached in `metadata/<image>.json`, which keeps it available when the original files move. Existing reviews use their collected XML/TIFF copies and any still-accessible original ENV file. Missing sources are explicitly marked unavailable. Keep the entire run folder together when sharing it. Values are instrument metadata, not independent validation of instrument settings or measurements.

The metadata window now uses pixel-based scrolling across labels, Show switches and value buttons, with fractional movement accumulation and support for macOS wheel and newer Tk TouchpadScroll events. The same handling applies to calibration notes and full-value popups. Dynamically created search/page rows inherit the bindings; events are consumed before native widget handlers to avoid duplicate scrolling.

The active Seattle salmon uses a simpler chunky pixel silhouette with navy, teal, silver, cream, and muted pink colors matching the skyline artwork. Its bounce on the white bar is retained.

## Point and circle selection

The editor offers **Point selection** for precise clicks and **Circle selection** (default) with a visible cursor ring. **Circle size** adjusts the screen diameter from 8 to 160 px (default 24 px). The nearest visible line within the selection area highlights yellow, and right-click removes only that line; left-click adds one line at the center in either mode. Point mode uses a 4 px hit radius. Selection size is independent of zoom, and matching uses the actual line segments clipped to image bounds. Undo supports removals and additions. Cursor guides hide during panning and when leaving the image and are never exported.

Cursor tracking now reuses persistent canvas items, reads the live pointer location to avoid replaying queued motion coordinates, and limits hover matching to nearby sorted line intercepts. Circle size, selection behavior, and saved annotations are unchanged.

On macOS, circle selection now uses a custom NSCursor with a Retina ring and center crosshair. macOS moves the ring independently of the Tk event loop and theme rendering. The canvas hover highlight remains separate. Point mode, pan, and leaving the image restore the normal cursor. Other platforms retain the canvas ring fallback. No extra Python dependencies are required.

Circle selection now highlights every visible line intersecting its ring and right-click removes all highlighted lines in one undoable action. Point selection still removes only the nearest line. Left-click adds one line in either mode.

The editor Measurement table now consumes trackpad, Magic Mouse, and mouse-wheel gestures within its own panel instead of panning the scan. High-resolution vertical deltas accumulate into table rows, and sideways gestures pan the table horizontally when needed. Metadata lists, notes, and full-value windows retain their existing high-resolution scrolling support.

## Separate display, XML, and documentation tabs

The Metadata window now contains three tabs: **Display switches** (searchable per-field editor toggles), **Metadata** (the associated acquisition XML file as selectable read-only text), and **Documentation** (a picker for the SOP, user guide, measurement/calibration notes, validation report, and available asset notes). The XML view follows scan navigation and uses a saved XML snapshot if the source file is unavailable. Copy XML and Copy document copy complete text. Trackpad and Magic Mouse scrolling works across all three tabs; XML also has a horizontal scrollbar.

## Any-channel collection

Collection and analysis accept any numbered acquisition channel (Ch1, Ch2, Ch3, and so on), including .ome.tif and .ome.tiff files. If a scan contains multiple channels, each channel image is analyzed and reviewed separately; channel suffixes remain in filenames to prevent overwriting or pooling results. The Channel field is available in the Metadata display switches, working/final CSVs, and both Excel result tables. No biological channel is inferred from its number.

Matching overview images named Ch<number>Source.tif or .tiff go into **collected_source_tif** and are excluded from analysis. XML and ENV matching continues by scan/cycle/frame. Existing saved reviews remain supported. Starting a new run is required to collect channel images omitted by an older run.

Exported result tables begin with **Image**, containing the full image filename including its extension and channel suffix. The Excel Results sheet now includes this filename in column A, matching Review Details and the CSVs. Flux, velocity, and density formulas reference the shifted columns. Reopen and save a completed review to regenerate existing exports.

Excel Results now replaces **# of lines** with **Unique #** in column C. This is the acquisition identifier after the date and time in `LineScan-DATE-TIME-UNIQUE`, before any cycle/channel/frame suffix. For example, `LineScan-04102026-1255-8529_Cycle00001_Ch3_000001.ome.tif` has Unique # `8529`. CSVs and Excel Review Details also include Unique #. Leading zeros are preserved as text; unmatched filenames show N/A. Full filenames remain in column A.
