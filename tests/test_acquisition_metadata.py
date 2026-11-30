import csv
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from rbc_workflow import acquisition_metadata, restore_acquisition_metadata, export_final_results

class AcquisitionTests(unittest.TestCase):
    def test_precise_sequence_clock_and_frame_rollover(self):
        root = ET.fromstring('<PVScan date="10/5/2026 11:30:07 AM"><Sequence cycle="1" time="23:59:59.3651216"><Frame index="1" relativeTime="0"/><Frame index="2" relativeTime="2"/></Sequence></PVScan>')
        self.assertEqual(acquisition_metadata(root, 'a_Cycle00001_Ch3_000001.ome.tif'),
                         {'acquisition_date':'2026-10-05','acquisition_time':'23:59:59.365121'})
        self.assertEqual(acquisition_metadata(root, 'a_Cycle00001_Ch3_000002.ome.tif'),
                         {'acquisition_date':'2026-10-06','acquisition_time':'00:00:01.365121'})

    def test_root_fallback_and_missing(self):
        self.assertEqual(acquisition_metadata(ET.fromstring('<PVScan date="10/5/2026 11:30:07 AM"/>'), 'a.tif')['acquisition_time'], '11:30:07')
        self.assertEqual(acquisition_metadata(ET.fromstring('<PVScan/>'), 'a.tif')['acquisition_date'], '')

    def test_legacy_backfill_and_both_export_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)
            (output/'collected_xml').mkdir()
            (output/'collected_xml/a.xml').write_text('<PVScan date="10/5/2026 11:30:07 AM"><Sequence cycle="1" time="11:30:07.3651216"><Frame index="1" relativeTime="0"/></Sequence></PVScan>')
            rec=dict(image='a_Cycle00001_Ch3_000001.ome.tif',meta=[1,.001,.5,-1],angle=45,peaks=[1,2],automatic_peaks=[1,2],reviewed=True)
            restore_acquisition_metadata([rec],output)
            self.assertEqual(rec['acquisition_date'],'2026-10-05')
            export_final_results([rec],output)
            with (output/'RBC_Final_Results.csv').open() as f:
                row=next(csv.DictReader(f))
            self.assertEqual(row['Acquisition Time'],'11:30:07.365121')
            with zipfile.ZipFile(output/'RBC_Final_Results.xlsx') as z:
                for sheet in ['sheet1','sheet2']:
                    xml=z.read('xl/worksheets/'+sheet+'.xml').decode()
                    self.assertIn('2026-10-05',xml)
                    self.assertIn('11:30:07.365121',xml)
