# RBC Linescan Analyzer — Simple SOP

**Updated: December 2, 2026**

## 1. Set up once

1. Unzip **RBC Analyzer - Application.zip**. Keep everything in the extracted folder together.
2. Install **Python 3.10 or newer** from [python.org](https://www.python.org/downloads/) and **Fiji** from [fiji.sc](https://fiji.sc/).
3. Open **First Time Setup.command** on Mac or **First Time Setup.bat** on Windows.
4. Stay connected to the internet and wait for **Python setup complete**.

Already set up on this computer? Skip to step 2.

## 2. Open the app and choose your images

1. Open **Launch RBC Analyzer.command** on Mac or **Launch RBC Analyzer.bat** on Windows.
2. Beside **Original scan folder**, click **Browse…**.
3. Select the experiment folder containing your numbered scan folders. Keep the original OME TIFF linescan images (from any channel), matching XML files, and any ENV files together. The ENV files contain extra microscope settings.

**Example:** For the sample data, select **Ag8 Baseline → L4 Line scans Baseline**. You do not need to collect or sort the files yourself. Any numbered channel is supported. If multiple channels are present, the app analyzes each channel image separately; the channel number is included in the results. Choose the images/channels appropriate for your RBC analysis.

## 3. Check the settings and run

| Setting | What to do |
| --- | --- |
| **Fiji executable** | Choose the Fiji program. On Mac, usually `/Applications/Fiji.app/Contents/MacOS/ImageJ-macosx`. On Windows, choose `ImageJ-win64.exe` inside the Fiji folder. |
| **Fallback duration (seconds)** | Used only if scan timing is missing. Enter the actual scan duration if known; do not guess when metadata is missing. |
| **Simultaneous images** | Start with **2**. Use **1** if your computer slows down. |
| **Appearance** | Pick any theme you like. It does not change the results. |

Click **Run entire folder** and wait. Leave the app open. The editor opens automatically when analysis finishes.

## 4. Check each image

The red lines mark the RBC streaks the app counted. Check the entire image from top to bottom. Each RBC streak should have one red line: add missing lines and remove extra ones.

Select **Add / remove RBC lines**, then choose a selection mode:

- **Circle selection** (default): a ring follows your cursor. Use **Circle size** to change its diameter from 8 to 160 screen pixels. Every red line intersecting the ring highlights yellow; right-click removes all highlighted lines. One click on **Undo** restores the entire group.
- **Point selection**: use a small, precise click area instead of a ring. Right-click removes only the nearest line.

Left-click adds one line at the cursor center in either mode. Circle size stays the same on screen when you zoom. The ring and yellow highlight are display guides and are not saved in annotated images.

Then:

| What you want to do | How |
| --- | --- |
| Add a missing line | **Left-click** the RBC streak. |
| Remove an extra line | **Right-click** close to the red line. On Mac, **Control-click** also works. |
| Undo a mistake | Click **Undo**. |
| Move down the image | Scroll with your mouse or trackpad. You can also select **Pan image** and drag. |
| See the whole scan | Click **Fit entire image**. Zoom in again to check details. |
| Make the image easier to see | Adjust **Brightness / Contrast**. This only changes the display. |
| Remove all lines and count manually | Click **Clear, edit manually**, then click each streak. |
| Restore the automatic lines | Click **Revert to original**. This replaces your line edits. |

When the image is correct, click **Save / Next**. Repeat for every image, including images that need no corrections. Use **Previous** to go back.

**Important:** Added lines use the existing fitted angle. If that angle clearly does not follow the streaks, adding more lines will not fix it. Note the image name for further checking before using its measurements.

## 5. Choose what appears in the editor

Click **Metadata** below the **Measurement** panel to open the scan information window.

1. Open the **Display switches** tab. Use **Search** to find a measurement or microscope setting by name or value.
2. Use **Previous page** and **Next page** to browse long lists. Scroll within each page with a mouse, Magic Mouse, trackpad, or the scrollbar.
3. Turn a field’s **Show** switch on to display it in the editor. Turn it off to hide it.
4. Click a value to open its full text. You can select and copy that text.
5. Click **Default fields** to restore the standard display.
6. Open the **Metadata** tab to read the scan’s associated XML file as text. Use **Copy XML** to copy the complete file. This tab follows the image currently open in the editor.
7. Open **Documentation** and choose a document to read the SOP, user guide, measurement notes, validation report, or asset notes. Use **Copy document** if needed. Close the window when done.

**Shown by default:** Date, Time, RBC count, Frame period, Flux, Lineal density, and Velocity. Date and time appear above **LINESCAN TOOLS**; the other values appear in the scrollable **Measurement** panel. Double-click a value in that panel to open it in full.

Your display choices apply to all scans in the same run and are remembered when you resume. Showing or hiding a field changes the display only; it does not change calculations or export columns.

| Field | What it means |
| --- | --- |
| **Date / Time** | When the microscope acquired the scan. Date is year-month-day. Time uses a 24-hour clock: `14:05:30.250` means 2:05:30 PM plus a quarter-second. No timezone is recorded. |
| **RBC count** | Number of red lines currently counted. |
| **Frame period** | Duration of the scan, in seconds. |
| **Flux** | RBC count divided by scan duration, in RBCs/second. |
| **Velocity** | Apparent RBC speed from the fitted streak angle, in mm/second. |
| **Lineal density** | Flux divided by apparent speed, in RBCs/mm. |

The **Display switches** tab also lists available XML, ENV, and TIFF fields. The **Metadata** tab displays the associated XML text separately. **N/A** or **Not available** means the required value or source could not be read. Raw microscope settings may describe other channels or the overview image; they are not extra validated measurements.

Search for **Speed QC** to check any **REVIEW** or **N/A** speed results. In **Documentation**, choose **Measurements and calibration** for formulas and limitations. Count edits update flux and density; they do not refit velocity.

## 6. Export your results

1. After checking every image, click **Finish / export**.
2. If the app takes you to another image, that image still needs review. Check it and click **Save / Next**.
3. When you see **Review complete**, open the new results folder beside your original experiment folder. Its name includes **RBC Analysis** and the run date/time.

Your main files are:

- **RBC_Final_Results.xlsx** — open this in Excel for the final measurements.
- **RBC_Final_Results.csv** — the final measurements in CSV format.
- **RBC_Annotated** — the images with your corrected red lines.

The results include channel number, acquisition date/time, RBC count, flux, apparent speed, and derived lineal density. Check any **REVIEW** or **N/A** speed entries before using speed or density. The workbook’s **Measurement Notes** sheet explains these measurements. Count edits update flux and density; they do not refit speed.

## 7. Stop now and continue later

1. Click **Save** before closing.
2. Next time, launch the app and click **Resume saved review…**.
3. Select **session.json** inside that run’s results folder.

Keep the entire results folder together, including `session.json`, `editor_fields.json`, and any `metadata` folder. Your selected display fields and cached metadata are stored there. Use **Resume saved review…** to continue an existing run; **Run entire folder** starts a new run.

## 8. If something goes wrong

| Problem | Try this |
| --- | --- |
| App will not open | Run **First Time Setup** on this computer and read any error message. |
| No images found | Check that you selected the experiment folder containing the original OME TIFF linescan files. |
| Fiji cannot be found | Use **Browse…** beside **Fiji executable** and select the Fiji program. |
| Computer is struggling | On the next run, set **Simultaneous images** to **1**. |
| Final Excel file is missing | Review every image, then click **Finish / export**. |
| Metadata seems missing | Open **Metadata** and search for the field. Keep matching XML and ENV files with the original scans; older runs may not have every source. |
| Analysis fails | Keep the error message and the run folder’s **fiji.log** or **fiji_worker_N.log** so the problem can be checked. |

**Everyday checklist:** Open app → choose experiment folder → run → check every image → Save / Next → Finish / export → open Excel results.
