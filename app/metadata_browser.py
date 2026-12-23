"""Lossless metadata values and editor field preferences (no image pixels)."""
import base64
import json
import math
import re
from collections import Counter
from pathlib import Path
import xml.etree.ElementTree as ET
from rbc_workflow import calibration_columns
from collect_linescans_updated import image_channel

DEFAULT_FIELDS = ['Date', 'Time', 'RBC count', 'Frame period', 'Flux', 'Image Width (pixels)', 'Image Height (pixels)']
HIDDEN_FIELDS = {'Lineal density', 'Velocity', 'Speed QC', 'Streak angle'}


def flatten_xml(root, prefix):
    fields = {}
    def visit(node, path):
        for key, value in node.attrib.items(): fields[path + '/@' + key] = value
        if node.text and node.text.strip(): fields[path + '/text()'] = node.text.strip()
        if node.tail and node.tail.strip(): fields[path + '/tail()'] = node.tail.strip()
        counts = Counter()
        for child in node:
            tag = child.tag.rsplit('}', 1)[-1]
            identity = ','.join(f'{k}={child.get(k)}' for k in ('key','index','cycle','name') if child.get(k) is not None)
            label = tag + ('[' + identity + ']' if identity else '')
            counts[label] += 1
            visit(child, path + '/' + label + f'[{counts[label]}]')
    visit(root, prefix + '/' + root.tag.rsplit('}', 1)[-1])
    return fields


def parse_metadata_xml(path):
    # Some PrairieView .env files contain XML-forbidden character references.
    text = Path(path).read_text(encoding='utf-8-sig')
    def clean(match):
        raw = match[1]
        n = int(raw[1:],16) if raw.startswith('x') else int(raw)
        return match[0] if n in (9,10,13) or 32<=n<=0xd7ff or 0xe000<=n<=0xfffd or 0x10000<=n<=0x10ffff else ''
    return ET.fromstring(re.sub(r'&#(x[0-9a-fA-F]+|\d+);',clean,text))


def value_text(value):
    if isinstance(value, bytes): return 'base64:' + base64.b64encode(value).decode('ascii')
    if isinstance(value, (tuple,list)): return '[' + ', '.join(value_text(v) for v in value) + ']'
    return str(value)


def extract_metadata(rec, output):
    """Return all available XML/ENV attributes and TIFF header tags, plus errors."""
    from PIL import Image, TiffTags
    output = Path(output)
    base = rec['image'].split('_Cycle')[0]
    source = Path(rec.get('source',''))
    original_base = source.name.split('_Cycle')[0]
    fields = {}
    for kind, candidates in (
        ('XML', [output/'collected_xml'/(base+'.xml'),source.parent/(original_base+'.xml')]),
        ('ENV', [output/'collected_env'/(base+'.env'),source.parent/(original_base+'.env')])):
        path = next((p for p in candidates if p.is_file()), None)
        if path is None:
            fields[kind+'/Status'] = 'Not available'
            continue
        fields[kind+'/Source file'] = str(path)
        try:
            fields[kind+'/Raw document'] = path.read_text(encoding='utf-8-sig')
        except (OSError, UnicodeError) as exc:
            fields[kind+'/Read error'] = str(exc)
        try: fields.update(flatten_xml(parse_metadata_xml(path),kind))
        except (OSError,ValueError,UnicodeError,ET.ParseError) as exc: fields[kind+'/Read error'] = str(exc)
    image = output/'collected_ome_tif'/rec['image']
    if not image.is_file(): image = source
    if image.is_file():
        try:
            with Image.open(image) as tif:
                fields['TIFF/Width'] = str(tif.width)
                fields['TIFF/Height'] = str(tif.height)
                fields['TIFF/Mode'] = tif.mode
                fields['TIFF/Number of planes'] = str(getattr(tif,'n_frames',1))
                for page in range(getattr(tif,'n_frames',1)):
                    tif.seek(page)
                    for tag, value in tif.tag_v2.items():
                        key=f'TIFF/Page[{page+1}]/{TiffTags.TAGS.get(tag,str(tag))} ({tag})'
                        fields[key] = value_text(value)
                        if tag==270 and isinstance(value,str):
                            try: fields.update(flatten_xml(ET.fromstring(value),f'OME/Page[{page+1}]'))
                            except ET.ParseError: pass
        except (OSError, ValueError) as exc: fields['TIFF/Read error'] = str(exc)
    else: fields['TIFF/Status'] = 'Not available'
    return fields


def metadata_for_record(rec, output):
    """Snapshot source metadata separately from the mutable review session."""
    cache = Path(output)/'metadata'/(rec['image']+'.json')
    try:
        data=json.loads(cache.read_text())
        if isinstance(data,dict) and all(isinstance(k,str) and isinstance(v,str) for k,v in data.items()):
            return data
    except (OSError,ValueError): pass
    data=extract_metadata(rec,output)
    try:
        cache.parent.mkdir(exist_ok=True)
        temp=cache.with_suffix('.tmp')
        temp.write_text(json.dumps(data,indent=2,ensure_ascii=False))
        temp.replace(cache)
    except OSError: pass  # Read-only reviews can still inspect available metadata.
    return data


def editor_fields(rec, raw):
    calibration = calibration_columns(rec)
    duration=rec['meta'][0]
    flux=len(rec['peaks'])/duration if math.isfinite(duration) and duration>0 else None
    def show(value, unit): return f'{value:.6g} {unit}' if value is not None else 'N/A'
    return {'Date':rec.get('acquisition_date') or 'N/A', 'Time':rec.get('acquisition_time') or 'N/A',
            'RBC count':str(len(rec['peaks'])), 'Frame period':show(duration if duration>0 else None,'s'),
            'Flux':show(flux,'RBCs/s'), 'Detection QC':rec.get('qc') or 'OK',
            'Spatial scale':show(calibration['Spatial Scale (um/px)'],'um/pixel'),
            'Line period':show(calibration['Scan Line Period (s)'],'s/row'),
            'Automatic RBC count':str(len(rec['automatic_peaks'])),
            'Timing source':rec.get('duration_source','N/A'),
            'Spatial calibration source':rec.get('spatial_calibration_source','N/A'),
            'Temporal calibration source':rec.get('line_calibration_source','N/A'),
            'Image Width (pixels)': str(rec.get('image_width') or raw.get('TIFF/Width') or 'N/A'),
            'Image Height (pixels)': str(rec.get('image_height') or raw.get('TIFF/Height') or 'N/A'),
            'Image filename':rec['image'], 'Channel':str(image_channel(rec['image'])) if image_channel(rec['image']) is not None else 'N/A', **raw}


def read_visibility(output):
    try:
        fields=json.loads((Path(output)/'editor_fields.json').read_text())
        if isinstance(fields,list) and all(isinstance(f,str) for f in fields):
            return [field for field in fields if field not in HIDDEN_FIELDS]
    except (OSError,ValueError): pass
    return DEFAULT_FIELDS.copy()


def write_visibility(output, fields):
    path=Path(output)/'editor_fields.json'
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(fields,indent=2))
    tmp.replace(path)


def associated_xml(rec, output, raw):
    """Read this scan's XML verbatim, with a portable snapshot fallback."""
    base=rec['image'].split('_Cycle')[0]
    source=Path(rec.get('source',''))
    candidates=[Path(output)/'collected_xml'/(base+'.xml'),
                source.parent/(source.name.split('_Cycle')[0]+'.xml')]
    for path in candidates:
        try:
            return str(path),path.read_text(encoding='utf-8-sig')
        except (OSError,UnicodeError):
            pass
    if raw.get('XML/Raw document'):
        return 'Saved XML snapshot — '+str(raw.get('XML/Source file',base+'.xml')),raw['XML/Raw document']
    return 'XML unavailable','No associated XML file or saved XML text is available for this scan.'


def documentation_documents(root, calibration_notes):
    root=Path(root)
    documents={'Measurements and calibration':calibration_notes}
    sources=[('SOP',root/'SOP_RBC_Linescan_Analyzer.md'),
             ('Theme assets and credits',root/'app/assets/README.md')]
    sources.extend((p.stem.replace('_',' ').capitalize(),p) for p in sorted((root/'app/assets').glob('*_notes.md')))
    for title,path in sources:
        try: documents[title]=path.read_text(encoding='utf-8-sig')
        except (OSError,UnicodeError): pass
    return documents
