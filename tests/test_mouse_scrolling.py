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

class MetadataScrollingTests(unittest.TestCase):
    def region(self,target):
        from rbc_app import MetadataWheelRegion
        region=MetadataWheelRegion.__new__(MetadataWheelRegion)
        region.motion=PixelScrollAccumulator()
        region.target=lambda:target
        return region

    def test_metadata_child_gestures_move_canvas_in_pixels(self):
        canvas=Mock()
        canvas.winfo_class.return_value='Canvas'
        canvas.tk.splitlist.return_value=(0,0,1000,5000)
        canvas.xview.return_value=(.1,.4)
        canvas.yview.return_value=(.2,.4)
        region=self.region(canvas)
        self.assertEqual(region.scroll(event(packed(-4,-7)),precise=True),'break')
        canvas.xview_moveto.assert_called_once_with(.1+4/1000)
        canvas.yview_moveto.assert_called_once_with(.2+7/5000)

    def test_metadata_text_gentle_gestures_accumulate_and_zero_stays_put(self):
        text=Mock()
        text.winfo_class.return_value='Text'
        text.count.return_value=(1000,)
        text.yview.return_value=(.2,.5)
        region=self.region(text)
        from unittest.mock import patch
        with patch('rbc_app.wheel_pixels',return_value=(0,.25)):
            for _ in range(3):region.scroll(event())
            text.yview_moveto.assert_not_called()
            region.scroll(event())
            text.yview_moveto.assert_called_once_with(.201)
        text.reset_mock()
        region.scroll(event(0))
        text.yview_moveto.assert_not_called()

    def test_measurement_table_accumulates_small_trackpad_deltas_into_rows(self):
        tree=Mock()
        tree.winfo_class.return_value='Treeview'
        region=self.region(tree)
        region.row_height=20
        for _ in range(19):region.scroll(event(packed(0,-1)),precise=True)
        tree.yview_scroll.assert_not_called()
        self.assertEqual(region.scroll(event(packed(0,-1)),precise=True),'break')
        tree.yview_scroll.assert_called_once_with(1,'units')
        tree.cget.assert_not_called()
        tree.reset_mock()
        region.scroll(event(0))
        tree.yview_scroll.assert_not_called()

    def test_measurement_table_regular_mouse_and_horizontal_trackpad(self):
        tree=Mock()
        tree.winfo_class.return_value='Treeview'
        tree.tk.splitlist.return_value=('field','value')
        tree.column.side_effect=lambda col,key:100
        tree.xview.return_value=(.1,.6)
        region=self.region(tree)
        region.scroll(event(-120))
        tree.yview_scroll.assert_called_once_with(2,'units')
        region.scroll(event(packed(-5,0)),precise=True)
        tree.xview_moveto.assert_called_once_with(.125)
