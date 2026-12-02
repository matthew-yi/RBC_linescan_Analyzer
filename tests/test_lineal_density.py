import copy
import csv
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from rbc_workflow import lineal_density,final_rows,result_row,save_session


def record():
    return dict(image='1_scan.tif',angle=45,meta=[1,.001,.5,-1],peaks=list(range(50)),
                automatic_peaks=list(range(50)),reviewed=True,qc='OK')


class LinealDensityTests(unittest.TestCase):
    def test_known_density_and_um_conversion(self):
        rec=record()
        self.assertAlmostEqual(final_rows([rec])[0]['Lineal Density (RBCs/mm)'],100)
        self.assertAlmostEqual(final_rows([rec])[0]['Lineal Density (RBCs/mm)'],result_row(rec)['Lineal Density (RBCs/um)']*1000)

    def test_count_edits_update_density_and_invalid_inputs_are_na(self):
        rec=record()
        edited=copy.deepcopy(rec);edited['peaks']=edited['peaks'][:25]
        self.assertAlmostEqual(final_rows([edited])[0]['Lineal Density (RBCs/mm)'],50)
        for flux,speed in ((None,.5),(50,None),(50,0),(50,-1),(float('inf'),.5),(50,float('nan'))):
            self.assertIsNone(lineal_density(flux,speed))
        rec['meta'][2]=-1
        self.assertIsNone(final_rows([rec])[0]['Lineal Density (RBCs/mm)'])
        self.assertEqual(lineal_density(0,.5),0)

    def test_final_csv_excel_formula_cached_value_and_invalid_case(self):
        good=record();bad=copy.deepcopy(good);bad['image']='2_scan.tif';bad['meta'][2]=-1
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp);save_session([good,bad],out)
            with (out/'RBC_Final_Results.csv').open() as handle:
                rows=list(csv.DictReader(handle))
            self.assertAlmostEqual(float(rows[0]['Lineal Density (RBCs/mm)']),100)
            self.assertEqual(rows[1]['Lineal Density (RBCs/mm)'],'N/A')
            ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
            with zipfile.ZipFile(out/'RBC_Final_Results.xlsx') as archive:
                root=ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
                cells={c.get('r'):c for c in root.findall('.//s:c',ns)}
                self.assertEqual(cells['M3'].find('s:f',ns).text,'H3/I3')
                self.assertAlmostEqual(float(cells['M3'].find('s:v',ns).text),100)
                self.assertEqual(cells['M4'].find('s:is/s:t',ns).text,'N/A')
                self.assertIn('Lineal Density (RBCs/mm)',archive.read('xl/worksheets/sheet2.xml').decode())
