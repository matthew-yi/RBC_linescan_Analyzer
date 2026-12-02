import csv
import tempfile
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET
import zipfile
from rbc_workflow import unique_scan_number, save_session

class UniqueScanNumberTests(unittest.TestCase):
    def test_identifier_is_not_folder_cycle_channel_or_frame_number(self):
        for name in ['1_LineScan-04102026-1255-8529_Cycle00001_Ch3_000001.ome.tif',
                     'hash_12_linescan-2026-12-02-125530-8529_Cycle00002_Ch10_000008.ome.tiff',
                     'Linescan-04102026-1255-8529.tif']:
            self.assertEqual(unique_scan_number(name),'8529')
        self.assertEqual(unique_scan_number('LineScan-04102026-1255-00042_Cycle00001_Ch2_000001.ome.tif'),'00042')
        self.assertIsNone(unique_scan_number('1_scan.tif'))
        self.assertIsNone(unique_scan_number('LineScan-test_Cycle00001_Ch3_000001.ome.tif'))

    def test_csvs_and_excel_replace_line_count_with_id_and_keep_filename_first(self):
        name='1_LineScan-04102026-1255-00042_Cycle00001_Ch2_000001.ome.tif'
        rec=dict(image=name,meta=[2,.001,.5,-1],peaks=[1,2],automatic_peaks=[1,2],angle=45,reviewed=True)
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp);save_session([rec],output)
            for filename in ['RBC_Results.csv','RBC_Results_sorted.csv','RBC_Final_Results.csv']:
                with (output/filename).open() as f:
                    reader=csv.DictReader(f)
                    self.assertEqual(reader.fieldnames[0],'Image')
                    row=next(reader)
                    self.assertEqual(row['Image'],name)
                    self.assertEqual(row['Unique #'],'00042')
            with zipfile.ZipFile(output/'RBC_Final_Results.xlsx') as z:
                ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
                sheet=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
                cells={c.get('r'):c for c in sheet.findall('.//s:c',ns)}
                self.assertEqual(cells['C2'].find('s:is/s:t',ns).text,'Unique #')
                self.assertEqual(cells['C3'].find('s:is/s:t',ns).text,'00042')
                self.assertEqual(cells['A3'].find('s:is/s:t',ns).text,name)
                self.assertNotIn(b'# of lines',z.read('xl/worksheets/sheet1.xml'))
                self.assertIn(b'Unique #',z.read('xl/worksheets/sheet2.xml'))
