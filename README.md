# RBC Linescan Analyzer

For setup and everyday use, see [SOP: RBC Linescan Analyzer](SOP_RBC_Linescan_Analyzer.md).

A desktop workflow around the existing Fiji detection macro. Original scripts and raw images are preserved.

## Folder layout

Use the **First Time Setup** and **Launch RBC Analyzer** files at the top level. Supporting files are organized into:

- `app/`: application, installer, original processing scripts, and Fiji macro.
- `tests/`: automated checks; run `.venv/bin/python -B -m unittest` from the project folder.
- `tools/`: baseline comparison utility.
- `validation/`: saved validation runs, reports, and comparison results.
- `Ag8 Baseline/`: original sample data and baseline results.

Keep these folders together when copying the project to another computer, then run First Time Setup there.

## Setup and launch

Requires Python 3.10+ with Tk, Fiji/ImageJ, and Pillow:

On a new computer, install Python with Tk support, then double-click **First Time Setup.command** (Mac) or **First Time Setup.bat** (Windows). Setup creates a fresh `.venv` for that computer, installs Pillow, and checks imports. A copied environment is backed up; a failed installation restores it. Internet access is needed for package installation. Setup checks common Fiji locations and provides installation instructions if Fiji is missing; it does not install Python or Fiji automatically.

After setup, double-click **Launch RBC Analyzer.command** (Mac) or **Launch RBC Analyzer.bat** (Windows). Select the Fiji executable in the app if needed. To run setup from a terminal, use `python3 app/install_rbc.py` (Mac/Linux) or `py -3 app/install_rbc.py` (Windows).

Manual setup is also available:

```sh
python3 -m pip install -r requirements.txt
python3 app/rbc_app.py
```

On macOS you can also double-click **Launch RBC Analyzer.command** after installing dependencies. The app defaults to `/Applications/Fiji.app/Contents/MacOS/ImageJ-macosx`; use Browse if Fiji is installed elsewhere. On Windows/Linux choose the Fiji executable for your platform.

## Workflow

1. Choose the original experiment folder containing your numbered linescan subfolders. For the Ag8 sample, select `Ag8 Baseline/L4 Line scans Baseline`. The app calls `collect_linescans_updated.py` to create numbered image, XML, and channel-specific overview TIFF copies, then automatically reads the collected images and XML. An existing `collected_ome_tif` folder is also accepted.
2. Enter a fallback scan duration in seconds. It is used only when a positive frame duration cannot be extracted from XML.
   Set **Simultaneous images** to the number of Fiji workers (1–8, default 2 on computers with multiple CPUs). Two workers analyze two scans at a time; use 1 for sequential processing or a higher value when CPU and memory permit. Each scan is assigned to exactly one worker, and the editor retains the original scan order.
3. Click **Run entire folder** in the analyzer window. Collection, frame timing extraction, Fiji batch analysis, and numeric result sorting run automatically. The progress bar animates during collection, then shows completed images and percentage during Fiji analysis. A separate linescan editor opens after the entire batch completes.
4. Use the editor's side toolbar to choose **Add / remove RBC lines** or **Pan image**. In Add / remove mode, left-click adds a line and right-click (or Control-click on macOS) removes the nearest line within 12 screen pixels. Hold Space to temporarily pan; release it to return to the selected mode. Press `+` or `−` to zoom (`=` and numeric keypad +/− also work). The image initially fits the viewport width, with vertical scrolling for long scans. Use the mouse wheel to scroll, Ctrl + wheel to zoom, or drag with the Pan tool. Fit width, Fit entire image, 100%, line visibility, undo, and reset to automatic lines are available. Count, frame period, and flux are displayed beside the image.
5. **Save / Next** saves the corrected annotation and measurements, then advances to the next image. Previous also saves. Closing saves the current image. **Resume saved review** opens the run's `session.json` and resumes at the first unreviewed image.

Closing the editor saves and hides it while leaving the analyzer open. Use **Open editor** to return to the current scan. Ctrl+S / Ctrl+Z (Command+S / Command+Z on Mac) save and undo in the editor.
The mouse wheel scrolls the linescan from anywhere inside the editor, including over the side tools and measurements. Ctrl + wheel zooms from those areas as well.

**Brightness / Contrast** sliders adjust the display like B&C controls; **Reset B&C** restores the display. These controls do not change source pixels, detections, counts, or exported annotations.

**Clear, edit manually** removes all current lines and sets count and flux to zero. Click each RBC streak to count from scratch; Undo can restore the cleared lines. **Revert to original** restores the automatic lines, count, and default display. New runs preserve the first automatic TIFF in `original_annotations/`; saving a reverted image restores that TIFF byte-for-byte. Older sessions without a preserved TIFF restore the automatic line coordinates on the original preview.

After every image is reviewed, saving automatically creates **`RBC_Final_Results.xlsx`** and **`RBC_Final_Results.csv`**. **Finish / export** saves the current image and takes you to any remaining unreviewed image before completion. The final table includes image name, automatic count, net lines added/removed, final RBC count, frame period, and final flux. Final count equals automatic count + lines added − lines removed; flux equals final count / frame period. Later edits refresh the final exports when saved. An incomplete saved review removes outdated final exports while keeping the working results CSVs.

Each run creates a folder beside the selected folder, named after the experiment and a readable date/time, for example `L4 Line scans Baseline - RBC Analysis - 2026-11-11 14-30`. If a name already exists, a suffix such as `(2)` keeps the runs separate. When starting from `collected_ome_tif`, the experiment name comes from its parent folder. Existing runs can still be resumed using their `session.json`.

Each output folder contains:

- `collected_ome_tif`, `collected_xml`, `collected_source_tif`: organized input copies. Duplicate image names receive a path hash to prevent overwriting.
- `linescan_periods_batch.tsv`: frame-level timing metadata.
- `RBC_Annotated`: annotated TIFF images, updated after manual corrections.
- `original_annotations`: preserved first automatic annotations for exact restoration in new runs.
- `RBC_Final_Results.xlsx` and `RBC_Final_Results.csv`: corrected counts, net additions/removals, frame periods, and flux after all images are reviewed.
- `RBC_Results.csv` and `RBC_Results_sorted.csv`: numeric-sorted measurements, automatic counts, review flags, and duration source. Corrections update counts, flux, lineal density, and interval CV; the detected angle and velocity remain fixed.
- `session.json`: editable line coordinates, metadata, and review state.
- `analysis_input`: TIFF copies with plain filenames for Fiji’s native headless TIFF reader.
- `previews`, `detections`: grayscale display images and original automatic detections. Keep these with the session to resume review.
- `run_analysis.ijm`, `fiji.log`: generated macro and log for sequential analysis. Parallel runs use `run_analysis_worker_N.ijm` and `fiji_worker_N.log`; `fiji.log` lists the worker assignments. Progress combines only the expected numbered detection files. If a worker fails, the other workers stop and the app reports the relevant log.

## Measurement behavior

The included macOS launcher uses `.venv/bin/python` when a project virtual environment exists.

Detection uses the supplied `RBC_Linescan_Analyzer2.0.ijm` unchanged, including angle search, adaptive detection, and QC fallback. The wrapper bypasses its menus and exports individual line positions. Metadata is matched to the image's cycle and frame rather than taking the last frame in the XML. Missing scale/timing values produce `N/A` for measurements that require them. Metadata warnings appear in the app log. Frame-level timing extraction retains the existing extractor's behavior.

The analyzer expects a **single 2D grayscale linescan per TIFF**, with spatial position across columns and time down rows. A multi-plane TIFF stops the run with an explanation in `fiji.log`; split it before analysis. Collection targets `LineScan-*_Cycle*_Ch<number>_*.ome.tif` files recursively. A flat folder of TIFFs is also accepted when no matching raw linescans are found.

The editor works from the same 8-bit grayscale display conversion used by Fiji's detector and exports RGB annotations. Raw image bit depth is preserved in the collected copies. Added lines share the detected slope; editing slope or drawing arbitrary segments is not supported. Review is saved on navigation, Save, and close; save periodically during long edits. Automatic detections remain available for reset.

## Ag8 baseline validation

The supplied `Ag8 Baseline` sample contains 84 scans, saved annotations and counts, and a frame-period table. Start from `Ag8 Baseline/L4 Line scans Baseline`; the app collects and analyzes one copy of each scan. Collection outputs are placed in the new run folder so existing baseline results remain available for comparison. Running the collector script directly retains its default behavior of writing collected folders alongside the original folder.

The baseline CSV's flux column contains counts for a 1-second placeholder duration. Compare RBC counts directly, then divide each count by its XML frame period to compare flux in RBCs/s. The app performs this division automatically and stores frame period in `Duration (s)`.

For the recorded validation run, regenerate the per-image comparison and summary with:

```sh
.venv/bin/python tools/validate_ag8.py validation/validation_ag8
```

Outputs are `validation/validation_ag8/baseline_comparison.csv` and `validation/validation_ag8/validation_summary.json`. The comparison checks counts, frame periods against the supplied timing table, corrected flux, and automatic annotation pixels. It checks agreement with the supplied baseline; it does not independently establish biological detection accuracy.
# RBC_linescan_Analyzer


The Excel **Results** sheet follows the Ag8 workbook's core columns: Line scan #, # of lines, pixels/line, line scan period (s), total time (s), # of RBCs, and # RBCs/s. Headers are on row 2; flux cells contain Excel formulas such as `F3/E3`, with calculated values already cached. The **Review Details** sheet contains filenames and the automatic counts, net additions/removals, final counts, frame periods, and flux. The CSV retains this detailed edit table.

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
