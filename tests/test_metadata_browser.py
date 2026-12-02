import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET
from PIL import Image, TiffImagePlugin
from metadata_browser import (DEFAULT_FIELDS, flatten_xml, extract_metadata, metadata_for_record,
                              editor_fields, read_visibility, write_visibility)
from rbc_workflow import prepare

class MetadataBrowserTests(unittest.TestCase):
    def record(self):
        return dict(image='1_LineScan-test_Cycle00001_Ch3_000001.ome.tif',source='',meta=[2,.001,.5,-1],
                    peaks=[1,2],automatic_peaks=[1],angle=45,reviewed=False,
                    acquisition_date='2026-10-05',acquisition_time='11:30:07')

    def test_every_attribute_and_repeated_node_survives(self):
        root=ET.fromstring('<Root flag="yes"><A key="gain" value="1"/><A key="gain" value="2"/><A>notes</A></Root>')
        fields=flatten_xml(root,'XML')
        self.assertEqual(fields['XML/Root/@flag'],'yes')
        self.assertEqual(fields['XML/Root/A[key=gain][1]/@value'],'1')
        self.assertEqual(fields['XML/Root/A[key=gain][2]/@value'],'2')
        self.assertEqual(fields['XML/Root/A[1]/text()'],'notes')

    def test_raw_metadata_sources_cache_and_live_measurements(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp);rec=self.record()
            for folder in ('collected_xml','collected_env','collected_ome_tif'): (out/folder).mkdir()
            base=rec['image'].split('_Cycle')[0]
            (out/'collected_xml'/(base+'.xml')).write_text('<PVScan date="10/5/2026 11:30:07 AM"><System device="test"/></PVScan>')
            (out/'collected_env'/(base+'.env')).write_text('<Environment value="gain&#1;setting"/>')
            tags=TiffImagePlugin.ImageFileDirectory_v2();tags[270]='<OME><Instrument ID="laser1"/></OME>'
            Image.new('I;16',(56,300)).save(out/'collected_ome_tif'/rec['image'],tiffinfo=tags)
            raw=metadata_for_record(rec,out)
            self.assertEqual(raw['XML/PVScan/System[1]/@device'],'test')
            self.assertEqual(raw['ENV/Environment/@value'],'gainsetting')
            self.assertEqual(raw['TIFF/Width'],'56')
            self.assertEqual(raw['OME/Page[1]/OME/Instrument[1]/@ID'],'laser1')
            (out/'collected_xml'/(base+'.xml')).unlink()
            self.assertEqual(metadata_for_record(rec,out),raw)
            before=editor_fields(rec,raw)
            rec['peaks'].append(3)
            after=editor_fields(rec,raw)
            self.assertEqual(after['RBC count'],'3')
            self.assertNotEqual(before['Flux'],after['Flux'])
            self.assertNotEqual(before['Lineal density'],after['Lineal density'])
            self.assertEqual(before['Velocity'],after['Velocity'])

    def test_preferences_keep_empty_selection_and_arbitrary_raw_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(read_visibility(tmp),DEFAULT_FIELDS)
            write_visibility(tmp,[])
            self.assertEqual(read_visibility(tmp),[])
            write_visibility(tmp,['XML/PVScan/@date','Velocity'])
            self.assertEqual(read_visibility(tmp),['XML/PVScan/@date','Velocity'])

    def test_prepare_preserves_environment_for_portability(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'input';scan=source/'1';scan.mkdir(parents=True)
            name='LineScan-test_Cycle00001_Ch3_000001.ome.tif'
            Image.new('L',(20,40)).save(scan/name)
            (scan/'LineScan-test.env').write_text('<Environment setting="42"/>')
            records=prepare(source,root/'output',log=lambda msg:None)
            self.assertTrue((root/'output/collected_env/1_LineScan-test.env').is_file())
            raw=extract_metadata(records[0],root/'output')
            self.assertEqual(raw['ENV/Environment/@setting'],'42')

    def test_missing_sources_are_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw=extract_metadata(self.record(),tmp)
            self.assertEqual(raw['XML/Status'],'Not available')
            self.assertEqual(raw['ENV/Status'],'Not available')
            self.assertEqual(raw['TIFF/Status'],'Not available')

    def test_xml_tab_uses_associated_file_and_preserves_original_text(self):
        from metadata_browser import associated_xml
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp);(out/'collected_xml').mkdir()
            rec=self.record();base=rec['image'].split('_Cycle')[0]
            xml='<?xml version="1.0"?>\n<PVScan date="test">\n  <Note>exact text</Note>\n</PVScan>\n'
            path=out/'collected_xml'/(base+'.xml');path.write_text(xml)
            source,value=associated_xml(rec,out,{'XML/Raw document':'old snapshot'})
            self.assertEqual(source,str(path));self.assertEqual(value,xml)
            path.unlink()
            self.assertEqual(associated_xml(rec,out,{'XML/Raw document':xml})[1],xml)
            self.assertIn('No associated XML',associated_xml(rec,out,{})[1])

    def test_documentation_includes_sop_guide_notes_and_validation(self):
        from metadata_browser import documentation_documents
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'app/docs').mkdir(parents=True);(root/'app/assets').mkdir()
            (root/'README.md').write_text('guide')
            (root/'SOP_RBC_Linescan_Analyzer.md').write_text('steps')
            (root/'app/docs/validation_notes.md').write_text('validation')
            (root/'app/assets/README.md').write_text('credits')
            docs=documentation_documents(root,'formulas')
            self.assertEqual(docs['Simple SOP'],'steps')
            self.assertEqual(docs['User guide'],'guide')
            self.assertEqual(docs['Measurements and calibration'],'formulas')
            self.assertEqual(docs['Validation report'],'validation')
            self.assertEqual(docs['Theme assets and credits'],'credits')
