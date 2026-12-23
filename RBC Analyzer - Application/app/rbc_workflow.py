"""Shared collection, Fiji bridge, and review persistence for the desktop app."""
from __future__ import annotations
import csv
from datetime import datetime, timedelta
from collections import Counter
import hashlib
import json
import math
import re
import shutil
import zipfile
from xml.sax.saxutils import escape
import xml.etree.ElementTree as ET
from pathlib import Path, PurePath
from scan_calibration import resolve_calibration
from collect_linescans_updated import collect_linescans, is_linescan_image, is_source_image, image_channel
from extract_linescan_periods_batch_v2 import extract_frame_level_values, sort_rows, write_rows, local_name


def natural_key(value):
    return tuple((0, int(p)) if p.isdigit() else (1, p.lower()) for p in re.split(r'(\d+)', str(value)))


def image_dimensions(path):
    """Read original pixel dimensions from the TIFF header without loading pixels."""
    from PIL import Image
    try:
        with Image.open(path) as image:
            return image.size
    except (OSError, ValueError):
        return None, None


def scan_number(image):
    """Read a numbered folder or a Segment N acquisition folder."""
    path = Path(image)
    if path.parent.name.isdecimal():
        return path.parent.name
    prefix = path.name.split('_LineScan-', 1)[0] if '_LineScan-' in path.name else ''
    for value in (prefix, path.parent.name):
        match = re.search(r'(?:^|_)\d+$|\bSegment\s+(\d+)$', value, re.I)
        if match:
            return match.group(1) or match.group().lstrip('_')
    return None


def frame_identity(image):
    match = re.search(r'_Cycle(\d+)_Ch(\d+)_(\d+)', Path(image).name, re.I)
    return tuple(map(int, match.groups())) if match else (None, None, None)


def scan_sort_key(image):
    path = Path(image)
    cycle, channel, frame = frame_identity(path)
    number = scan_number(path)
    acquisition = re.split(r'_Cycle', path.name, maxsplit=1, flags=re.I)[0]
    return (int(number) if number else math.inf, natural_key(acquisition),
            cycle or 0, frame or 0, channel or 0, natural_key(path))


def channel_name(root, image):
    cycle, channel, frame = frame_identity(image)
    for sequence in root.iter():
        if local_name(sequence.tag) != 'Sequence' or sequence.get('cycle', '').lstrip('0') != str(cycle):
            continue
        for node in sequence:
            if local_name(node.tag) != 'Frame' or node.get('index', '').lstrip('0') != str(frame):
                continue
            for file in node:
                if local_name(file.tag) == 'File' and file.get('channel', '').lstrip('0') == str(channel):
                    return file.get('channelName')
    return None


def acquisition_metadata(root, image):
    """Read acquisition clock from PrairieView XML, never filesystem timestamps.

    PrairieView dates are month/day/year. No timezone is supplied by these files.
    Sequence time is more precise than PVScan date; relative time locates frames.
    """
    result = {'acquisition_date': '', 'acquisition_time': ''}
    raw = root.get('date', '').strip()
    start = None
    for fmt in ('%m/%d/%Y %I:%M:%S %p', '%m/%d/%Y %H:%M:%S', '%Y-%m-%dT%H:%M:%S'):
        try:
            start = datetime.strptime(raw, fmt)
            break
        except ValueError:
            pass
    if start is None:
        return result
    match = re.search(r'_Cycle(\d+)_Ch\d+_(\d+)', image)
    sequences = [n for n in root.iter() if local_name(n.tag) == 'Sequence']
    if match:
        sequences = [n for n in sequences if n.get('cycle', '').isdigit() and int(n.get('cycle')) == int(match[1])]
    if len(sequences) == 1:
        seq = sequences[0]
        raw_time = seq.get('time', '').strip()
        if raw_time:
            try:
                start = datetime.combine(start.date(), datetime.fromisoformat('2000-01-01T' + raw_time).time())
            except ValueError:
                pass
        frames = [n for n in seq if local_name(n.tag) == 'Frame']
        selected = [n for n in frames if match and n.get('index', '').isdigit() and int(n.get('index')) == int(match[2])]
        if len(selected) == 1 and frames:
            try:
                offset = float(selected[0].get('relativeTime', '0')) - float(frames[0].get('relativeTime', '0'))
                if math.isfinite(offset) and offset >= 0:
                    start += timedelta(seconds=offset)
            except (ValueError, OverflowError):
                pass
    result.update(acquisition_date=start.date().isoformat(), acquisition_time=start.time().isoformat())
    return result


def restore_acquisition_metadata(records, output):
    """Backfill older sessions from their portable collected XML copies."""
    for rec in records:
        if 'image_width' not in rec or 'image_height' not in rec:
            rec['image_width'], rec['image_height'] = image_dimensions(Path(output) / 'collected_ome_tif' / rec['image'])
        if rec.get('acquisition_date') and rec.get('acquisition_time') and 'channel_name' in rec:
            continue
        xml = Path(output) / 'collected_xml' / (rec['image'].split('_Cycle')[0] + '.xml')
        try:
            root = ET.parse(xml).getroot()
            rec.update(acquisition_metadata(root, rec['image']))
            rec['channel_name'] = channel_name(root, rec['image'])
        except (OSError, ET.ParseError):
            pass


def acquisition_columns(rec):
    return {'Acquisition Date': rec.get('acquisition_date') or 'N/A',
            'Acquisition Time': rec.get('acquisition_time') or 'N/A'}


def unique_scan_number(image):
    """Acquisition ID after date/time, before cycle/channel/frame suffixes."""
    match = re.search(r'LineScan-[^_]+-(\d+)(?=_Cycle|(?:\.ome)?\.tiff?$|$)', Path(image).name, re.I)
    return match[1] if match else None


def discover_flux_images(source):
    """Find the same raw or collected scan files used by Flux preparation."""
    images = [p for p in source.rglob('*') if p.is_file() and is_linescan_image(p.name)]
    raw = [p for p in images if p.name.lower().startswith('linescan-')]
    if raw:
        return raw
    if images:
        return images
    return [p for p in source.iterdir() if p.is_file()
            and p.suffix.lower() in ('.tif', '.tiff') and not is_source_image(p.name)]


def prepare(source: Path, output: Path, log=print, *, channels=None, calibration_settings=(None, None, False)):
    source, output = source.resolve(), output.resolve()
    if source == output or source.is_relative_to(output):
        raise ValueError('Output must not contain the source folder.')
    folders = {name: output / name for name in ('collected_ome_tif', 'collected_xml', 'collected_source_tif', 'RBC_Annotated', 'previews', 'detections', 'analysis_input')}
    for folder in folders.values():
        folder.mkdir(parents=True, exist_ok=True)
    files = [p for p in source.rglob('*') if p.is_file() and not p.is_relative_to(output)]
    images = [p for p in files if is_linescan_image(p.name)]
    collected_sources = {}
    raw_images = any(p.name.lower().startswith('linescan-') for p in images)
    if raw_images:
        # Use the original collector, then consume its numbered images and XML.
        collected_sources = collect_linescans(source, output_dir=output, log=log, channels=channels)
        images = [p for p in collected_sources if p.parent == folders['collected_ome_tif']]
        files = []  # The collector has already copied XML and overview source TIFF files.
    if not images and not raw_images:
        # Also accept a previously collected image folder.
        images = [p for p in source.iterdir() if p.is_file() and p.name.lower().endswith(('.tif', '.tiff')) and not is_source_image(p.name)]
    if channels is not None:
        images = [p for p in images if image_channel(p.name) in channels]
    if not images:
        raise ValueError('No TIFF linescans found in the selected folder or selected channels.')
    used = set()
    records, timing = [], []
    copied_xml = {}
    for image in sorted(images, key=scan_sort_key):
        name = image.name if image in collected_sources or source == image.parent and re.match(r'\d+_', image.name) else f'{image.parent.name}_{image.name}'
        if name in used:
            name = hashlib.sha256(str(image.relative_to(source)).encode()).hexdigest()[:10] + '_' + name
        used.add(name)
        target = folders['collected_ome_tif'] / name
        if image != target:
            shutil.copyfile(image, target)
        # Native TIFF opening avoids Bio-Formats' interactive OME importer in headless Fiji.
        shutil.copyfile(image, folders['analysis_input'] / f'{len(records)}.tif')
        scan_base = image.name.split('_Cycle')[0]
        candidates = [image.parent / (scan_base + '.xml')]
        if image.parent.name == 'collected_ome_tif':
            candidates.append(image.parent.parent / 'collected_xml' / (scan_base + '.xml'))
        xml = next((p for p in candidates if p.exists()), None)
        acquired = {}
        meta = [-1.0] * 4
        if xml:
            try:
                tree = ET.parse(xml)
                acquired = acquisition_metadata(tree.getroot(), image.name)
                acquired['channel_name'] = channel_name(tree.getroot(), image.name)
                frames = [f for s in tree.getroot().iter() if local_name(s.tag) == 'Sequence' for f in list(s) if local_name(f.tag) == 'Frame']
                match = re.search(r'_Cycle(\d+)_Ch\d+_(\d+)', image.name)
                if match:
                    cycle, index = map(int, match.groups())
                    frames = [f for s in tree.getroot().iter() if local_name(s.tag) == 'Sequence' and int(s.get('cycle', '0')) == cycle for f in list(s) if local_name(f.tag) == 'Frame' and int(f.get('index', '0')) == index]
                if len(frames) != 1:
                    raise ValueError('Could not identify a unique metadata frame')
                values = {v.get('key'): v for v in frames[0].iter() if local_name(v.tag) == 'PVStateValue'}
                for i, key in ((0, 'framePeriod'), (1, 'scanLinePeriod')):
                    if key in values:
                        meta[i] = float(values[key].get('value', '-1'))
                # Scale may be inherited from the global state shard.
                scale_nodes = [n for shard in list(tree.getroot()) if local_name(shard.tag) == 'PVStateShard' for n in shard.iter()] + list(frames[0].iter())
                for node in scale_nodes:
                    if local_name(node.tag) == 'PVStateValue' and node.get('key') == 'micronsPerPixel':
                        for axis in node:
                            if axis.get('index') == 'XAxis':
                                meta[2] = float(axis.get('value', '-1'))
                length = next((float(n.get('lineLength')) for n in tree.getroot().iter() if n.get('lineLength')), -1)
                if length > 0 and meta[2] > 0:
                    meta[3] = length * meta[2]
            except (ValueError, ET.ParseError) as exc:
                log(f'Metadata warning for {image.name}: {exc}; missing values use fallback / N/A.')
            if xml not in copied_xml:
                xml_name = name.split('_Cycle')[0] + '.xml'
                xml_target = folders['collected_xml'] / xml_name
                if xml != xml_target:
                    shutil.copyfile(xml, xml_target)
                copied_xml[xml] = xml_target
                try:
                    timing.extend(extract_frame_level_values(xml_target))
                except ValueError as exc:
                    log(str(exc))
        period, scale, duration, line_source, scale_source = resolve_calibration(
            target, meta[1], meta[2], meta[0], calibration_settings)
        meta[:3] = [duration or -1, period or -1, scale or -1]
        acquired.update(line_calibration_source=line_source, spatial_calibration_source=scale_source)
        if duration:
            acquired['duration_source'] = 'frame metadata' if line_source == 'PrairieView XML' else line_source
        record = dict(image=name, source=str(collected_sources.get(image, image)), meta=meta, channel=image_channel(name), angle=0, peaks=[], automatic_peaks=[], reviewed=False)
        record.update(acquired)
        record['image_width'], record['image_height'] = image_dimensions(target)
        # Preserve the PrairieView environment alongside the collected XML.
        original = Path(record['source'])
        original_env = original.parent / (original.name.split('_Cycle')[0] + '.env')
        env_dir = output / 'collected_env'
        env_dir.mkdir(exist_ok=True)
        env_candidates = [original_env, image.parent.parent/'collected_env'/(scan_base+'.env')]
        env = next((p for p in env_candidates if p.is_file()), None)
        if env:
            env_target = env_dir / (name.split('_Cycle')[0] + '.env')
            if env.resolve() != env_target.resolve():
                shutil.copyfile(env, env_target)
        records.append(record)
    for src in files:
        if is_source_image(src.name):
            name = f'{src.parent.name}_{src.name}'
            dest = folders['collected_source_tif'] / name
            if dest.exists():
                dest = dest.with_name(hashlib.sha256(str(src).encode()).hexdigest()[:10] + '_' + name)
            shutil.copyfile(src, dest)
    write_rows(output / 'linescan_periods_batch.tsv', sort_rows(timing), minimal=False)
    return records


def ij_string(value):
    return json.dumps(value.as_posix() if isinstance(value, PurePath) else str(value), ensure_ascii=False)


def build_macro(records, output: Path, fallback: float, indices=None, completion_name='complete.txt',
                *, adaptive_peaks=False, count_profiles=False, evidence_recovery=None):
    original = Path(__file__).with_name('RBC_Linescan_Analyzer2.0.ijm').read_text(encoding='utf-8-sig')
    if evidence_recovery is None:
        evidence_recovery = not (adaptive_peaks or count_profiles)
    if adaptive_peaks:
        original = original.replace('var ADAPT_CROWDED_SCANS = false;', 'var ADAPT_CROWDED_SCANS = true;', 1)
    if count_profiles:
        original = original.replace('var USE_COUNT_PROFILES = false;', 'var USE_COUNT_PROFILES = true;', 1)
    if not evidence_recovery:
        original = original.replace('var USE_EVIDENCE_RECOVERY = true;', 'var USE_EVIDENCE_RECOVERY = false;', 1)
    start = original.find('macro "RBC Linescan Analyzer2.0"')
    end = original.find('function runSingleMode()', start + 1)
    if not 0 <= start < end:
        raise ValueError('The Fiji analyzer macro is missing its expected entry points. Use the macro supplied with this app.')
    commands = ['setBatchMode(true);']
    for n in range(len(records)) if indices is None else indices:
        rec = records[n]
        image = output / 'analysis_input' / f'{n}.tif'
        stem = str(n)
        commands.extend([
            f'open({ij_string(image)});',
            'if (nSlices>1) exit("Multi-plane TIFF detected. Split into individual 2D linescans before analysis.");',
        ])
        if 'analysis_columns' in rec:
            first, last = rec['analysis_columns']
            commands.extend([
                f'if (getWidth()<{last}) exit("Column selection exceeds image width.");',
                f'makeRectangle({first - 1}, 0, {last - first + 1}, getHeight()); run("Crop"); run("Select None");',
            ])
        commands.extend([
            'imgID=getImageID();',
            'run("Duplicate...", "title=_preview_"); run("8-bit");',
            f'saveAs("PNG", {ij_string(output / "previews" / (stem + ".png"))}); close();',
            'lastAngleDeg=0; lastPeakCount=0; lastPeakRows=newArray(1); lastPeakRows[0]=-1; lastQCString="OK";',
            'count=detectRBCLines(imgID, true);',
            f'saveAs("Tiff", {ij_string(output / "RBC_Annotated" / (rec["image"] + "_annotated.tif"))}); close();',
            'text=""+lastAngleDeg+"\\n"+lastQCString+"\\n";',
            'if (USE_COUNT_PROFILES) text=text+"PROFILE:"+lastCountProfile+","+lastFirstPassCount+","+lastProbeCount+"\\n";',
            'if (USE_EVIDENCE_RECOVERY) text=text+"RECOVERY:"+lastRecoveryMethod+","+lastFirstPassCount+"\\n";',
            'for (p=0;p<lastPeakCount;p++) text=text+lastPeakRows[p]+"\\n";',
            f'File.saveString(text, {ij_string(output / "detections" / (stem + ".txt"))});',
        ])
        if rec['meta'][0] <= 0:
            rec['meta'][0] = fallback
            rec['duration_source'] = 'manual fallback'
        else:
            rec.setdefault('duration_source', 'frame metadata')
    commands.extend([f'File.saveString("complete", {ij_string(output / completion_name)});', 'setBatchMode(false);'])
    original = original.replace('showMessage("Image is blank."); return 0;', 'lastQCString="BLANK IMAGE"; return 0;')
    return original[:start] + '\n'.join(commands) + '\n' + original[end:]


def import_detections(records, output):
    originals = output / 'original_annotations'
    originals.mkdir(exist_ok=True)
    for n, rec in enumerate(records):
        lines = (output / 'detections' / f'{n}.txt').read_text().splitlines()
        detections = lines[2:]
        if detections and detections[0].startswith('PROFILE:'):
            profile, first_pass, probe = detections.pop(0)[len('PROFILE:'):].split(',')
            rec.update(count_profile=profile, first_pass_count=int(first_pass), permissive_peak_count=int(probe))
        if detections and detections[0].startswith('RECOVERY:'):
            method, first_pass = detections.pop(0)[len('RECOVERY:'):].split(',')
            rec.update(recovery_method=method, first_pass_count=int(first_pass))
        rec.update(angle=float(lines[0]), qc=lines[1], peaks=[float(x) for x in detections])
        rec['automatic_peaks'] = rec['peaks'].copy()
        annotation = output / 'RBC_Annotated' / (rec['image'] + '_annotated.tif')
        original = originals / annotation.name
        if annotation.exists() and not original.exists():
            shutil.copyfile(annotation, original)
    save_session(records, output)


SPEED_METHOD = 'Apparent speed from whole-image streak angle; scanner-motion correction not applied'


def finite_number(value):
    try:
        number=float(value)
    except (TypeError,ValueError,OverflowError):
        return None
    return number if math.isfinite(number) else None


def streak_slope(rec):
    angle=finite_number(rec.get('angle'))
    return math.tan(math.radians(angle)) if angle is not None and abs(angle)<90 else None


def speed_measurement(rec):
    """Calibrated unsigned inverse-slope estimate, with basic validity/review checks.

    x is distance in raw image columns; y is elapsed time in image rows.
    The 2 and 79 degree thresholds are review heuristics, not confidence intervals.
    """
    meta=rec.get('meta',[-1,-1,-1,-1])
    period=finite_number(meta[1])
    scale=finite_number(meta[2])
    angle=finite_number(rec.get('angle'))
    invalid,warnings=[],[]
    if scale is None or scale<=0:
        invalid.append('Missing/invalid spatial scale (um/pixel)')
    if period is None or period<=0:
        invalid.append('Missing/invalid scan line period (s/row)')
    if angle is None or abs(angle)>=90:
        invalid.append('Invalid streak angle')
    elif abs(angle)<=1e-6:
        invalid.append('Horizontal streak: finite speed cannot be resolved')
    else:
        if abs(angle)<=2:
            warnings.append('Near-horizontal angle: speed is sensitive to angle error')
        if abs(angle)>=79:
            warnings.append('Near/outside angle-search limit: slow flow or stalls may be unresolved')
    count=len(rec.get('peaks',[]))
    if count==0:
        invalid.append('No RBC detections to support the angle estimate')
    elif count==1:
        warnings.append('Only one RBC detection: inspect streak alignment')
    detection_qc=rec.get('qc','OK')
    if 'BLANK' in detection_qc.upper():
        invalid.append('Blank image')
    elif detection_qc not in ('','OK'):
        warnings.append('Detection QC flagged: inspect streak alignment')
    velocity=None
    if not invalid:
        velocity=(scale/1000)/period/abs(math.tan(math.radians(angle)))
        if not math.isfinite(velocity) or velocity<=0 or not math.isfinite(velocity*1000):
            invalid.append('Speed calculation outside valid numeric range')
            velocity=None
    qc=('N/A: '+'; '.join(invalid)) if invalid else ('REVIEW: '+'; '.join(warnings)) if warnings else 'OK (basic checks)'
    return {'mm_s':velocity,'um_s':velocity*1000 if velocity is not None else None,
            'angle':angle,'scale':scale,'line_period':period,'qc':qc,
            'method':SPEED_METHOD.replace('whole-image', 'selected-column') if 'analysis_columns' in rec else SPEED_METHOD}


def calibration_columns(rec):
    _, period, scale, _ = (finite_number(v) for v in rec['meta'])
    return {'Spatial Scale (um/px)': scale if scale is not None and scale > 0 else None,
            'Scan Line Period (s)': period if period is not None and period > 0 else None}


def lineal_density(flux,speed_mm_s):
    """Derived RBCs/mm from same-interval RBCs/s and positive apparent mm/s."""
    flux,speed=finite_number(flux),finite_number(speed_mm_s)
    if flux is None or flux<0 or speed is None or speed<=0:
        return None
    density=flux/speed
    return density if math.isfinite(density) else None


def result_row(rec):
    peaks = sorted(rec['peaks'])
    duration,period,scale,length=(finite_number(v) for v in rec['meta'])
    flux = len(peaks) / duration if duration is not None and duration > 0 else None
    gaps = [b-a for a,b in zip(peaks, peaks[1:])]
    mean = sum(gaps)/len(gaps) if gaps else 0
    cv = (sum((g-mean)**2 for g in gaps)/len(gaps))**.5 / mean if len(peaks)>=3 and mean>0 else None
    return {'Image':rec['image'], 'RBC Count':len(peaks), 'Duration (s)':duration, 'Flux (RBCs/s)':flux, 'Inter-RBC CV':cv, 'Scan Rate (lines/s)':1/period if period is not None and period>0 else None, 'Scale (um/px)':scale if scale is not None and scale>0 else None, 'QC Flag':rec.get('qc', 'OK'), 'Reviewed':rec['reviewed'], 'Automatic Count':len(rec['automatic_peaks']), 'Duration Source':rec.get('duration_source', ''), **calibration_columns(rec), 'Channel':image_channel(rec['image']), 'Unique #':unique_scan_number(rec['image'])}


def save_session(records, output):
    restore_acquisition_metadata(records, output)
    path = output / 'session.json'
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(records, indent=2))
    temp.replace(path)
    rows = [result_row(r) for r in sorted(records, key=lambda r:scan_sort_key(r['image']))]
    for name in ('RBC_Results.csv', 'RBC_Results_sorted.csv'):
        path = output / name
        temp = path.with_suffix('.tmp')
        with temp.open('w', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows({k: 'N/A' if v is None else v for k,v in row.items()} for row in rows)
        temp.replace(path)
    labels_path = output / 'RBC_Training_Labels.csv'
    if labels_path.exists() or any(rec.get('training_reasons') for rec in records):
        with labels_path.with_suffix('.tmp').open('w', newline='', encoding='utf-8') as handle:
            writer = csv.writer(handle)
            writer.writerow(['Image', 'Reviewed', 'Automatic Count', 'Current Count',
                             'Count Difference', 'Lines Added', 'Lines Removed', *TRAINING_REASONS])
            for rec in sorted(records, key=lambda r: scan_sort_key(r['image'])):
                added, removed = review_discrepancy(rec)
                reasons = rec.get('training_reasons', [])
                writer.writerow([rec['image'], rec['reviewed'], len(rec['automatic_peaks']),
                                 len(rec['peaks']), added - removed, added, removed,
                                 *(int(reason in reasons) for reason in TRAINING_REASONS)])
        labels_path.with_suffix('.tmp').replace(labels_path)
    if all(rec['reviewed'] for rec in records):
        export_final_results(records, output)
    else:
        for name in ('RBC_Final_Results.csv', 'RBC_Final_Results.xlsx'):
            (output / name).unlink(missing_ok=True)


TRAINING_REASONS = ('Missed edges', 'Super High Flux', "Bad image (not the algo's fault)",
                    'Missed middle streaks', 'Added streaks (false positive)')


def review_discrepancy(rec):
    automatic, current = Counter(rec['automatic_peaks']), Counter(rec['peaks'])
    return sum((current - automatic).values()), sum((automatic - current).values())


def review_flags(record):
    return {'Manual Count': 'Yes' if record.get('manual_count') else 'No',
            'Favorite': 'Yes' if record.get('favorite') else 'No'}


def final_rows(records):
    rows = []
    has_selections = any('analysis_columns' in rec for rec in records)
    for rec in sorted(records, key=lambda r: scan_sort_key(r['image'])):
        added, removed = review_discrepancy(rec)
        final_count = len(rec['peaks'])
        duration = finite_number(rec['meta'][0])
        rows.append({'Image': rec['image'], 'Automatic Count': len(rec['automatic_peaks']),
                     'Lines Added': added, 'Lines Removed': removed,
                     'Final RBC Count': final_count, 'Frame Period (s)': duration,
                     'Final Flux (RBCs/s)': final_count/duration if duration is not None and duration > 0 else None,
                     'Reviewed': rec['reviewed'], **calibration_columns(rec)})
        rows[-1].update(acquisition_columns(rec))
        rows[-1]['Channel']=image_channel(rec['image'])
        rows[-1]['Line scan #'] = scan_number(rec['image']) or len(rows)
        rows[-1]['Cycle'], _, rows[-1]['Frame'] = frame_identity(rec['image'])
        rows[-1]['Channel Name'] = rec.get('channel_name')
        rows[-1]['Image Width (pixels)'] = rec.get('image_width')
        rows[-1]['Image Height (pixels)'] = rec.get('image_height')
        rows[-1]['Spatial Calibration Source'] = rec.get('spatial_calibration_source')
        rows[-1]['Temporal Calibration Source'] = rec.get('line_calibration_source')
        rows[-1]['Detection QC'] = rec.get('qc', 'OK')
        rows[-1]['Unique #']=unique_scan_number(rec['image'])
        rows[-1].update(review_flags(rec))
        if has_selections:
            first, last = rec.get('analysis_columns', (None, None))
            rows[-1].update({'Analysis first column': first, 'Analysis last column': last})
    return rows


def export_final_results(records, output):
    """Write final counts and timing as CSV and a native Excel workbook."""
    if not records or not all(r['reviewed'] for r in records):
        raise ValueError('Review every image before exporting final results.')
    restore_acquisition_metadata(records, output)
    rows = final_rows(records)
    csv_path = output / 'RBC_Final_Results.csv'
    temp = csv_path.with_suffix('.tmp')
    with temp.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows({k: 'N/A' if v is None else v for k,v in row.items()} for row in rows)
    temp.replace(csv_path)
    ordered = sorted(records, key=lambda r: scan_sort_key(r['image']))
    headers = ['Image', 'Line scan #', 'Unique #', 'pixels/line', 'line scan period (s)',
               'total time (s)', '# of RBCs', '# RBCs/s',
               'Scale (um/px)', 'Detection QC', 'Acquisition Date', 'Acquisition Time', 'Channel',
               'Manual Count', 'Favorite', 'Cycle', 'Frame', 'Channel Name', 'Image Width (pixels)', 'Image Height (pixels)', 'Spatial Calibration Source', 'Temporal Calibration Source']
    table = [[], headers]
    has_selections = 'Analysis first column' in rows[0]
    if has_selections:
        headers.extend(['Analysis first column', 'Analysis last column'])
    preview_indices = {id(rec): i for i, rec in enumerate(records)}
    for index, rec in enumerate(ordered, 1):
        numbered = scan_number(rec['image'])
        scan = int(numbered) if numbered else index
        width = rec.get('image_width')
        preview_index = preview_indices[id(rec)]
        preview = output / 'previews' / f'{preview_index}.png'
        if width is None and preview.exists():
            from PIL import Image
            with Image.open(preview) as image:
                width = image.width
        duration,line_period=(finite_number(v) for v in rec['meta'][:2])
        count = len(rec['peaks'])
        number = index + 2
        flux = ('formula', f'G{number}/F{number}', count/duration) if duration is not None and duration > 0 else None
        scale = calibration_columns(rec)['Spatial Scale (um/px)']
        table.append([rec['image'], scan, unique_scan_number(rec['image']), width, line_period if line_period is not None and line_period > 0 else None,
                      duration if duration is not None and duration > 0 else None, count, flux, scale, rec.get('qc', 'OK'), *acquisition_columns(rec).values(), image_channel(rec['image']),
                      *review_flags(rec).values(), frame_identity(rec['image'])[0], frame_identity(rec['image'])[2], rec.get('channel_name'), rec.get('image_width'), rec.get('image_height'), rec.get('spatial_calibration_source'), rec.get('line_calibration_source')])
        if has_selections:
            table[-1].extend(rec.get('analysis_columns', (None, None)))
    favorites = [[], headers]
    highlighted = {
        'Results': {index + 3 for index, rec in enumerate(ordered) if rec.get('manual_count')},
        'Review Details': {index + 2 for index, rec in enumerate(ordered) if rec.get('manual_count')},
        'Favorites': set(),
    }
    for rec, values in zip(ordered, table[2:]):
        if rec.get('favorite'):
            favorites.append([value[2] if isinstance(value, tuple) and value[0] == 'formula' else value
                              for value in values])
            if rec.get('manual_count'):
                highlighted['Favorites'].add(len(favorites))
    sheets = [('Results', table, 2),
              ('Review Details', [list(rows[0])] + [list(row.values()) for row in rows], 1),
              ('Measurement Notes', [
                  ['Item','Explanation'],
                  ['Unique #','Identifier from LineScan-DATE-TIME-UNIQUE before any cycle/channel/frame suffix. Preserved as text, including leading zeros; N/A when the filename does not match. Different channels of the same acquisition share this identifier.'],
                  ['Acquisition date/time','Instrument clock from PrairieView XML: date YYYY-MM-DD, time HH:MM:SS with available subsecond precision. Sequence time plus frame relative offset where available; PVScan date/time is the fallback. Timezone is unspecified. N/A means metadata is unavailable or unreadable.'],
                  ['Flux','Reviewed RBC count divided by frame duration in seconds.'],
                  ['Velocity and lineal density','Use the LSPIV export and Data Compiler to obtain calibrated velocity and flux-derived lineal density.'],
                  ['Calibration','Line period is time between successive image rows. Spatial scale is the calibrated distance per pixel.'],
                  ['Review','Manual addition/removal of lines updates counts and flux.'],
                  ['Manual Count','Yes marks a scan cleared for manual counting. Undo or revert restores the previous review state.'],
                  ['Favorites','Scans marked Favorite in the editor are copied to the Favorites tab.'],
                  ['Kleinfeld et al. 1998','https://doi.org/10.1073/pnas.95.26.15741'],
                  ['Drew et al. 2010','https://doi.org/10.1007/s10827-009-0159-1'],
                  ['Chaigneau et al. 2019','https://doi.org/10.3389/fnins.2019.00644'],
              ],1), ('Favorites', favorites, 2)]
    path = output / 'RBC_Final_Results.xlsx'
    _write_workbook(path, sheets, highlighted=highlighted)
    return path


def excel_column(index):
    """Convert a one-based column index to an Excel column letter."""
    letters = ''
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _write_workbook(path, sheets, *, highlighted=None, presentation=False):
    """Write numeric cells, cached formulas, and an audit sheet without extra dependencies."""
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    rel_ns = 'http://schemas.openxmlformats.org/package/2006/relationships'
    rel_type = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
    definitions, relationships, overrides = [], [], []
    highlighted = highlighted or {}
    temp = path.with_suffix('.tmp')
    with zipfile.ZipFile(temp, 'w', zipfile.ZIP_DEFLATED) as archive:
        if presentation or any(highlighted.values()):
            archive.writestr('xl/styles.xml', f'''<styleSheet xmlns="{ns}">
                <numFmts count="2"><numFmt numFmtId="164" formatCode="0.000"/><numFmt numFmtId="165" formatCode="0.000000"/></numFmts>
                <fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>
                <font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts>
                <fills count="4"><fill><patternFill patternType="none"/></fill>
                <fill><patternFill patternType="gray125"/></fill>
                <fill><patternFill patternType="solid"><fgColor rgb="FFFFC7CE"/><bgColor indexed="64"/></patternFill></fill>
                <fill><patternFill patternType="solid"><fgColor rgb="FF234566"/><bgColor indexed="64"/></patternFill></fill></fills>
                <borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
                <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
                <cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
                <xf numFmtId="0" fontId="0" fillId="2" borderId="0" xfId="0" applyFill="1"/>
                <xf numFmtId="0" fontId="1" fillId="3" borderId="0" xfId="0" applyFill="1" applyFont="1" applyAlignment="1"><alignment wrapText="1" vertical="center"/></xf>
                <xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
                <xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>
                <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
                </styleSheet>''')
            relationships.append(f'<Relationship Id="rIdStyles" Type="{rel_type}styles" Target="styles.xml"/>')
            overrides.append('<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>')
        for sheet_index, (name, table, header_row) in enumerate(sheets, 1):
            xml_rows = []
            columns = max(len(row) for row in table)
            for number, values in enumerate(table, 1):
                cells = []
                red = number in highlighted.get(name, ())
                for column, value in enumerate(values):
                    style = ' s="1"' if red else ''
                    if presentation and not red:
                        if number == header_row:
                            style = ' s="2"'
                        elif number > header_row and column in (1, 4, 5, 7, 8, 9, 10, 11, 13, 14):
                            style = ' s="4"' if column == 4 else ' s="3"'
                    address = f'{excel_column(column + 1)}{number}'
                    if isinstance(value, tuple) and value[0] == 'formula':
                        cells.append(f'<c r="{address}"{style}><f>{escape(value[1])}</f><v>{value[2]}</v></c>')
                    elif isinstance(value, bool):
                        cells.append(f'<c r="{address}"{style} t="b"><v>{int(value)}</v></c>')
                    elif isinstance(value, (int, float)) and math.isfinite(value):
                        cells.append(f'<c r="{address}"{style}><v>{value}</v></c>')
                    else:
                        text = escape('N/A' if value is None else str(value))
                        cells.append(f'<c r="{address}"{style} t="inlineStr"><is><t>{text}</t></is></c>')
                height = ' ht="32" customHeight="1"' if presentation and number == header_row else ''
                xml_rows.append(f'<row r="{number}"{height}>'+''.join(cells)+'</row>')
            first_width = 65 if name in ('Results','Review Details','Favorites') else 30 if name == 'Measurement Notes' else 25
            other_width = 100 if name == 'Measurement Notes' else 23
            widths = (12, 16, 11, 13, 19, 15, 12, 15, 22, 18, 17, 16, 15, 18, 14)
            if presentation:
                cols = ''.join(f'<col min="{index}" max="{index}" width="{width}" customWidth="1"/>'
                               for index, width in enumerate(widths, 1))
            else:
                cols = (f'<col min="1" max="1" width="{first_width}" customWidth="1"/>'
                        f'<col min="2" max="{columns}" width="{other_width}" customWidth="1"/>')
            last_filter_row = len(table) - 2 if presentation else len(table)
            worksheet = (f'<worksheet xmlns="{ns}"><sheetViews><sheetView workbookViewId="0">'
                         f'<pane ySplit="{header_row}" topLeftCell="A{header_row+1}" activePane="bottomLeft" state="frozen"/>'
                         f'</sheetView></sheetViews><cols>{cols}</cols><sheetData>'
                         + ''.join(xml_rows) + f'</sheetData><autoFilter ref="A{header_row}:{excel_column(columns)}{last_filter_row}"/></worksheet>')
            target = f'worksheets/sheet{sheet_index}.xml'
            archive.writestr('xl/'+target, worksheet)
            definitions.append(f'<sheet name="{name}" sheetId="{sheet_index}" r:id="rId{sheet_index}"/>')
            relationships.append(f'<Relationship Id="rId{sheet_index}" Type="{rel_type}worksheet" Target="{target}"/>')
            overrides.append(f'<Override PartName="/xl/{target}" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
        contents = ('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                    + ''.join(overrides) + '</Types>')
        archive.writestr('[Content_Types].xml', contents)
        archive.writestr('_rels/.rels', f'<Relationships xmlns="{rel_ns}"><Relationship Id="rId1" Type="{rel_type}officeDocument" Target="xl/workbook.xml"/></Relationships>')
        archive.writestr('xl/workbook.xml', f'<workbook xmlns="{ns}" xmlns:r="{rel_type[:-1]}"><sheets>'+''.join(definitions)+'</sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>')
        archive.writestr('xl/_rels/workbook.xml.rels', f'<Relationships xmlns="{rel_ns}">'+''.join(relationships)+'</Relationships>')
    temp.replace(path)
