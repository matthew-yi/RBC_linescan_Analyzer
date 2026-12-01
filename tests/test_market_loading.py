import unittest
from rbc_app import ThemeProgress

class LoadingRecorder:
    active=True
    tick=0
    fish_market=ThemeProgress.fish_market
    def __init__(self): self.lines=[]
    def salmon(self,x,y,**kwargs):
        self.fish=(x,y)
        self.orientation=kwargs
    def create_line(self,*args,**kwargs): self.lines.append((args,kwargs))

class SalmonLoadingTests(unittest.TestCase):
    def test_bounces_above_white_bar_and_preserves_progress(self):
        r=LoadingRecorder()
        heights=[]
        for tick in range(49):
            r.tick=tick
            r.fish_market(1000,.25)
            heights.append(r.fish[1])
            self.assertTrue(40<=r.fish[0]<=960)
            self.assertEqual(r.orientation['angle'],0)
            self.assertEqual(r.lines[-2][1]['fill'],'#ffffff')
            self.assertEqual(r.lines[-1][0],(40,73,270,73))
        self.assertAlmostEqual(max(heights),55)
        self.assertAlmostEqual(min(heights),25)

    def test_stops_bouncing_when_inactive(self):
        r=LoadingRecorder()
        r.active=False
        r.fish_market(1000,1)
        self.assertEqual(r.fish,(960,55))
        self.assertEqual(r.orientation,{'direction':1,'angle':0})
