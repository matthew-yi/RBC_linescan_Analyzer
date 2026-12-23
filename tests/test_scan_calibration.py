from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from PIL import Image, TiffImagePlugin

from scan_calibration import tiff_calibration, resolve_calibration
from lspiv import scan_metadata
from rbc_workflow import prepare


class ScanCalibrationTests(unittest.TestCase):
    def make_tiff(self, path, description):
        tags = TiffImagePlugin.ImageFileDirectory_v2()
        tags[270] = description
        tags[282] = TiffImagePlugin.IFDRational(4)
        tags[283] = TiffImagePlugin.IFDRational(2)
        tags[296] = 1
        Image.new('I;16', (20, 100)).save(path, tiffinfo=tags)

    def test_fiji_pixel_height_convention_and_manual_override(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / 'raw'
            raw.mkdir()
            path = raw / 'scan.tif'
            self.make_tiff(path, 'ImageJ=1.54\nunit=micron\n')
            self.assertEqual(tiff_calibration(path), (None, .25, 100))
            self.assertEqual(scan_metadata(path, (None, None, True)), (.0005, .25, .05))
            self.assertEqual(scan_metadata(path, (.1, 2, True)), (.002, .1, .2))
            records = prepare(raw, root / 'run', log=lambda _: None,
                              calibration_settings=(None, None, True))
            self.assertEqual(records[0]['meta'][:3], [.05, .0005, .25])
            self.assertEqual(records[0]['line_calibration_source'], 'TIFF metadata')

    def test_explicit_time_unit_and_xml_precedence(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'scan.tiff'
            self.make_tiff(path, 'ImageJ=1.54\nunit=um\nyunit=ms\n')
            self.assertEqual(scan_metadata(path), (.0005, .25, .05))
            self.assertEqual(resolve_calibration(path, .001, .3, .08)[:3], (.001, .3, .08))
            self.assertEqual(resolve_calibration(path, .001, .3, .08, (None, 2, False))[:3], (.002, .3, .16))
