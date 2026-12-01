import unittest
from PIL import ImageChops
from rbc_app import ArasakaDotRoom


class ArasakaPulseTests(unittest.TestCase):
    def test_individual_pulses_and_perspective_depth(self):
        room=ArasakaDotRoom((640,400))
        first=room.step(0)
        later=room.step(1)
        self.assertEqual(first.size,(640,400))
        self.assertIsNotNone(ImageChops.difference(first,later).getbbox())
        self.assertGreater(len(room.dots),500)
        self.assertGreater(len({round(d['rate'],2) for d in room.dots}),50)
        near=min(room.dots,key=lambda d:d['depth'])
        far=max(room.dots,key=lambda d:d['depth'])
        self.assertGreater(near['radius'],far['radius'])
        self.assertLess(abs(far['x']-320),40)
        self.assertLess(abs(far['y']-184),40)

    def test_responsive_sizes_and_dark_center(self):
        for size in [(200,700),(1000,250),(1,1)]:
            room=ArasakaDotRoom(size)
            frame=room.step()
            self.assertEqual(frame.size,size)
            if min(size)>10:
                self.assertLess(max(frame.getpixel((size[0]//2,int(size[1]*.46)))),45)
