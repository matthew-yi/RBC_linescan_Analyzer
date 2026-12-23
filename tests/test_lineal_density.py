import copy
import csv
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from rbc_workflow import lineal_density,final_rows,result_row,save_session,speed_measurement


def record():
    return dict(image='1_scan.tif',angle=45,meta=[1,.001,.5,-1],peaks=list(range(50)),
                automatic_peaks=list(range(50)),reviewed=True,qc='OK')


class LinealDensityTests(unittest.TestCase):
    def test_known_density_and_um_conversion(self):
        rec=record()
        self.assertAlmostEqual(lineal_density(final_rows([rec])[0]['Final Flux (RBCs/s)'],speed_measurement(rec)['mm_s']),100)
        self.assertNotIn('Lineal Density (RBCs/um)',result_row(rec))

    def test_count_edits_update_density_and_invalid_inputs_are_na(self):
        rec=record()
        edited=copy.deepcopy(rec);edited['peaks']=edited['peaks'][:25]
        self.assertAlmostEqual(lineal_density(final_rows([edited])[0]['Final Flux (RBCs/s)'],speed_measurement(edited)['mm_s']),50)
        for flux,speed in ((None,.5),(50,None),(50,0),(50,-1),(float('inf'),.5),(50,float('nan'))):
            self.assertIsNone(lineal_density(flux,speed))
        rec['meta'][2]=-1
        self.assertIsNone(lineal_density(50,speed_measurement(rec)['mm_s']))
        self.assertEqual(lineal_density(0,.5),0)

    def test_final_csv_excel_formula_cached_value_and_invalid_case(self):
        good=record();bad=copy.deepcopy(good);bad['image']='2_scan.tif';bad['meta'][2]=-1
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp);save_session([good,bad],out)
            with (out/'RBC_Final_Results.csv').open() as handle:
                rows=list(csv.DictReader(handle))
            self.assertNotIn('Lineal Density (RBCs/mm)',rows[0])
            self.assertEqual(float(rows[0]['Final Flux (RBCs/s)']),50)
            with zipfile.ZipFile(out/'RBC_Final_Results.xlsx') as archive:
                for sheet_number in (1,2,4):
                    self.assertNotIn(b'Lineal density',archive.read(f'xl/worksheets/sheet{sheet_number}.xml'))
