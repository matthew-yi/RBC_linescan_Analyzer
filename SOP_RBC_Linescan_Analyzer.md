# RBC Linescan Analyzer — Simple SOP

## 1. Set up once

1. Unzip **RBC Analyzer - Application.zip**. Keep everything in the extracted folder together.
2. Install **Python 3.10 or newer** from [python.org](https://www.python.org/downloads/) and **Fiji** from [fiji.sc](https://fiji.sc/).
3. Open **First Time Setup.command** on Mac or **First Time Setup.bat** on Windows.
4. Stay connected to the internet and wait for **Python setup complete**.

Already set up on this computer? Skip to step 2.

## 2. Open the app and choose your images

1. Open **Launch RBC Analyzer.command** on Mac or **Launch RBC Analyzer.bat** on Windows.
2. Beside **Original scan folder**, click **Browse…**.
3. Select the experiment folder containing your numbered scan folders. Keep the original Ch3 OME TIFF images and their matching XML files together.

**Example:** For the sample data, select **Ag8 Baseline → L4 Line scans Baseline**. You do not need to collect or sort the files yourself.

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

Select **Add / remove RBC lines**, then:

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

**Important:** Added lines use the existing fitted angle. If that angle clearly does not follow the streaks, adding more lines will not fix it. Flag that image for further checking before using its measurements.

## 5. Export your results

1. After checking every image, click **Finish / export**.
2. If the app takes you to another image, that image still needs review. Check it and click **Save / Next**.
3. When you see **Review complete**, open the new results folder beside your original experiment folder. Its name includes **RBC Analysis** and the run date/time.

Your main files are:

- **RBC_Final_Results.xlsx** — open this in Excel for the final measurements.
- **RBC_Final_Results.csv** — the final measurements in CSV format.
- **RBC_Annotated** — the images with your corrected red lines.

The results include RBC count, flux, apparent speed, and derived lineal density. Check any **REVIEW** or **N/A** speed entries before using speed or density. The workbook’s **Measurement Notes** sheet explains these measurements. Count edits update flux and density; they do not refit speed.

## Stop now and continue later

1. Click **Save** before closing.
2. Next time, launch the app and click **Resume saved review…**.
3. Select **session.json** inside that run’s results folder.

Keep the entire results folder together. Use **Resume saved review…** to continue an existing run; **Run entire folder** starts a new run.

## If something goes wrong

| Problem | Try this |
| --- | --- |
| App will not open | Run **First Time Setup** on this computer and read any error message. |
| No images found | Check that you selected the experiment folder containing the original Ch3 OME TIFF files. |
| Fiji cannot be found | Use **Browse…** beside **Fiji executable** and select the Fiji program. |
| Computer is struggling | On the next run, set **Simultaneous images** to **1**. |
| Final Excel file is missing | Review every image, then click **Finish / export**. |
| Analysis fails | Keep the error message and the run folder’s **fiji.log** or **fiji_worker_N.log** so the problem can be checked. |

**Everyday checklist:** Open app → choose experiment folder → run → check every image → Save / Next → Finish / export → open Excel results.
