import unittest
from types import SimpleNamespace
from unittest.mock import Mock
import tkinter as tk
from rbc_app import (App, wheel_pixels, decode_touchpad_delta,
                     PixelScrollAccumulator, bind_scroll_events)


def event(delta=0,state=0,num=None):
    return SimpleNamespace(delta=delta,state=state,num=num)


def packed(dx,dy):
    return ((dx&0xffff)<<16)|(dy&0xffff)


class MouseScrollingTests(unittest.TestCase):
    def test_small_aqua_and_standard_notches_both_scroll(self):
        self.assertEqual(wheel_pixels(event(1),'darwin'),(0,-12))
        self.assertEqual(wheel_pixels(event(-1),'darwin'),(0,12))
        for platform in ('win32','darwin','linux'):
            self.assertEqual(wheel_pixels(event(120),platform),(0,-48))
            self.assertEqual(wheel_pixels(event(-120),platform),(0,48))
        self.assertEqual(wheel_pixels(event(30),'win32'),(0,-12))
        self.assertEqual(wheel_pixels(event(0),'darwin'),(0,0))

    def test_high_resolution_delta_decodes_both_axes_and_signed_values(self):
        for dx,dy in ((0,3),(-4,-7),(12,-2),(-32768,32767)):
            self.assertEqual(decode_touchpad_delta(packed(dx,dy)),(dx,dy))
            self.assertEqual(wheel_pixels(event(packed(dx,dy)),precise=True),(-dx,-dy))
        self.assertEqual(decode_touchpad_delta(-1),(-1,-1))
        self.assertEqual(wheel_pixels(event(packed(0,0)),precise=True),(0,0))

    def test_sideways_shift_and_linux_wheels(self):
        self.assertEqual(wheel_pixels(event(120,state=1),'win32'),(-48,0))
        self.assertEqual(wheel_pixels(event(packed(0,-6),state=1),precise=True),(6,0))
        self.assertEqual(wheel_pixels(event(num=4)),(0,-48))
        self.assertEqual(wheel_pixels(event(num=5)),(0,48))
        self.assertEqual(wheel_pixels(event(num=6)),(-48,0))
        self.assertEqual(wheel_pixels(event(num=7)),(48,0))

    def test_gentle_fractional_scroll_accumulates(self):
        motion=PixelScrollAccumulator()
        movements=[motion.take(.1,-.25) for _ in range(12)]
        self.assertEqual(sum(dy for dx,dy in movements),-3)
        self.assertEqual(sum(dx for dx,dy in movements),1)
        self.assertLess(abs(motion.x),1)
        self.assertLess(abs(motion.y),1)

    def test_editor_precise_scroll_moves_pixels_and_zero_does_nothing(self):
        app=App.__new__(App)
        app.records=[{}];app.busy=False
        canvas=app.canvas=Mock()
        canvas.tk.splitlist.return_value=(0,0,1000,5000)
        canvas.xview.return_value=(.2,.4);canvas.yview.return_value=(.3,.4)
        app.wheel(event(packed(-4,-7)),precise=True)
        canvas.xview_moveto.assert_called_once_with(.2+4/1000)
        canvas.yview_moveto.assert_called_once_with(.3+7/5000)
        canvas.reset_mock()
        app.wheel(event(0))
        canvas.xview_moveto.assert_not_called();canvas.yview_moveto.assert_not_called()

    def test_ctrl_precise_scroll_batches_zoom_without_changing_pan(self):
        app=App.__new__(App)
        app.records=[{}];app.busy=False;app.canvas=Mock();app.root=Mock();app.zoom=Mock()
        for _ in range(3):app.wheel(event(packed(0,2),state=4),precise=True)
        app.root.after.assert_called_once()
        app.canvas.yview_moveto.assert_not_called()
        app.flush_wheel_zoom()
        app.zoom.assert_called_once()
        self.assertAlmostEqual(app.zoom.call_args.args[0],1.2**(6/48))
        self.assertEqual(app.wheel_zoom_pending,0)

    def test_unsupported_touchpad_event_falls_back_to_legacy_bindings(self):
        widget=Mock()
        widget.bind.side_effect=lambda sequence,callback: (_ for _ in ()).throw(tk.TclError('bad event type')) if 'TouchpadScroll' in sequence or sequence in ('<Button-6>','<Button-7>') else None
        bind_scroll_events(widget,Mock())
        bound=[call.args[0] for call in widget.bind.call_args_list]
        self.assertIn('<MouseWheel>',bound)
        self.assertIn('<Shift-MouseWheel>',bound)
        self.assertIn('<TouchpadScroll>',bound)
