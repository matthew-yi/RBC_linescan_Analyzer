import csv
import json
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
from PIL import Image
from pathlib import Path, PureWindowsPath
from collect_linescans_updated import collect_linescans
from rbc_workflow import prepare, build_macro, import_detections, result_row, save_session, final_rows, export_final_results
from rbc_workflow import TRAINING_REASONS, ij_string

XML = '''<PVScan><PVStateShard><PVStateValue key="micronsPerPixel"><IndexedValue index="XAxis" value="0.5"/></PVStateValue></PVStateShard><Sequence cycle="1"><Frame index="1"><PVStateShard><PVStateValue key="scanLinePeriod" value="0.001"/><PVStateValue key="framePeriod" value="2"/></PVStateShard></Frame><Frame index="2"><PVStateShard><PVStateValue key="scanLinePeriod" value="0.002"/><PVStateValue key="framePeriod" value="4"/></PVStateShard></Frame></Sequence></PVScan>'''

class WorkflowTests(unittest.TestCase):
    def test_macro_entry_points_do_not_depend_on_comment_encoding(self):
        from unittest.mock import patch
        from rbc_workflow import build_macro
        macro_path = Path(__file__).resolve().parents[1] / 'app/RBC_Linescan_Analyzer2.0.ijm'
        original = macro_path.read_text(encoding='utf-8')
        modified = original.replace('// ── SINGLE MODE', '// SINGLE MODE')
        record = {'image': 'scan.tif', 'meta': [1, .001, .5, 1]}
        with patch('pathlib.Path.read_text', return_value=modified) as read:
            macro = build_macro([record], PureWindowsPath(r'C:\My Data\Analysis'), 1)
        read.assert_called_once_with(encoding='utf-8-sig')
        self.assertIn('open("C:/My Data/Analysis/analysis_input/0.tif")', macro)
        self.assertIn('function runSingleMode()', macro)
        self.assertNotIn('macro "RBC Linescan Analyzer2.0"', macro)
        self.assertEqual(ij_string(PureWindowsPath(r'\\server\share\scan.tif')), '"//server/share/scan.tif"')

    def test_training_labels_export_tracks_balanced_edits_and_cleared_reasons(self):
        record = dict(image='1_scan.tif', peaks=[10, 30], automatic_peaks=[10, 20],
                      meta=[2, -1, -1, -1], angle=0, reviewed=False)
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            export = output / 'RBC_Training_Labels.csv'
            save_session([record], output)
            self.assertFalse(export.exists())

            record['training_reasons'] = ['Missed edges', 'Missed middle streaks', 'Added streaks (false positive)']
            save_session([record], output)
            reopened = json.loads((output / 'session.json').read_text())[0]
            self.assertEqual(reopened['training_reasons'], record['training_reasons'])
            with export.open() as handle:
                row = next(csv.DictReader(handle))
            self.assertEqual((row['Count Difference'], row['Lines Added'], row['Lines Removed']),
                             ('0', '1', '1'))
            self.assertEqual([row[reason] for reason in TRAINING_REASONS], ['1', '0', '0', '1', '1'])
            self.assertEqual(row['Reviewed'], 'False')

            reopened['training_reasons'] = []
            save_session([reopened], output)
            with export.open() as handle:
                row = next(csv.DictReader(handle))
            self.assertEqual([row[reason] for reason in TRAINING_REASONS], ['0'] * len(TRAINING_REASONS))

    def test_final_corrected_excel_and_review_gate(self):
        records = [dict(image='2_scan.tif', peaks=[10, 40, 50], automatic_peaks=[10, 20, 30],
                        meta=[1.5, -1, -1, -1], angle=0, reviewed=True),
                   dict(image='1_scan.tif', peaks=[], automatic_peaks=[10, 20],
                        meta=[2, -1, -1, -1], angle=0, reviewed=False)]
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            (output/'previews').mkdir()
            Image.new('L', (83, 3000)).save(output/'previews/0.png')
            Image.new('L', (75, 2000)).save(output/'previews/1.png')
            with self.assertRaisesRegex(ValueError, 'Review every image'):
                export_final_results(records, output)
            records[1]['reviewed'] = True
            save_session(records, output)
            rows = final_rows(records)
            self.assertEqual(rows[0]['Final RBC Count'], 0)
            self.assertEqual(rows[0]['Lines Removed'], 2)
            self.assertEqual(rows[0]['Final Flux (RBCs/s)'], 0)
            self.assertEqual(rows[1]['Lines Added'], 2)
            self.assertEqual(rows[1]['Lines Removed'], 2)
            self.assertEqual(rows[1]['Final Flux (RBCs/s)'], 2)
            with (output/'RBC_Final_Results.csv').open() as handle:
                reader=csv.DictReader(handle)
                self.assertEqual(reader.fieldnames[0],'Image')
                exported = list(reader)
                self.assertEqual([row['Image'] for row in exported],['1_scan.tif','2_scan.tif'])
                self.assertEqual(exported[1]['Final RBC Count'], '3')
            with zipfile.ZipFile(output/'RBC_Final_Results.xlsx') as archive:
                self.assertIsNone(archive.testzip())
                for name in archive.namelist():
                    ET.fromstring(archive.read(name))
                ns = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
                sheet = ET.fromstring(archive.read('xl/worksheets/sheet2.xml'))
                cells = {c.get('r'): c for c in sheet.findall('.//s:c', ns)}
                self.assertEqual(cells['E2'].find('s:v', ns).text, '0')
                self.assertEqual(cells['G3'].find('s:v', ns).text, '2.0')
                results = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
                cells = {c.get('r'): c for c in results.findall('.//s:c', ns)}
                self.assertEqual(cells['G3'].find('s:v', ns).text, '0')
                self.assertEqual(cells['C3'].find('s:is/s:t', ns).text, 'N/A')
                self.assertEqual(cells['D3'].find('s:v', ns).text, '75')
                self.assertEqual(cells['F4'].find('s:v', ns).text, '1.5')
                self.assertEqual(cells['H4'].find('s:f', ns).text, 'G4/F4')
                self.assertEqual(cells['H4'].find('s:v', ns).text, '2.0')
                self.assertEqual(cells['A3'].find('s:is/s:t',ns).text,'1_scan.tif')
                self.assertEqual(cells['A4'].find('s:is/s:t',ns).text,'2_scan.tif')
            records[0]['reviewed'] = False
            save_session(records, output)
            self.assertFalse((output/'RBC_Final_Results.xlsx').exists())
            self.assertFalse((output/'RBC_Final_Results.csv').exists())

    def test_first_annotation_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            (output/'detections').mkdir()
            (output/'RBC_Annotated').mkdir()
            (output/'detections/0.txt').write_text('45\nOK\n10\n')
            annotation = output/'RBC_Annotated/scan.tif_annotated.tif'
            annotation.write_bytes(b'first annotation')
            record = dict(image='scan.tif', meta=[1, -1, -1, -1], reviewed=False)
            import_detections([record], output)
            annotation.write_bytes(b'edited annotation')
            import_detections([record], output)
            self.assertEqual((output/'original_annotations'/annotation.name).read_bytes(), b'first annotation')

    def test_original_collector_default_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'original'
            scan = root / '7'
            scan.mkdir(parents=True)
            image = 'LineScan-X_Cycle00001_Ch3_000001.ome.tif'
            for name, data in ((image, b'image'), ('LineScan-X.xml', XML.encode()),
                               ('LineScan-X-Cycle00001_Ch3Source.tif', b'source'),
                               ('LineScan-extra.xml', b'<PVScan/>')):
                (scan / name).write_bytes(data)
            copied = collect_linescans(root, log=lambda _: None)
            self.assertEqual(len(copied), 4)
            self.assertEqual((root.parent / 'collected_ome_tif' / ('7_' + image)).read_bytes(), b'image')
            self.assertTrue((root.parent / 'collected_xml/7_LineScan-extra.xml').exists())
            self.assertEqual((scan / image).read_bytes(), b'image')

    def test_collection_metadata_collision_and_review(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'raw'
            for branch in ('a', 'b'):
                folder = root/branch/'1'
                folder.mkdir(parents=True)
                (folder/'LineScan-X_Cycle00001_Ch3_000001.ome.tif').write_bytes(b'source')
                (folder/'LineScan-X.xml').write_text(XML if branch == 'a' else XML.replace('value="2"', 'value="3"'))
            output = Path(temp)/'run'
            records = prepare(root, output, log=lambda _: None)
            self.assertEqual(len({r['image'] for r in records}), 2)
            self.assertEqual(records[0]['meta'][:3], [2, .001, .5])
            self.assertEqual({Path(r['source']).parts[-3]: r['meta'][0] for r in records}, {'a': 2, 'b': 3})
            macro = build_macro(records, output, 10)
            self.assertNotIn('macro "RBC Linescan Analyzer2.0"', macro)
            self.assertIn('count=detectRBCLines(imgID, true)', macro)
            self.assertIn('var ADAPT_CROWDED_SCANS = false;', macro)
            self.assertIn('var USE_COUNT_PROFILES = false;', macro)
            self.assertIn('var USE_EVIDENCE_RECOVERY = true;', macro)
            legacy = build_macro(records, output, 10, evidence_recovery=False)
            self.assertIn('var USE_EVIDENCE_RECOVERY = false;', legacy)
            profiled = build_macro(records, output, 10, count_profiles=True)
            self.assertIn('var USE_COUNT_PROFILES = true;', profiled)
            self.assertIn('var USE_EVIDENCE_RECOVERY = false;', profiled)
            for n in range(2):
                (output/'detections'/f'{n}.txt').write_text('45\nOK\n10\n20\n30\n')
            (output/'detections'/'1.txt').write_text('45\nOK\nPROFILE:high,194,241\n10\n20\n30\n')
            import_detections(records, output)
            self.assertNotIn('count_profile', records[0])
            self.assertEqual(records[1]['count_profile'], 'high')
            self.assertEqual(records[1]['first_pass_count'], 194)
            self.assertEqual(records[1]['permissive_peak_count'], 241)
            self.assertEqual(records[1]['peaks'], [10, 20, 30])
            records[0]['peaks'].append(40)
            records[0]['reviewed'] = True
            save_session(records, output)
            self.assertEqual(json.loads((output/'session.json').read_text())[0]['peaks'], [10,20,30,40])
            row = result_row(records[0])
            self.assertEqual(row['RBC Count'], 4)
            self.assertEqual(row['Automatic Count'], 3)
            self.assertEqual(row['Flux (RBCs/s)'], 2)
            self.assertNotIn('Velocity (um/s)', row)
            self.assertNotIn('Lineal Density (RBCs/um)', row)
            self.assertEqual(row['Inter-RBC CV'], 0)
            with (output/'RBC_Results.csv').open() as handle:
                self.assertEqual(len(list(csv.DictReader(handle))), 2)

    def test_evidence_recovery_import_keeps_peak_rows_and_review_flag(self):
        record = dict(image='1_scan.tif', meta=[2, -1, -1, -1], reviewed=False)
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            macro = build_macro([record], output, 2)
            self.assertIn('var USE_EVIDENCE_RECOVERY = true;', macro)
            self.assertIn('var USE_COUNT_PROFILES = false;', macro)
            (output / 'detections').mkdir()
            (output / 'detections/0.txt').write_text(
                '82\nFLAG (under-resolved search-limit angle; inspect broad streaks)\n'
                'RECOVERY:steep-angle-alias,610\n1308\n2914\n'
            )

            import_detections([record], output)

            restored = json.loads((output / 'session.json').read_text())[0]
            self.assertEqual(restored['recovery_method'], 'steep-angle-alias')
            self.assertEqual(restored['first_pass_count'], 610)
            self.assertEqual(restored['automatic_peaks'], [1308, 2914])
            self.assertEqual(restored['peaks'], [1308, 2914])
            self.assertTrue(restored['qc'].startswith('FLAG'))

    def test_no_images(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/'raw'
            root.mkdir()
            with self.assertRaisesRegex(ValueError, 'No TIFF'):
                prepare(root, Path(temp)/'out')

    def test_missing_scale(self):
        row = result_row(dict(image='10_x', peaks=[], automatic_peaks=[], meta=[1,-1,-1,-1], angle=0, reviewed=False))
        self.assertEqual(row['Flux (RBCs/s)'], 0)
        self.assertNotIn('Velocity (um/s)', row)
        self.assertIsNone(row['Inter-RBC CV'])

if __name__ == '__main__':
    unittest.main()
