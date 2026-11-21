import unittest
from PIL import Image, ImageChops
from rbc_app import ArasakaLinePulse


class ArasakaPulseTests(unittest.TestCase):
    def scene(self):
        scene=Image.new('RGB',(40,120),'#08080b')
        for y in range(120):
            for x in (10,28): scene.putpixel((x,y),(180,30,80))
        return scene

    def test_rendered_lines_visibly_change_length_and_brightness(self):
        scene=self.scene()
        original=scene.copy()
        pulse=ArasakaLinePulse(scene)
        frames=[pulse.step() for _ in range(120)]
        self.assertIsNone(ImageChops.difference(scene,original).getbbox())
        lengths=[sum(frame.getpixel((10,y))[0]>70 for y in range(120)) for frame in frames]
        self.assertGreater(max(lengths)-min(lengths),20)
        peaks=[max(frame.getpixel((10,y))[0] for y in range(120)) for frame in frames]
        self.assertGreater(max(peaks)-min(peaks),30)
        for frame in frames:
            self.assertEqual(frame.size,scene.size)
            self.assertEqual(frame.getpixel((0,0)),scene.getpixel((0,0)))

    def test_wave_crest_moves_right_across_rendered_bars(self):
        scene=Image.new('RGB',(240,120),'#08080b')
        for y in range(120):
            for x in range(10,231,10): scene.putpixel((x,y),(180,30,80))
        pulse=ArasakaLinePulse(scene)
        first=pulse.step()
        for _ in range(10): later=pulse.step()
        def visible_length(frame,x):
            return sum(frame.getpixel((x,y))[0]>70 for y in range(120))
        columns=list(range(10,121,10))
        first_crest=max(columns,key=lambda x:visible_length(first,x))
        later_crest=max(columns,key=lambda x:visible_length(later,x))
        self.assertGreaterEqual(later_crest-first_crest,10)
        lengths=[visible_length(later,x) for x in columns]
        self.assertLess(max(abs(b-a) for a,b in zip(lengths,lengths[1:])),22)
        self.assertTrue(all(0<=bar['bounds'][0]<=bar['bounds'][1]<120 for bar in pulse.bars))
