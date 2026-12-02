import math
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from rbc_app import App, nearest_streak, streak_segment

class SelectionTests(unittest.TestCase):
    def test_circle_selects_nearest_only_and_point_has_small_tolerance(self):
        self.assertEqual(nearest_streak([50,70],20,40,1,100,200,1,12),50)
        self.assertIsNone(nearest_streak([50,70],20,40,1,100,200,1,4))
        self.assertEqual(nearest_streak([70,50],20,40,1,100,200,1,12),70)

    def test_radius_is_in_display_pixels_at_different_zooms(self):
        self.assertEqual(nearest_streak([50],20,40,1,100,200,1,12),50)
        self.assertIsNone(nearest_streak([50],20,40,1,100,200,2,12))
        self.assertEqual(nearest_streak([50],20,40,1,100,200,2,16),50)

    def test_does_not_pick_invisible_infinite_extension(self):
        self.assertIsNone(streak_segment(500,1,100,200))
        self.assertIsNone(nearest_streak([500],20,40,1,100,200,1,80))
        self.assertEqual(streak_segment(50,1,100,200),(0,50,50,0))
        self.assertEqual(streak_segment(50,-1,100,200),(0,50,99,149))
        self.assertIsNone(streak_segment(-1,0,100,200))

    def app(self, mode):
        app=App.__new__(App)
        app.records=[dict(peaks=[50,100],angle=45,reviewed=True)]
        app.busy=False;app.index=0;app.scale=1;app.origin_x=0
        app.image=SimpleNamespace(width=100,height=200)
        app.canvas=Mock();app.canvas.canvasx.side_effect=lambda x:x;app.canvas.canvasy.side_effect=lambda y:y
        app.selection_mode=SimpleNamespace(get=lambda:mode)
        app.circle_diameter=SimpleNamespace(get=lambda:24)
        app.undo=[];app.render=Mock()
        return app

    def test_circle_removal_is_one_undoable_edit_and_point_miss_does_nothing(self):
        click=SimpleNamespace(x=20,y=40)
        app=self.app('circle');app.edit(click,True)
        self.assertEqual(app.records[0]['peaks'],[100])
        self.assertEqual(app.undo,[[50,100]])
        self.assertFalse(app.records[0]['reviewed'])
        app.undo_edit()
        self.assertEqual(app.records[0]['peaks'],[50,100])
        app=self.app('point');app.edit(click,True)
        self.assertEqual(app.records[0]['peaks'],[50,100])
        self.assertEqual(app.undo,[])

    def test_circle_adds_one_line_at_center_and_keeps_duplicate_protection(self):
        app=self.app('circle');click=SimpleNamespace(x=20,y=40)
        app.edit(click,False)
        self.assertEqual(len(app.records[0]['peaks']),3)
        self.assertAlmostEqual(app.records[0]['peaks'][1],60)
        app.edit(click,False)
        self.assertEqual(len(app.records[0]['peaks']),3)

    def test_cursor_reuses_graphics_and_uses_live_pointer_over_old_motion(self):
        app=self.app('circle')
        app.show_lines=SimpleNamespace(get=lambda:True)
        app.active_tool=Mock(return_value='add')
        app.selection_pointer=None
        app.selection_peaks=[50,100]
        app.canvas.winfo_pointerx.return_value=120
        app.canvas.winfo_pointery.return_value=240
        app.canvas.winfo_rootx.return_value=100
        app.canvas.winfo_rooty.return_value=200
        app.canvas.winfo_width.return_value=100
        app.canvas.winfo_height.return_value=200
        app.canvas.create_line.return_value=1
        app.canvas.create_oval.side_effect=[2,3,4]
        app.update_selection_cursor(SimpleNamespace(x=1,y=1))
        self.assertEqual(app.selection_pointer,(20,40))
        self.assertEqual(app.canvas.create_oval.call_count,3)
        self.assertEqual(app.canvas.create_line.call_count,1)
        app.update_selection_cursor(SimpleNamespace(x=2,y=2))
        self.assertEqual(app.canvas.create_oval.call_count,3)
        self.assertEqual(app.canvas.create_line.call_count,1)
        app.canvas.delete.assert_not_called()
        app.hide_selection_cursor()
        self.assertIsNone(app.selection_pointer)
        app.canvas.itemconfigure.assert_called_with('selection_cursor',state='hidden')

    def test_circle_deletes_all_hits_in_one_undo_and_keeps_outside_lines(self):
        app=self.app('circle')
        app.records[0]['peaks']=[50,60,70,100]
        app.edit(SimpleNamespace(x=20,y=40),True)
        self.assertEqual(app.records[0]['peaks'],[100])
        self.assertEqual(app.undo,[[50,60,70,100]])
        app.undo_edit()
        self.assertEqual(app.records[0]['peaks'],[50,60,70,100])

    def test_point_removes_only_nearest_when_multiple_lines_are_close(self):
        app=self.app('point')
        app.records[0]['peaks']=[58,60,62,100]
        app.edit(SimpleNamespace(x=20,y=40),True)
        self.assertEqual(app.records[0]['peaks'],[58,62,100])

    def test_circle_does_not_remove_lines_outside_screen_radius_after_zoom(self):
        app=self.app('circle');app.scale=2
        app.records[0]['peaks']=[50,60,70,100]
        app.edit(SimpleNamespace(x=40,y=80),True)
        self.assertEqual(app.records[0]['peaks'],[50,70,100])
