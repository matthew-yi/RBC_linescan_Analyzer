STANDARD OPERATING PROCEDURE / SHIH LAB  
# RBC Linescan Analyzer - SOP
Matthew Yi, Shih Lab  
## First time setup
1. Drag and drop the folder “RBC Linescan Analyzer” in the Matthew Data Helens Drive into a local folder, such as  
desktop  
2. Install python 3.10 and Fiji  
3. Open First Time Setup.command (MacOS) or First Time Setup.bat (Windows)  
## Opening the app and choosing images
1. Open Launch RBC Analyzer.command (MacOS) or Launch RBC Analyzer.bat (Windows)  
2. Beside Original Scan Folder, click Browse  
3. Select the experiment folder containing the linescans  
## Running the Linescan Analyzer Algorithm
1. Before running, check:  
a. Fiji. If the field is empty, click Browse and choose the Fiji app or launcher.
b. Fallback duration - used if the scan timing is not available  
c. Simultaneous images - increasing the number speeds up analysis but uses more CPU  
d. Appearance - Fun themes. Doesn’t affect analysis  
2. Click “Run Entire Folder” and wait until the editor window opens  

**Evidence-guided recovery** is the default detector. Enable **Developer mode** to choose another detector or open **Training Mode** after a run or when reviewing a saved session. Training Mode shows the discrepancy and labeling controls in the review editor.

To select a vessel region before Flux analysis, enable **Select vessel columns before analysis** and click **Run entire folder**. Drag across each vessel preview and use **Previous** or **Next** to save its selection. **Start Flux Analysis** runs Fiji on the selected columns for each scan, keeping the full recording duration. Scans without a selection use their full width. The review images reflect the analyzed region, and the CSV and Excel exports record the selected column bounds.

## LSPIV longscan velocity

Open **LSPIV Velocity…** and choose **Open scan folder…** for multiple scans or **Open TIFF…** for one scan. Select the vessel columns and choose **Capillary**, **Artery**, or **Custom** for each scan. **Previous** and **Next** remember each scan’s settings so you can review or change them before running.

Click **Analyze** to save the current selection and process the saved scans as a batch. If scans still need a selection, choose **No** to continue reviewing or **Yes** to skip them for this run.

The app automatically creates a new date-and-time-stamped folder such as `LSPIV Results 2026-12-10 14-35-09` beside the dataset’s `Line scans` folder. If that folder cannot be identified uniquely, the app saves inside the selected folder (or beside the TIFF for a single-file selection) and shows its path under the controls. It updates `lineScanData.xlsx` after each scan and exports a velocity CSV and two PNGs per scan. The PNGs include the Gaussian fit, raw data, cross-correlation, and velocity trace. Scan numbers come from the acquisition folders. When you select a mounted network folder, the app saves the results there.

The fit uses the supplied MATLAB script’s peak indexing and displacement formula. The app shows individual speeds as magnitudes and records the correlation sign separately in the CSV. The reported mean is the magnitude of the signed mean, and the sample SD uses the signed estimates. Red estimates are MATLAB-style moving-window outliers and are excluded from both statistics. The workbook flags scans whose SD exceeds 20% of their mean. LSPIV converts velocity to mm/s as pixels per scan line × PrairieView X scale (µm/pixel) ÷ scan line period ÷ 1000. The workbook reports the reciprocal X scale as the pixel-to-micron ratio (pixels/µm), and the per-scan CSV records both spatial units and the scan line period.

The workbook records detected pulse peaks and beats per second as peak count divided by the total scan time from PrairieView frame metadata. The review window shows the rate estimated from peak spacing and a separate pulse QC flag. The CSV and velocity plots mark each candidate peak. The app estimates pulse rate from a time-calibrated speed trace with at least three peak intervals. It flags intervals that differ from the median by more than 20%, candidate rhythms slower than 200 bpm, and traces with gaps or insufficient data. Peak detection uses light smoothing and a minimum separation of 60 ms.

The Excel summary includes background column-quality checks. A suggested region uses the longest contiguous group of at least five columns with robust temporal contrast at least 25% of the 75th-percentile column contrast, excluding sharply attenuated acquisition edges. The app reruns the same MATLAB-style estimator within that region and compares the result with the reviewed selection. It also moves each selected boundary independently by one or two columns whenever the resulting bounds are valid. The maximum absolute change relative to the selected velocity is reported as a percentage, with a Yes flag above 10% and Review for incomplete checks. These are heuristic reproducibility checks and the primary exported velocity uses the user's selected columns.

After analysis, left-click an accepted velocity dot to mark it as a pulse peak. Right-click (or Control-click on macOS) a marked peak to remove it. The count, estimated rate and pulse QC update as you edit. **Save peak edits** updates that scan’s CSV and both figures and refreshes the run workbook.

This Python adaptation uses the phase-weighted cross-correlation and Gaussian fit from the supplied `LSPIV_longscan_automate.m` and Kim et al.'s *Line-Scanning Particle Image Velocimetry*. Install dependencies with First Time Setup.

## Review and Correct Scans
The red lines mark the RBC streaks the algorithm counted. Check the entire image from top to bottom. Each RBC  
streak should have one red line.  
Select “Add/Remove RBC Lines”, then choose a selection tool  
a. Circle Selection - Adjustable diameter and used to highlight multiple lines  
b. Point Selection - Precise clicking  
SHIH LAB / RBC LINESCAN ANALYZER 01  

STANDARD OPERATING PROCEDURE / SHIH LAB  
What you want to do How  
Add a missing line Left click - a line will be added where your cursor is  
Remove an extra line Right click - a circle selection deletes all of the lines in the circle  
Undo a mistake Click Undo  
Move/Pan around the image Scroll using the scroll wheel or drag using the pan option  
Zoom Click the zoom buttons or fit the image using “Fit to width” or “Fit to entire  
image”  
Remove all lines and count manually Click “Clear, edit manually”  
Restore automatic lines Click “Revert to Original”  
Adjust brightness and contrast Use the B&C slider and button  
When the image is corrected, click “Save/Next”. Repeat for every image and the results will export automatically.  
## Understanding the Results
### Metadata in the editor
1. Click the “Metadata” button to open a window showing the raw .xml file, switches for specific fields be shown in  
the UI as well as relevant documentation  
2. Date, Time, RBC Count, Frame Period and Flux are shown by default
## Finishing Analysis
1. After checking every image, click finish/export. The app will also export automatically if you click next after  
viewing the last image  
2. Results are exported into 3 files  
a. RBC_Final_Results.xlsx - results in an excel format  
b. RBC_Final_Results.csv - results in a csv format  
c. RBC_Annotated - annotated image files  
## Resuming Analysis
1. Annotations and Settings are saved, click “save” before closing  
2. You can resume a review session by clicking on “Resume Saved Review…” and opening the session.json file in  
the analysis folder created by the program  
SHIH LAB / RBC LINESCAN ANALYZER 02  

SUPPLEMENT A / DATA DICTIONARY  
## Extracted metadata
Source fields and their use in the application.  
A1 Acquisition and calibration inputs  
Field / source Meaning and extraction  
Image filename; channel; unique # Filename includes extension; channel and acquisition identifier are parsed from  
naming conventions. Unique # preserves leading zeros.  
Line scan #; pixels/line Scan number from numbered filename (or ordered index); width from the preview  
image.  
Acquisition date / time PrairieView PVScan date/time; sequence time and matching frame relative-time  
offset when available. No timezone is recorded.  
Frame period (s) Matching frame PVStateValue: framePeriod. Manual fallback is used when  
duration is nonpositive/missing.  
Scan line period (s/row) Matching frame PVStateValue: scanLinePeriod. Interval between successive  
image rows, including flyback.  
Spatial scale (um/pixel) micronsPerPixel, XAxis; read from global state and matching frame, with frame  
value taking precedence when present.  
Line length (um) First available XML lineLength multiplied by spatial scale, when both are positive.  
Stored internally, not a final results column.  
A2 Raw metadata inventory  
Source All available data captured by the browser  
XML and ENV Source path, raw document text, all parsed element attributes, nonempty text and  
tail text, with hierarchical paths and repeated-node indices.  
TIFF Width, height, image mode, number of planes and every readable TIFF tag for  
each plane (tag name/number and value).  
OME Parsed XML attributes and text from TIFF ImageDescription (tag 270), when valid  
XML.  
Missing / unreadable sources Explicit status or read-error fields; cached per-image metadata in  
metadata/<image>.json.  
The exact raw field list varies by microscope acquisition and file contents. The ZIP contains application code, not a representative  
scan dataset; therefore an exhaustive list of actual instrument-specific keys or values cannot be enumerated here. Raw metadata is  
not independently validated.  
SHIH LAB / RBC LINESCAN ANALYZER 03  

SUPPLEMENT A / DATA DICTIONARY  
## Measurement & export fields
The Flux results report counts, flux and acquisition metadata. LSPIV supplies calibrated velocity, and the Data Compiler calculates lineal density from that velocity and the reviewed flux. The legacy angle-based measurement definitions below describe historical exports.
A3 Measurements and review fields  
Field(s) Definition  
Automatic RBC count; final RBC count Number of automatically detected streaks; number remaining after manual review.  
Lines added; lines removed; reviewed Differences between original and current detection lists; review completion status.  
Streak angle (deg) One fitted angle per raw image, measured relative to horizontal.  
Flux (RBCs/s); apparent speed  
(mm/s); lineal density (RBCs/mm)  
Calculated as described in Supplement B.  
Detection QC / QC Flag; Speed QC;  
Speed Method  
Detector status, speed validity/review status and description of the  
apparent-speed method.  
Timing source / Duration Source Frame metadata or manual fallback.  
Scan rate (lines/s) Reciprocal of scan line period. Working CSV only.  
Inter-RBC CV Population standard deviation of consecutive detection intercept gaps divided by  
mean gap; requires at least three detections and positive mean. Working CSV  
only.  
Legacy velocity (um/s); density  
(RBCs/um)  
Working CSV unit variants: speed in mm/s multiplied by 1000; density in  
RBCs/mm divided by 1000.  
A4 Where the information is stored  
Output Contents  
Excel: Results Image, Line scan #, Unique #, pixels/line, line scan period, total time, # of RBCs, #  
RBCs/s, apparent speed, angle, scale, Speed QC, lineal density, acquisition  
date/time and channel.  
Final CSV / Excel: Review Details Image, automatic count, lines added/removed, final count, frame period, final flux,  
reviewed, speed, angle, scale, scan line period, Speed QC, Speed Method,  
acquisition date/time, channel, lineal density and Unique #.  
Working CSVs / session.json Working measurements and audit fields; session also stores source, calibration  
array, channel, angle, detection positions, original detections and review state.  
linescan_periods_batch.tsv XML file, full path, sequence type, cycle, frame index, scanLinePeriod and  
framePeriod.  
SHIH LAB / RBC LINESCAN ANALYZER 04  

SUPPLEMENT B / MEASUREMENT METHODS  
## How measurements are calculated
Distance across columns; elapsed time down image rows.  
B1 RBC detection and flux  
The Fiji macro searches for a whole-image streak angle by maximizing projection variance (coarse 2-degree  
steps, fine 0.2-degree refinement, approximately +/-80-degree search). It resolves slope sign and uses adaptive  
smoothing and peak detection to identify RBC streaks. The editor allows manual correction of the resulting count.  
Flux (RBCs/s) = N / T  
N = reviewed RBC count; T = frame period (s).  
B2 Apparent RBC velocity  
Let s be spatial scale (um/pixel), p be scan line period (s/row), and theta be the fitted angle from horizontal. The  
magnitude of the raw-image slope is |tan(theta)|, in rows per column. The inverse slope converts the measured  
time increment into distance traveled.  
Speed (mm/s) = s / [1000 x p x |tan(theta)|]  
The factor 1000 converts micrometers to millimeters.  
B3 Lineal density  
Lineal density (RBCs/mm) = Flux / Speed  
Both measurements must describe the same scan interval.  
Worked example (illustrative): N = 48 RBCs, T = 1.464 s, s = 0.5 um/pixel, p = 0.001 s/row and theta = 45  
degrees. Flux = 32.79 RBCs/s; speed = 0.50 mm/s; lineal density = 65.57 RBCs/mm.  
B4 Quality control and interpretation  
Speed QC Interpretation  
OK (basic checks) Inputs pass basic validity checks; not proof of accuracy.  
REVIEW Absolute angle <=2 or >=79 degrees, one detection, or flagged detector QC.  
Finite estimates are retained for review.  
N/A Invalid scale or line period, invalid/horizontal angle, no detections, blank image or  
invalid numeric speed. Density is N/A if flux/speed is unavailable or speed is  
nonpositive.  
Speed is unsigned and whole-image averaged in the sense of a single fitted slope, not a time-resolved or per-cell velocity trace.  
Scanner-motion correction is not applied. Stalls, curved streaks and changing flow require further review. Angle thresholds are  
heuristics. Count edits change flux and density, not the fitted angle; a fallback frame duration does not calibrate speed.  
SHIH LAB / RBC LINESCAN ANALYZER 05  

SUPPLEMENT C / TROUBLESHOOTING & REFERENCES  
## Troubleshooting
Implementation notes for responsible use.  
C1 Troubleshooting  
Problem Action  
App does not launch Run First Time Setup and inspect any error message.  
No images found Confirm the experiment folder contains the original linescan TIFFs.  
Fiji cannot be found. Click Browse beside Fiji and choose the Fiji app or launcher.
If Windows reports a path-length error during setup, extract the app to a short local folder such as `C:\RBC Analyzer` and run First Time Setup there.
Computer slows down Reduce simultaneous images to 1 on the next run.  
Missing final Excel file Review all images and click Finish / export.  
Missing metadata Keep matching XML and ENV files; inspect Metadata.  
Analysis fails Retain error message and the run folder Fiji log(s).  
C2 Source and reference notes  
Implementation sources: app/rbc_workflow.py; app/metadata_browser.py; app/RBC_Linescan_Analyzer2.0.ijm;  
app/extract_linescan_periods_batch_v2.py; app/rbc_app.py; README.md. Inspected from the  
supplied application ZIP.  
Literature listed in the application Measurement Notes (not independently reviewed here): Kleinfeld et al. (1998),  
doi:10.1073/pnas.95.26.15741; Drew et al. (2010), doi:10.1007/s10827-009-0159-1; Chaigneau et al. (2019),  
doi:10.3389/fnins.2019.00644.  
SHIH LAB / RBC LINESCAN ANALYZER 06
