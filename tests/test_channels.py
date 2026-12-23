import csv
from pathlib import Path
import tempfile
import unittest
import zipfile
from collect_linescans_updated import collect_linescans, is_linescan_image, is_source_image
from rbc_workflow import prepare, export_final_results, result_row
from metadata_browser import editor_fields
from lspiv import discover_scans, scan_metadata

XML='<PVScan><PVStateShard><PVStateValue key="micronsPerPixel"><IndexedValue index="XAxis" value="0.5"/></PVStateValue></PVStateShard><Sequence cycle="1"><Frame index="1"><PVStateShard><PVStateValue key="framePeriod" value="2"/><PVStateValue key="scanLinePeriod" value="0.001"/></PVStateShard></Frame></Sequence></PVScan>'

class ChannelTests(unittest.TestCase):
    def scan(self, folder, channels):
        folder.mkdir(parents=True)
        (folder/'LineScan-test.xml').write_text(XML)
        for channel in channels:
            ext='.ome.tiff' if channel==10 else '.ome.tif'
            (folder/f'LineScan-test_Cycle00001_Ch{channel}_000001{ext}').write_bytes(f'image-{channel}'.encode())
            (folder/f'LineScan-test-Cycle00001_Ch{channel}Source.tif').write_bytes(f'overview-{channel}'.encode())

    def test_collect_and_prepare_all_channels_without_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=root/'raw'
            self.scan(raw/'1',[1,2,4,10])
            records=prepare(raw,root/'run',log=lambda msg:None)
            self.assertEqual([r['channel'] for r in records],[1,2,4,10])
            self.assertEqual(len(list((root/'run/collected_ome_tif').iterdir())),4)
            self.assertEqual(len(list((root/'run/collected_source_tif').iterdir())),4)
            self.assertEqual(len(list((root/'run/collected_xml').iterdir())),1)
            for r in records:
                self.assertEqual(r['meta'][:3],[2,.001,.5])
                self.assertEqual((root/'run/collected_ome_tif'/r['image']).read_bytes(),f'image-{r["channel"]}'.encode())
                self.assertEqual(result_row(r)['Channel'],r['channel'])
                self.assertEqual(editor_fields(r,{})['Channel'],str(r['channel']))
                r['reviewed']=True
            export_final_results(records,root/'run')
            with (root/'run/RBC_Final_Results.csv').open() as handle:
                self.assertEqual([int(r['Channel']) for r in csv.DictReader(handle)],[1,2,4,10])
            with zipfile.ZipFile(root/'run/RBC_Final_Results.xlsx') as archive:
                self.assertIn(b'Channel',archive.read('xl/worksheets/sheet1.xml'))
                self.assertIn(b'Channel',archive.read('xl/worksheets/sheet2.xml'))

    def test_non_channel_three_only_nested_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.scan(root/'raw/a/5',[2])
            records=prepare(root/'raw',root/'run',log=lambda msg:None)
            self.assertEqual(len(records),1)
            self.assertEqual(records[0]['channel'],2)
            self.assertEqual(records[0]['meta'][0],2)

    def test_standalone_collector_and_flat_collected_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);self.scan(root/'raw/1',[1,4])
            copies=collect_linescans(root/'raw',log=lambda msg:None)
            self.assertEqual(len(copies),5)
            # An overview beside already-collected scans must not be analyzed.
            (root/'collected_ome_tif/1_LineScan-test-Cycle00001_Ch7Source.tif').write_bytes(b'overview')
            records=prepare(root/'collected_ome_tif',root/'second_run',log=lambda msg:None)
            self.assertEqual([r['channel'] for r in records],[1,4])
            self.assertTrue(all(r['meta'][0]==2 for r in records))

    def test_channel_collisions_keep_correct_metadata_pairing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for branch in ['a','b']:
                self.scan(root/'raw'/branch/'1',[1,2])
            (root/'raw/b/1/LineScan-test.xml').write_text(XML.replace('value="2"','value="3"'))
            records=prepare(root/'raw',root/'run',log=lambda msg:None)
            self.assertEqual(len({r['image'] for r in records}),4)
            for r in records:
                self.assertEqual(r['meta'][0],2 if '/a/' in r['source'] else 3)

    def test_patterns_accept_channel_numbers_and_tiff_extensions(self):
        self.assertTrue(is_linescan_image('9_LineScan-X_Cycle00001_Ch12_000001.OME.TIFF'))
        self.assertFalse(is_linescan_image('LineScan-X-Cycle00001_Ch2Source.tif'))
        self.assertTrue(is_source_image('LineScan-X-Cycle00001_Ch12Source.TIFF'))

    def test_mixed_tiff_extensions_in_nested_segments(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / 'raw' / 'LineScan-test - Segment 2'
            self.scan(folder, [1, 2, 4, 10])
            for channel, extension in ((2, '.tif'), (4, '.TIFF')):
                image = folder / f'LineScan-test_Cycle00001_Ch{channel}_000001.ome.tif'
                image.rename(folder / f'LineScan-test_Cycle00001_Ch{channel}_000001{extension}')
            (folder / 'References').mkdir()
            (folder / 'References' / 'reference.tif').write_bytes(b'reference')
            scans = discover_scans(root / 'raw')
            records = prepare(root / 'raw', root / 'run', log=lambda _: None)
            self.assertEqual(len(scans), 4)
            self.assertEqual([r['channel'] for r in records], [1, 2, 4, 10])
            self.assertEqual([Path(r['source']) for r in records], [scan.resolve() for scan in scans])
            self.assertTrue(all(scan_metadata(image) == (.001, .5, 2) for image in scans))
            self.assertTrue(all(r['meta'][:3] == [2, .001, .5] for r in records))

    def test_selected_channels_are_filtered_before_staging(self):
        from channel_selection import channel_inventory, filter_channels
        from rbc_workflow import discover_flux_images

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / 'raw' / '2'
            self.scan(folder, [1, 2, 3, 4])
            xml = folder / 'LineScan-test.xml'
            xml.write_text(XML.replace('</Frame>',
                '<File channel="2" channelName="Red"/><File channel="3" channelName="Green"/></Frame>'))
            paths = discover_flux_images(root / 'raw')
            self.assertEqual(channel_inventory(paths), [(1, '', 1), (2, 'Red', 1),
                                                        (3, 'Green', 1), (4, '', 1)])
            records = prepare(root / 'raw', root / 'run', log=lambda _: None, channels={2, 3})
            self.assertEqual([r['channel'] for r in records], [2, 3])
            self.assertEqual([r['channel_name'] for r in records], ['Red', 'Green'])
            self.assertEqual(len(list((root / 'run' / 'collected_ome_tif').iterdir())), 2)
            self.assertEqual(len(list((root / 'run' / 'analysis_input').iterdir())), 2)
            self.assertEqual([Path(r['source']) for r in records],
                             [path.resolve() for path in filter_channels(discover_scans(root / 'raw'), {2, 3})])
