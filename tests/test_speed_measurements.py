import copy
import csv
import math
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from rbc_workflow import speed_measurement, result_row, final_rows, save_session


def record(**overrides):
    rec=dict(image='1_scan.tif',peaks=[10,20,30],automatic_peaks=[10,20,30],
             meta=[1,.001,.5,-1],angle=45,reviewed=True,qc='OK')
    rec.update(overrides)
    return rec


class SpeedMeasurementTests(unittest.TestCase):
    def test_known_displacement_geometry_and_units_in_both_directions(self):
        # Cell crosses 20 spatial pixels in 40 row intervals: 10 um / 40 ms.
        for sign in (-1,1):
            rec=record(angle=sign*math.degrees(math.atan2(40,20)))
            measured=speed_measurement(rec)
            self.assertAlmostEqual(measured['mm_s'],.25)
            self.assertAlmostEqual(measured['um_s'],250)
            self.assertEqual(measured['qc'],'OK (basic checks)')
        row=result_row(record())
        self.assertAlmostEqual(row['Apparent RBC Speed (mm/s)'],.5)
        self.assertAlmostEqual(row['Velocity (um/s)'],500)

    def test_frame_duration_is_not_used_as_line_period(self):
        rec=record(meta=[500,.001,.5,-1],duration_source='manual fallback')
        self.assertAlmostEqual(speed_measurement(rec)['mm_s'],.5)
        self.assertAlmostEqual(result_row(rec)['Flux (RBCs/s)'],3/500)

    def test_missing_or_invalid_calibration_withholds_speed(self):
        for index in (1,2):
            for value in (-1,0,None,float('nan'),float('inf')):
                with self.subTest(index=index,value=value):
                    rec=record()
                    rec['meta'][index]=value
                    result=speed_measurement(rec)
                    self.assertIsNone(result['mm_s'])
                    self.assertIsNone(result_row(rec)['Velocity (um/s)'])
                    self.assertTrue(result['qc'].startswith('N/A:'))

    def test_unusable_angles_blank_and_no_detections(self):
        cases=[record(angle=a) for a in (0,90,-90,180,float('nan'),float('inf'))]
        cases += [record(peaks=[]),record(qc='BLANK IMAGE')]
        for rec in cases:
            with self.subTest(angle=rec['angle'],qc=rec['qc']):
                self.assertIsNone(speed_measurement(rec)['mm_s'])
                self.assertTrue(speed_measurement(rec)['qc'].startswith('N/A:'))

    def test_review_flags_do_not_discard_finite_estimates(self):
        for rec in (record(angle=1),record(angle=80),record(peaks=[10]),record(qc='FLAG (fallback used)')):
            measured=speed_measurement(rec)
            self.assertIsNotNone(measured['mm_s'])
            self.assertTrue(measured['qc'].startswith('REVIEW:'))

    def test_count_edits_change_flux_but_do_not_refit_speed(self):
        first=record()
        edited=copy.deepcopy(first)
        edited['peaks'] += [40,50]
        self.assertEqual(speed_measurement(first)['mm_s'],speed_measurement(edited)['mm_s'])
        self.assertNotEqual(result_row(first)['Flux (RBCs/s)'],result_row(edited)['Flux (RBCs/s)'])

    def test_final_exports_include_speed_calibration_qc_formula_and_notes(self):
        records=[record(),record(image='2_scan.tif',meta=[1,.001,-1,-1])]
        with tempfile.TemporaryDirectory() as temp:
            output=Path(temp)
            save_session(records,output)
            for name in ('RBC_Results.csv','RBC_Results_sorted.csv','RBC_Final_Results.csv'):
                with (output/name).open() as handle:
                    rows=list(csv.DictReader(handle))
                self.assertAlmostEqual(float(rows[0]['Apparent RBC Speed (mm/s)']),.5)
                self.assertEqual(rows[1]['Apparent RBC Speed (mm/s)'],'N/A')
                self.assertIn('spatial scale',rows[1]['Speed QC'])
                self.assertEqual(rows[0]['Scan Line Period (s)'],'0.001')
                self.assertIn('correction not applied',rows[0]['Speed Method'])
            with zipfile.ZipFile(output/'RBC_Final_Results.xlsx') as archive:
                for name in archive.namelist(): ET.fromstring(archive.read(name))
                ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
                sheet=ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
                cells={c.get('r'):c for c in sheet.findall('.//s:c',ns)}
                self.assertAlmostEqual(float(cells['I3'].find('s:v',ns).text),.5)
                self.assertEqual(cells['I3'].find('s:f',ns).text,'K3/(1000*E3*ABS(TAN(RADIANS(J3))))')
                self.assertEqual(cells['I4'].find('s:is/s:t',ns).text,'N/A')
                self.assertIn('Measurement Notes',archive.read('xl/workbook.xml').decode())
                self.assertIn('scanner-motion correction not applied',archive.read('xl/worksheets/sheet3.xml').decode())
            # Saving an older session recalculates the new columns without reanalysis.
            self.assertAlmostEqual(final_rows(records)[0]['Apparent RBC Speed (mm/s)'],.5)
