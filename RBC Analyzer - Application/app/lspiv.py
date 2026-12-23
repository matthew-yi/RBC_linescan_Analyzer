"""Line-scanning PIV adapted from the supplied LSPIV_longscan_automate.m."""
import csv
import io
import math
import os
import statistics
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from scan_calibration import resolve_calibration
from collect_linescans_updated import is_source_image
from rbc_workflow import _write_workbook, unique_scan_number, scan_number, scan_sort_key, frame_identity, channel_name, image_dimensions
from extract_linescan_periods_batch_v2 import children_named, first_child_named, local_name

# Averaging span, starting-row stride, and lag in scan lines.
PRESETS = {'Capillary': (100, 20, 5), 'Artery': (150, 20, 1), 'Custom': (100, 25, 2)}
FRAME_NAME = re.compile(r'(.+)_Cycle(\d+)_Ch\d+_(\d+)(?:\.ome)?\.tiff?$', re.I)


@dataclass(frozen=True)
class VelocityPoint:
    start_row: int
    velocity: float
    r_squared: float
    status: str
    signed_velocity: float | None = None


def calibration(image):
    """Return the matching PrairieView frame's line period and X scale."""
    return scan_metadata(image)[:2]


def prairieview_metadata(image):
    """Return line period, X scale, and total frame duration from PrairieView."""
    match = FRAME_NAME.fullmatch(image.name)
    candidates = [image.with_suffix('.xml')]
    if match:
        candidates = [image.with_name(match[1] + '.xml')]
        if image.parent.name == 'collected_ome_tif':
            candidates.append(image.parent.parent / 'collected_xml' / candidates[0].name)
    xml = next((path for path in candidates if path.is_file()), None)
    if xml is None:
        return None, None, None
    root = ET.parse(xml).getroot()
    frames = [
        frame for sequence in children_named(root, 'Sequence')
        if not match or sequence.get('cycle', '').lstrip('0') == match[2].lstrip('0')
        for frame in children_named(sequence, 'Frame')
        if not match or frame.get('index', '').lstrip('0') == match[3].lstrip('0')
    ]
    if len(frames) != 1:
        return None, None, None

    def positive(value):
        try:
            number = float(value)
        except (ValueError, TypeError):
            return None
        return number if math.isfinite(number) and number > 0 else None

    period, scale, duration = None, None, None
    for element in (root, frames[0]):
        shard = first_child_named(element, 'PVStateShard')
        if shard is None:
            continue
        for value in children_named(shard, 'PVStateValue'):
            if value.get('key') == 'scanLinePeriod':
                period = positive(value.get('value')) or period
            if value.get('key') == 'framePeriod':
                duration = positive(value.get('value')) or duration
            if value.get('key') == 'micronsPerPixel':
                for axis in value:
                    if local_name(axis.tag) == 'IndexedValue' and axis.get('index') == 'XAxis':
                        scale = positive(axis.get('value')) or scale
    return period, scale, duration


def scan_metadata(image, settings=(None, None, False)):
    """Get calibrated seconds/line, micrometers/pixel and duration."""
    try:
        period, scale, duration = prairieview_metadata(image)
    except (OSError, ET.ParseError):
        period = scale = duration = None
    return resolve_calibration(image, period, scale, duration, settings)[:3]


def load_scan(image):
    """Read the full TIFF into memory so analysis does not reopen a network file."""
    import numpy as np
    from PIL import Image

    if is_source_image(Path(image).name):
        raise ValueError('Choose the matching OME-TIFF linescan. The ChSource TIFF is a reference image.')
    with Image.open(io.BytesIO(Path(image).read_bytes())) as tif:
        if tif.n_frames != 1 or tif.mode not in ('L', 'I', 'F', 'I;16', 'I;16L', 'I;16B'):
            raise ValueError('Choose a single-page grayscale linescan TIFF with time running down the rows.')
        return np.array(tif)


def validate_settings(shape, settings):
    first_column, last_column, span, stride, lag = settings
    height, width = shape
    if width < 5 or not 1 <= first_column < last_column <= width:
        raise ValueError(f'Choose at least two columns within 1–{width} in an image at least five pixels wide.')
    if min(span, stride, lag) < 1 or height - lag - span < stride:
        raise ValueError('The scan needs at least lag + averaging span + stride rows, with positive settings.')


def analyze(image, first_column, last_column, span, stride, lag, *, lines=None, diagnostics=None):
    """Compute speed magnitude and optionally retain data for the MATLAB-style figures."""
    import numpy as np
    from scipy.optimize import least_squares

    lines = np.array(load_scan(image) if lines is None else lines, dtype=float)
    validate_settings(lines.shape, (first_column, last_column, span, stride, lag))
    width = lines.shape[1]
    if not np.isfinite(lines).all():
        raise ValueError('The image contains nonfinite intensities.')

    lines -= lines.mean(axis=0)
    scene = np.fft.rfft(lines[:-lag], axis=1)
    template = np.zeros_like(lines[lag:])
    roi = slice(first_column - 1, last_column)
    template[:, roi] = lines[lag:, roi]
    test = np.fft.rfft(template, axis=1)
    weight = np.sqrt(abs(scene)) * np.sqrt(abs(test))
    cross = np.divide(scene * test.conj(), weight, out=np.zeros_like(scene), where=weight > 0)
    correlation = np.fft.irfft(cross, n=width, axis=1)
    x = np.arange(1, width + 1)
    midpoint = (width + 1) // 2
    max_shift = midpoint - 1
    lower_center, upper_center = width / 2 - max_shift, width / 2 + max_shift
    search = (x >= midpoint - max_shift) & (x <= midpoint + max_shift)
    # Use MATLAB's fitted-center reference, including its half-pixel offset for odd widths.
    zero_shift = width / 2 + 1

    def fit_peak(profile):
        peak = profile.max()
        if peak <= 0 or np.ptp(profile) <= np.finfo(float).eps * peak:
            return math.nan, math.nan
        y = profile / peak
        center = np.clip(x[np.argmax(np.where(search, y, 0))], lower_center, upper_center)

        def residual(p):
            amplitude, mean, sigma, baseline = p
            return amplitude * np.exp(-((x - mean) / sigma) ** 2) + baseline - y

        fit = least_squares(residual, [1, center, 10, .1],
                            bounds=([0, lower_center, 1e-6, 0], [1e9, upper_center, 100, 1]))
        if not fit.success or fit.x[0] <= np.finfo(float).eps:
            return math.nan, math.nan
        if diagnostics is not None:
            diagnostics['peak'] = (x - zero_shift, y, residual(fit.x) + y)
        return float((fit.x[1] - zero_shift) / lag), float(1 - np.sum(fit.fun**2) / np.sum((y - y.mean())**2))

    # The MATLAB script starts at one-based stride and sums span + 1 rows.
    rows = range(stride, len(correlation) - span + 1, stride)
    fits = [fit_peak(np.fft.fftshift(correlation[row - 1:row + span].sum(axis=0))) for row in rows]
    velocity = np.array([fit[0] for fit in fits])
    bad = np.zeros(len(rows), dtype=bool)
    window = int(500 / stride + .5)
    if window >= 2:
        for start in range(len(rows) - window):
            segment = velocity[start:start + window]
            finite = np.isfinite(segment)
            if finite.sum() >= 2:
                data = segment[finite]
                bad[start:start + window] |= finite & (abs(segment - data.mean()) > 3 * data.std(ddof=1))
    if diagnostics is not None:
        diagnostics['correlation'] = np.fft.fftshift(correlation, axes=1)
    return [
        VelocityPoint(row, abs(value), quality, 'fit_failed' if not math.isfinite(value)
                      else 'outlier' if flagged else 'accepted', value)
        for row, (value, quality), flagged in zip(rows, fits, bad)
    ]


@dataclass(frozen=True)
class ColumnQC:
    selected: tuple[int, int]
    suggested: tuple[int, int] | None
    suggested_speed: float | None
    max_change_percent: float | None
    worst_bounds: tuple[int, int] | None
    tested: int
    attempted: int
    flag: str


def suggest_columns(lines):
    """Suggest the longest contiguous region with substantial temporal contrast."""
    import numpy as np

    # The percentile spread is insensitive to isolated bright or dark pixels.
    low, high = np.percentile(lines, (10, 90), axis=0)
    contrast = high - low
    reference = float(np.percentile(contrast, 75))
    if not math.isfinite(reference) or reference <= 0:
        return None
    usable = contrast >= .25 * reference
    # A sharp drop at an acquisition edge can indicate an incomplete edge column.
    if len(contrast) >= 5:
        if contrast[0] < .7 * np.median(contrast[1:4]):
            usable[0] = False
        if contrast[-1] < .7 * np.median(contrast[-4:-1]):
            usable[-1] = False
    changes = np.flatnonzero(np.diff(np.r_[False, usable, False]))
    regions = [(int(first + 1), int(stop)) for first, stop in zip(changes[::2], changes[1::2])]
    regions = [region for region in regions if region[1] - region[0] + 1 >= 5]
    if not regions:
        return None
    return max(regions, key=lambda region: (
        region[1] - region[0] + 1, float(np.mean(contrast[region[0] - 1:region[1]]))))


def assess_columns(lines, settings, points):
    """Re-run the same correlation method with suggested and nearby column bounds."""
    import numpy as np

    first, last, span, stride, lag = settings
    selected = first, last
    suggested = suggest_columns(lines)
    width = lines.shape[1]
    baseline = summarize(points)[0]
    speeds = {selected: baseline}

    def measure(bounds):
        if bounds not in speeds:
            try:
                result = analyze(None, *bounds, span, stride, lag, lines=lines)
                speeds[bounds] = summarize(result)[0]
            except (ValueError, RuntimeError, np.linalg.LinAlgError):
                speeds[bounds] = None
        return speeds[bounds]

    suggested_speed = measure(suggested) if suggested is not None else None
    alternatives = {(first + offset, last) for offset in (-2, -1, 1, 2)}
    alternatives.update((first, last + offset) for offset in (-2, -1, 1, 2))
    alternatives = sorted((a, b) for a, b in alternatives if 1 <= a < b <= width)
    velocities = [(bounds, measure(bounds)) for bounds in alternatives]
    successful = [(bounds, speed) for bounds, speed in velocities if speed is not None]
    maximum = None
    worst = None
    flag = 'Review'
    if baseline is not None and successful:
        worst, velocity = max(successful, key=lambda item: abs(item[1] - baseline))
        difference = abs(velocity - baseline)
        if baseline > 0:
            maximum = 100 * difference / baseline
        if difference > .1 * baseline:
            flag = 'Yes'
        elif len(successful) == len(alternatives):
            flag = 'No'
    return ColumnQC(selected, suggested, suggested_speed, maximum, worst,
                    len(successful), len(alternatives), flag)


def velocity_conversion_factor(line_period, microns_per_pixel):
    """Convert pixels per scan line to mm/s with PrairieView calibration."""
    if not line_period or not microns_per_pixel:
        return None
    return microns_per_pixel / line_period / 1000


def export_csv(destination, image, points, settings, period, scale, *, pulse=None):
    first, last, span, stride, lag = settings
    factor = velocity_conversion_factor(period, scale)
    if pulse is None:
        pulse = estimate_pulse(points, period)
    identity = scan_identity_columns(image)
    with Path(destination).open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(['scan_number', 'image', 'first_column', 'last_column', 'averaging_span_rows', 'stride_rows',
                         'lag_rows', 'start_row', 'time_s', 'line_period_s', 'um_per_pixel',
                         'velocity_px_per_line', 'velocity_mm_per_s', 'r_squared', 'status', 'correlation_sign', 'pulse_peak', 'px_per_um',
                         'velocity_conversion_multiplier', 'cycle', 'frame', 'channel', 'channel_name'])
        for point in points:
            valid = math.isfinite(point.velocity)
            signed = point.signed_velocity if point.signed_velocity is not None else point.velocity
            sign = ('negative' if signed < 0 else 'positive' if signed > 0 else 'zero') if valid else ''
            writer.writerow([scan_number(image), image.name, first, last, span, stride, lag, point.start_row,
                             (point.start_row - 1) * period if period else '', period, scale,
                             point.velocity if valid else '',
                             point.velocity * factor if valid and factor is not None else '',
                             point.r_squared if valid else '', point.status, sign,
                             '' if pulse.peak_rows is None else int(point.start_row in pulse.peak_rows),
                             1 / scale if scale else '', scale, *identity])


def results_parent(scans, selected_folder):
    """Place results beside the common Line scans folder when one can be identified."""
    collection_folders = set()
    for path in scans:
        collection = next((folder for folder in path.parents
                           if folder.name.casefold() in ('line scans', 'linescans')), None)
        if collection is not None:
            collection_folders.add(collection)
    if len(collection_folders) == 1:
        return collection_folders.pop().parent
    return selected_folder


def discover_scans(folder):
    """Find PrairieView linescan TIFFs or grayscale TIFF candidates in numbered folders."""
    def raise_read_error(error):
        raise error

    candidates = []
    for directory, subdirs, names in os.walk(folder, onerror=raise_read_error):
        subdirs[:] = [name for name in subdirs
                      if name.lower() != 'references' and not name.startswith('LSPIV Results ')]
        parent = Path(directory)
        tiffs = [parent / name for name in names
                 if Path(name).suffix.lower() in ('.tif', '.tiff') and not is_source_image(name)]
        scans = [path for path in tiffs if FRAME_NAME.fullmatch(path.name)]
        candidates.extend(scans or [path for path in tiffs if scan_number(path) or parent == folder])
    return sorted(candidates, key=scan_sort_key)


def summarize(points):
    accepted = [point.signed_velocity if point.signed_velocity is not None else point.velocity
                for point in points if point.status == 'accepted']
    if not accepted:
        return None, None, None, 'No accepted estimates'
    mean = abs(statistics.mean(accepted))
    sd = statistics.stdev(accepted) if len(accepted) > 1 else 0.0
    ratio = sd / mean if mean else None
    flag = 'SD > 20% of mean' if sd > .2 * mean else 'OK'
    return mean, sd, ratio, flag


@dataclass(frozen=True)
class PulseEstimate:
    peak_rows: frozenset[int] | None
    bpm: float | None
    qc: str


def estimate_pulse(points, line_period):
    """Estimate rate from regularly spaced peaks in accepted speed estimates."""
    if not line_period or not math.isfinite(line_period) or line_period <= 0:
        return PulseEstimate(None, None, 'REVIEW: Missing scan line timing')
    if len(points) < 4:
        return PulseEstimate(None, None, 'REVIEW: Too few velocity estimates')

    import numpy as np
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import find_peaks

    rows = np.array([point.start_row for point in points])
    step = np.diff(rows)
    dt = step[0] * line_period
    if dt <= 0 or dt > .02 or np.any(step != step[0]):
        return PulseEstimate(None, None, 'REVIEW: Insufficient or uneven time sampling')

    values = np.array([point.velocity if point.status == 'accepted' else np.nan for point in points])
    valid = np.flatnonzero(np.isfinite(values))
    if len(valid) < 4:
        return PulseEstimate(None, None, 'REVIEW: Too few accepted estimates')

    # Split at longer gaps and interpolate only one or two rejected points.
    breaks = np.flatnonzero(np.diff(valid) > 3) + 1
    groups = np.split(valid, breaks)
    peak_rows = set()
    intervals = []
    for group in groups:
        if len(group) < 4:
            continue
        indices = np.arange(group[0], group[-1] + 1)
        signal = gaussian_filter1d(np.interp(indices, group, values[group]), sigma=.008 / dt)
        low, high = np.percentile(signal, (10, 90))
        if high <= low or high - low <= 1e-9 * max(abs(high), 1.0):
            continue
        peaks, _ = find_peaks(signal, prominence=.25 * (high - low), distance=math.ceil(.06 / dt))
        observed = indices[peaks]
        observed = observed[np.isfinite(values[observed])]
        peak_rows.update(rows[observed].tolist())
        intervals.extend(np.diff(observed) * dt)

    return assess_pulse(frozenset(peak_rows), intervals,
                        bool(len(breaks)) or len(valid) < .8 * len(points))


def assess_pulse(peaks, intervals, incomplete):
    if len(intervals) < 3:
        return PulseEstimate(peaks, None, 'REVIEW: Fewer than three peak intervals')
    interval = float(statistics.median(intervals))
    bpm = 60 / interval
    if interval < .06 - 1e-9 or any(abs(gap - interval) > .2 * interval for gap in intervals):
        return PulseEstimate(peaks, bpm, 'REVIEW: Inconsistent peak spacing')
    if interval > .30:
        return PulseEstimate(peaks, bpm, 'REVIEW: Slow peak spacing')
    if incomplete:
        return PulseEstimate(peaks, bpm, 'REVIEW: Gaps in velocity trace')
    return PulseEstimate(peaks, bpm, 'OK')


def review_pulse(points, peak_rows, line_period):
    """Update count, interval-based rate, and QC from manually selected points."""
    peaks = frozenset(peak_rows)
    if not line_period or not math.isfinite(line_period) or line_period <= 0:
        return PulseEstimate(peaks, None, 'REVIEW: Missing scan line timing')
    accepted = [(i, point.start_row) for i, point in enumerate(points)
                if point.status == 'accepted' and math.isfinite(point.velocity)]
    intervals = []
    previous = peak = None
    incomplete = len(accepted) < .8 * len(points)
    for index, row in accepted:
        if previous is not None and index - previous > 3:
            incomplete = True
            peak = None
        previous = index
        if row in peaks:
            if peak is not None:
                intervals.append((row - peak) * line_period)
            peak = row
    return assess_pulse(peaks, intervals, incomplete)


def beats_per_second(pulse, duration):
    if pulse.peak_rows is None or duration is None or not math.isfinite(duration) or duration <= 0:
        return None
    return len(pulse.peak_rows) / duration


HEADERS = ['Linescan #', 'Linescan Name', 'Unique Identifier',
           'Velocity (pixels/scan)', 'Standard Deviation (pixels/scan)',
           'Pixel-to-Micron Ratio (px/µm)', 'Velocity (mm/s)', 'Standard Deviation (mm/s)',
           'SD Over 20% of Mean?', 'Heartbeats Detected', 'Heartbeats per Second',
           'Selected First Column', 'Selected Last Column', 'Suggested First Column',
           'Suggested Last Column', 'Suggested Velocity (pixels/scan)', 'Suggested Velocity (mm/s)',
           'Suggested vs Selected Change (%)', 'Suggested Difference Over 10%?',
           'Max Boundary Change (%)', 'Worst First Column', 'Worst Last Column',
           'Boundary Tests Completed', 'Boundary Tests Attempted', 'Boundary Sensitivity Over 10%?', 'Cycle', 'Frame', 'Channel', 'Channel Name', 'Image Width (pixels)', 'Image Height (pixels)', 'Spatial Resolution (µm/pixel)', 'Temporal Resolution (ms/line)']


def export_summary(output, rows):
    table = [HEADERS]
    for row in rows:
        scan, image, _, mean_px, sd_px, mean_mm, sd_mm, _, flag = row[:9]
        identifier = unique_scan_number(image)
        if identifier is None:
            prefix = re.match(r'(\d+)_', image)
            identifier = prefix[1] if prefix else None
        sd_flag = None if mean_px is None or sd_px is None else ('Yes' if flag == 'SD > 20% of mean' else 'No')
        qc = row[18] if len(row) > 18 else None
        if qc is None:
            column_values = [None] * 14
        else:
            factor = velocity_conversion_factor(row[16], 1 / row[17] if row[17] else None)
            suggested_mm = qc.suggested_speed * factor if factor and qc.suggested_speed is not None else None
            suggestion_change, suggestion_flag = None, None
            if mean_px is not None and qc.suggested_speed is not None:
                delta = abs(qc.suggested_speed - mean_px)
                suggestion_change = 100 * delta / mean_px if mean_px > 0 else None
                suggestion_flag = 'Yes' if delta > .1 * mean_px else 'No'
            column_values = [*qc.selected, *(qc.suggested or (None, None)), qc.suggested_speed, suggested_mm,
                             suggestion_change, suggestion_flag, qc.max_change_percent, *(qc.worst_bounds or (None, None)),
                             qc.tested, qc.attempted, qc.flag]
        table.append([scan, image, identifier, mean_px, sd_px, row[17], mean_mm, sd_mm,
                      sd_flag, row[11], row[15], *column_values,
                      *(row[19] if len(row) > 19 else scan_identity_columns(Path(row[2]))),
                      *(row[20] if len(row) > 20 else image_dimensions(Path(row[2]))),
                      1 / row[17] if row[17] else None, row[16] * 1000 if row[16] else None])
    _write_workbook(output / 'lineScanData.xlsx', [('LSPIV Summary', table, 1)])


def scan_identity_columns(image):
    cycle, channel, frame = frame_identity(image)
    name = None
    match = FRAME_NAME.fullmatch(image.name)
    if match:
        xml = image.with_name(match[1] + '.xml')
        if image.parent.name == 'collected_ome_tif' and not xml.is_file():
            xml = image.parent.parent / 'collected_xml' / xml.name
        try:
            name = channel_name(ET.parse(xml).getroot(), image.name)
        except (OSError, ET.ParseError):
            pass
    return cycle, frame, channel, name


def summary_row(image, points, period, scale, *, pulse=None, duration=None, column_qc=None, dimensions=None):
    if pulse is None:
        pulse = estimate_pulse(points, period)
    mean, sd, ratio, flag = summarize(points)
    factor = velocity_conversion_factor(period, scale)
    return [scan_number(image), image.name, str(image), mean, sd,
            mean * factor if mean is not None and factor else None,
            sd * factor if sd is not None and factor else None,
            ratio * 100 if ratio is not None else None, flag,
            sum(point.status == 'accepted' for point in points), len(points),
            len(pulse.peak_rows) if pulse.peak_rows is not None else None, pulse.bpm, pulse.qc,
            duration, beats_per_second(pulse, duration), period, 1 / scale if scale else None, column_qc, scan_identity_columns(image), dimensions if dimensions is not None else image_dimensions(image)]
