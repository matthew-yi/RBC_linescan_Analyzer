import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile
from xml.etree import ElementTree as ET

import numpy as np

from lspiv import (
    VelocityPoint, PulseEstimate, assess_columns, export_summary,
    suggest_columns, summary_row,
)


class ColumnQCTests(unittest.TestCase):
    def test_suggestion_ignores_missing_columns_and_abrupt_edge(self):
        contrast = np.array([0]*4 + [1]*12 + [0]*4)
        lines = np.arange(100)[:, None] * contrast
        self.assertEqual(suggest_columns(lines), (5, 16))
        self.assertIsNone(suggest_columns(np.ones((100, 20))))

        contrast = np.array([1]*19 + [.5])
        lines = np.arange(100)[:, None] * contrast
        self.assertEqual(suggest_columns(lines), (1, 19))

    def test_boundary_qc_uses_selected_measurement_and_valid_alternatives(self):
        lines = np.ones((200, 15))
        selected = [VelocityPoint(20, 1.0, 1.0, 'accepted')]
        settings = (1, 15, 100, 20, 5)

        def candidate(_image, first, last, *_settings, **_kwargs):
            return [VelocityPoint(20, .8 if first == 3 else 1.0, 1.0, 'accepted')]

        with patch('lspiv.analyze', side_effect=candidate):
            qc = assess_columns(lines, settings, selected)
        self.assertEqual(qc.selected, (1, 15))
        self.assertEqual(qc.attempted, 4)
        self.assertEqual(qc.tested, 4)
        self.assertEqual(qc.worst_bounds, (3, 15))
        self.assertAlmostEqual(qc.max_change_percent, 20)
        self.assertEqual(qc.flag, 'Yes')

        image = Path('1/scan.tif')
        first = summary_row(image, selected, .001, 1.0, column_qc=qc)
        edited = summary_row(image, selected, .001, 1.0, column_qc=qc,
                             pulse=PulseEstimate(frozenset({20, 40}), None, 'REVIEW'),
                             duration=1.0)
        self.assertEqual(first[3:8], edited[3:8])
        with TemporaryDirectory() as temp:
            export_summary(Path(temp), [edited])
            with ZipFile(Path(temp) / 'lineScanData.xlsx') as book:
                rows = ET.fromstring(book.read('xl/worksheets/sheet1.xml')).findall('.//{*}sheetData/{*}row')
                self.assertEqual(len(rows[0]), 33)
                self.assertEqual(rows[0][-1].get('r'), 'AG1')
                self.assertEqual(ET.fromstring(book.read('xl/worksheets/sheet1.xml')).find('{*}autoFilter').get('ref'), 'A1:AG2')
                self.assertEqual(rows[1][24].findtext('{*}is/{*}t'), 'Yes')
                self.assertAlmostEqual(float(rows[1][19].findtext('{*}v')), 20)
                self.assertEqual(int(rows[1][9].findtext('{*}v')), 2)
