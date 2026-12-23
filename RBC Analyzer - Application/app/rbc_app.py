#!/usr/bin/env python3
"""Launch with python3 rbc_app.py."""
import json
import math
import os
import queue
import random
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from contextlib import ExitStack
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from install_rbc import find_fiji, path_error_message, resolve_fiji
from native_cursor import NativeCircleCursor
from metadata_browser import metadata_for_record, editor_fields, read_visibility, write_visibility, DEFAULT_FIELDS, associated_xml, documentation_documents
from scan_calibration import calibration_dialog
from channel_selection import channel_inventory, select_channels
from rbc_workflow import discover_flux_images, prepare, build_macro, import_detections, save_session, streak_slope, restore_acquisition_metadata
from rbc_workflow import TRAINING_REASONS, review_discrepancy


PREVIEW_MODES = ('Original', 'Auto contrast', 'Flatten background', 'Reduce noise')


def prepare_preview(image, mode, invert, brightness, contrast):
    """Build a grayscale review image at the original pixel coordinates."""
    from PIL import ImageChops, ImageFilter, ImageOps

    preview = image.convert('L')
    if mode == 'Flatten background':
        # Estimate slow brightness drift along time independently in each column.
        background = preview.filter(ImageFilter.BoxBlur((0, 48)))
        preview = ImageChops.subtract(preview, background, offset=128)
    elif mode == 'Reduce noise':
        preview = preview.filter(ImageFilter.GaussianBlur(0.6))
    if mode != 'Original':
        preview = ImageOps.autocontrast(preview, cutoff=1)
    if invert:
        preview = ImageOps.invert(preview)
    if brightness != 0 or contrast != 1:
        lut = [max(0, min(255, round((v - 127.5 + brightness) * contrast + 127.5)))
               for v in range(256)]
        preview = preview.point(lut)
    return preview


def streak_segment(intercept, slope, width, height):
    """Visible portion of y=intercept-x*slope in original image coordinates."""
    if width <= 0 or height <= 0:
        return None
    low, high = 0.0, float(width-1)
    if slope:
        edges = sorted((intercept/slope, (intercept-height+1)/slope))
        low, high = max(low, edges[0]), min(high, edges[1])
    elif not 0 <= intercept <= height-1:
        return None
    if low > high:
        return None
    return low, intercept-low*slope, high, intercept-high*slope


def streaks_in_radius(peaks, x, y, slope, width, height, scale, radius):
    """Visible line segments intersecting the screen-space selection circle."""
    hits = []
    for peak in peaks:
        segment = streak_segment(peak, slope, width, height)
        if segment is None:
            continue
        ax, ay, bx, by = segment
        vx, vy = bx-ax, by-ay
        length2 = vx*vx+vy*vy
        t = max(0,min(1,((x-ax)*vx+(y-ay)*vy)/length2)) if length2 else 0
        distance = math.hypot(x-ax-t*vx,y-ay-t*vy)*scale
        if distance <= radius:
            hits.append((distance, peak))
    hits.sort(key=lambda hit:hit[0])
    return [peak for distance,peak in hits]


def nearest_streak(peaks, x, y, slope, width, height, scale, radius):
    """Pick one visible segment within a radius measured in display pixels."""
    hits = streaks_in_radius(peaks,x,y,slope,width,height,scale,radius)
    return hits[0] if hits else None


def create_run_folder(source):
    experiment = source.parent.name if source.name == 'collected_ome_tif' else source.name
    label = f'{experiment or "Experiment"} - RBC Analysis - {datetime.now():%Y-%m-%d %H-%M}'
    number = 1
    while True:
        suffix = f' ({number})' if number > 1 else ''
        output = source.parent / (label + suffix)
        try:
            output.mkdir()
            return output
        except FileExistsError:
            number += 1


def completed_image_count(output, total):
    # External Mac volumes can contain ._0.txt resource-fork sidecars. Count
    # only the exact output names generated for this batch, never all *.txt.
    expected = {f'{index}.txt' for index in range(total)}
    return sum(path.name in expected and path.is_file()
               for path in (output / 'detections').glob('*.txt'))


class CyberTerminal(tk.Canvas):
    """Small decorative terminal; never reads files or runs its displayed code."""
    COMMANDS = (
        'boot::arasaka / visual_link.init()',
        'neural_bus.connect(0x7F01) // local',
        'scan_matrix.map(x, t) -> buffer',
        'optics.sync() :: channel_03',
        'render.pipeline / pixel_lock = true',
        'ice.protocol :: checksum.verify()',
        'memory[0x{address:04X}] >> visual_bus',
        'link.keepalive() // signal stable',
    )

    def __init__(self, parent, height=48):
        super().__init__(parent, height=height, background='#121216',
                         highlightthickness=0, takefocus=False)
        self.timer = None
        self.running = False
        self.tick = 0
        self.line_number = 0
        self.typed = 0
        self.history = []
        self.bind('<Destroy>', self.destroyed, add='+')

    def start(self):
        if self.running:
            return
        self.running = True
        self.animate()

    def stop(self):
        self.running = False
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer = None
        if self.winfo_exists():
            self.delete('all')

    def destroyed(self, event):
        if event.widget is self:
            self.stop()

    def animate(self):
        self.timer = None
        if not self.running:
            return
        # Hidden editor windows do no drawing or terminal updates.
        if self.winfo_ismapped():
            self.tick += 1
            text = self.COMMANDS[self.line_number % len(self.COMMANDS)].format(
                address=(self.line_number * 7919 + 0xA700) % 65536)
            self.typed = min(len(text), self.typed + 3)
            self.delete('all')
            width, height = self.winfo_width(), self.winfo_height()
            self.create_text(8, 5, anchor='nw', text='ARASAKA // VISUAL LINK',
                             font=('Courier', 9, 'bold'), fill='#ff4562')
            self.create_text(width-8, 5, anchor='ne', text='●' if self.tick % 12 < 8 else '·',
                             font=('Courier', 9), fill='#ff4562')
            if height >= 60 and self.history:
                self.create_text(8, 21, anchor='nw', text=self.history[-1],
                                 font=('Courier', 9), fill='#9b6470')
            cursor = '_' if self.tick % 8 < 5 else ' '
            self.create_text(8, height-21, anchor='nw', text='> '+text[:self.typed]+cursor,
                             font=('Courier', 9), fill='#e6a4ae')
            # Quiet moving trace instead of flashes over the working image.
            x = (self.tick * 4) % max(width, 1)
            self.create_line(0, height-2, width, height-2, fill='#44202b')
            self.create_line(max(0, x-28), height-2, x, height-2, fill='#df2548')
            if self.typed == len(text) and self.tick % 6 == 0:
                self.history[:] = [text]
                self.line_number += 1
                self.typed = 0
        self.timer = self.after(120, self.animate)


def surface_theme_colors(widget, style=None):
    """Keep native system color names so labels track OS light/dark appearance."""
    style=style or ttk.Style(widget)
    background=style.lookup('TFrame','background') or widget.winfo_toplevel().cget('background')
    foreground=style.lookup('TLabel','foreground')
    if not foreground:
        probe=tk.Label(widget)
        foreground=probe.cget('foreground')
        probe.destroy()
    return background,foreground


class OceanSurface(tk.Canvas):
    """Layout panel or text label with a synchronized piece of the ocean behind it."""
    def __init__(self,parent,label=False,**kwargs):
        self.is_label=label
        self.text=kwargs.pop('text','')
        self.variable=kwargs.pop('textvariable',None)
        self.text_font=kwargs.pop('font','TkDefaultFont')
        self.wrap=kwargs.pop('wraplength',0)
        self.justify=kwargs.pop('justify','left')
        padding=kwargs.pop('padding',0)
        self.pad=(padding,padding) if isinstance(padding,int) else tuple(padding)
        background,self.ink=surface_theme_colors(parent)
        super().__init__(parent,background=background,
                         highlightthickness=0,borderwidth=0,width=kwargs.pop('width',1),height=1,**kwargs)
        if label:
            if self.variable is not None:
                self.trace=self.variable.trace_add('write',lambda *args:self.draw_text())
            self.bind('<Configure>',lambda event:self.draw_text())
            self.draw_text()

    def draw_text(self):
        if not self.is_label or not self.winfo_exists():
            return
        self.delete('caption')
        text=self.variable.get() if self.variable is not None else self.text
        x,y=self.pad[:2]
        self.create_text(x,y,anchor='nw',text=text,font=self.text_font,fill=self.ink,
                         width=self.wrap,justify=self.justify,tags='caption')
        box=self.bbox('caption')
        if box:
            self.configure(width=max(1,box[2]+x),height=max(1,box[3]+y))
        self.tag_raise('caption')

    def clear_ocean(self,background,foreground):
        self.delete('ocean')
        self.configure(background=background)
        self.ink=foreground
        self.draw_text()

    def show_ocean(self,source):
        if not self.winfo_ismapped():
            return
        dx=self.winfo_rootx()-source.winfo_rootx()
        dy=self.winfo_rooty()-source.winfo_rooty()
        self.delete('ocean')
        allowed={
            'rectangle':('fill','outline','width'), 'oval':('fill','outline','width'),
            'polygon':('fill','outline','width','smooth','splinesteps'),
            'line':('fill','width','smooth','splinesteps'),
            'image':('image','anchor'),
        }
        for item in source.find_overlapping(dx,dy,dx+self.winfo_width(),dy+self.winfo_height()):
            kind=source.type(item)
            if kind not in allowed:
                continue
            points=[v-(dx if i%2==0 else dy) for i,v in enumerate(source.coords(item))]
            options={name:source.itemcget(item,name) for name in allowed[kind]}
            getattr(self,'create_'+kind)(*points,**options,tags='ocean')
        self.tag_lower('ocean')


def decode_touchpad_delta(raw):
    """Tk 8.7/9 packs signed X and Y pixel deltas into one 32-bit value."""
    value=int(raw)&0xffffffff
    x,y=(value>>16)&0xffff,value&0xffff
    return (x-0x10000 if x&0x8000 else x,
            y-0x10000 if y&0x8000 else y)


def wheel_pixels(event,platform=None,precise=False):
    """Return viewport movement in pixels; positive values move right/down."""
    platform=platform or sys.platform
    raw=getattr(event,'delta',0) or 0
    if precise:
        try:
            x,y=decode_touchpad_delta(raw)
        except (TypeError,ValueError,OverflowError):
            return 0.0,0.0
        dx,dy=-float(x),-float(y)
    else:
        button=getattr(event,'num',None)
        if button in (4,5,6,7):
            dx=(-48.0 if button==6 else 48.0) if button in (6,7) else 0.0
            dy=(-48.0 if button==4 else 48.0) if button in (4,5) else 0.0
        else:
            try:
                delta=float(raw)
            except (TypeError,ValueError,OverflowError):
                return 0.0,0.0
            if not math.isfinite(delta) or delta==0:
                return 0.0,0.0
            # Older Aqua uses small deltas; Tk 9 and Windows use 120/notch.
            dy=-delta*12 if platform=='darwin' and abs(delta)<120 else -delta/120*48
            dx=0.0
    if getattr(event,'state',0)&0x1:
        dx,dy=dy,dx
    return dx,dy


class PixelScrollAccumulator:
    """Retain subpixel deltas rather than rounding every gentle gesture to zero."""
    def __init__(self):
        self.x=self.y=0.0

    def take(self,dx,dy):
        self.x+=dx
        self.y+=dy
        x,y=math.trunc(self.x),math.trunc(self.y)
        self.x-=x
        self.y-=y
        return x,y


def scroll_canvas_pixels(canvas,dx,dy):
    region=canvas.tk.splitlist(canvas.cget('scrollregion'))
    if len(region)!=4:
        return
    left,top,right,bottom=map(float,region)
    if dx and right>left:
        canvas.xview_moveto(canvas.xview()[0]+dx/(right-left))
    if dy and bottom>top:
        canvas.yview_moveto(canvas.yview()[0]+dy/(bottom-top))


def bind_scroll_events(widget,callback):
    for sequence in ('<MouseWheel>','<Shift-MouseWheel>',
                     '<Button-4>','<Button-5>','<Button-6>','<Button-7>',
                     '<Shift-Button-4>','<Shift-Button-5>'):
        try:
            widget.bind(sequence,callback)
        except tk.TclError:
            if sequence not in ('<Button-6>','<Button-7>'):
                raise
    # Older Tk does not recognize this event name. Keep legacy mice working there.
    for sequence in ('<TouchpadScroll>','<Shift-TouchpadScroll>'):
        try:
            widget.bind(sequence,lambda event:callback(event,precise=True))
        except tk.TclError:
            pass


class MetadataWheelRegion:
    """Route gestures over all child controls before their native wheel bindings."""
    def __init__(self, window, target):
        self.window, self.target = window, target
        self.motion = PixelScrollAccumulator()
        self.tag = f'RBCMetadataWheel{id(self)}'
        self.sequences = []
        region = self
        class TagBindings:
            def bind(self, sequence, callback):
                window.bind_class(region.tag, sequence, callback)
                region.sequences.append(sequence)
        bind_scroll_events(TagBindings(), self.scroll)
        window.bind('<Destroy>', self.destroy, add='+')
        self.attach()

    def attach(self, widget=None):
        widget = widget or self.window
        if self.tag not in widget.bindtags():
            widget.bindtags((self.tag,) + widget.bindtags())
        for child in widget.winfo_children():
            self.attach(child)

    def destroy(self, event):
        if event.widget is self.window:
            for sequence in self.sequences:
                self.window.unbind_class(self.tag, sequence)

    def scroll(self, event, precise=False):
        dx, dy = wheel_pixels(event, precise=precise)
        dx, dy = self.motion.take(dx, dy)
        target = self.target()
        if dy or dx:
            if target.winfo_class() == 'Treeview':
                # Treeview scrolls by whole rows. Keep sub-row motion so gentle
                # trackpad gestures are not lost or rounded into big jumps.
                row_height = max(1,getattr(self,'row_height',20))
                self.row_motion = getattr(self,'row_motion',0.0) + dy/row_height
                rows = math.trunc(self.row_motion)
                self.row_motion -= rows
                if rows:
                    target.yview_scroll(rows,'units')
                if dx:
                    columns = target.tk.splitlist(target.cget('columns'))
                    total = sum(int(target.column(c,'width')) for c in columns)
                    if total:
                        target.xview_moveto(target.xview()[0]+dx/total)
            elif target.winfo_class() == 'Text':
                # Text has no pixel scroll unit on older Tk. Its display-pixel
                # count lets small gestures move by a fraction of the document.
                count = target.count('1.0', 'end', 'ypixels')
                total = max(1, count[0] if count else target.winfo_height())
                if dy:
                    target.yview_moveto(target.yview()[0] + dy/total)
                if dx and target.cget('wrap')=='none':
                    self.text_x_motion=getattr(self,'text_x_motion',0.0)+dx/8
                    columns=math.trunc(self.text_x_motion)
                    self.text_x_motion-=columns
                    if columns:
                        target.xview_scroll(columns,'units')
            else:
                scroll_canvas_pixels(target, dx, dy)
        return 'break'


class OverlayLog(OceanSurface):
    """Borderless, scrollable log text with the scene visible between lines."""
    def __init__(self,parent):
        self.lines=[]
        self.offset=0
        super().__init__(parent)
        self.configure(height=82,takefocus=True)
        self.bind('<Configure>',lambda event:self.render_log())
        self.bind('<Button-1>',lambda event:self.focus_set())
        self.scroll_remainder=0.0
        bind_scroll_events(self,self.scroll_log)
        for key in ('Control-c','Command-c'):
            self.bind('<'+key+'>',lambda event:self.copy_log())
        menu=tk.Menu(self,tearoff=False)
        menu.add_command(label='Copy log',command=self.copy_log)
        self.bind('<Button-3>',lambda event:menu.tk_popup(event.x_root,event.y_root))
        self.bind('<Control-Button-1>',lambda event:menu.tk_popup(event.x_root,event.y_root))

    def append(self,text):
        self.lines.extend(str(text).splitlines() or [''])
        self.offset=0
        self.render_log()

    def copy_log(self):
        self.clipboard_clear()
        self.clipboard_append('\n'.join(self.lines))
        return 'break'

    def scroll_by(self,lines):
        self.offset=max(0,min(max(0,getattr(self,'wrapped_count',0)-1),self.offset+lines))
        self.render_log()
        return 'break'

    def scroll_log(self,event,precise=False):
        _,dy=wheel_pixels(event,precise=precise)
        self.scroll_remainder-=dy/max(1,getattr(self,'line_height',18))
        lines=math.trunc(self.scroll_remainder)
        self.scroll_remainder-=lines
        if lines:
            self.scroll_by(lines)
        return 'break'

    def clear_ocean(self,background,foreground):
        super().clear_ocean(background,foreground)
        self.render_log()

    def render_log(self):
        import textwrap
        from tkinter import font
        if not self.winfo_exists():
            return
        self.delete('logtext')
        face=font.nametofont('TkFixedFont')
        columns=max(8,(self.winfo_width()-12)//max(1,face.measure('M')))
        wrapped=[part for line in self.lines for part in (textwrap.wrap(line,columns,
                 replace_whitespace=False,drop_whitespace=False) or [''])]
        self.wrapped_count=len(wrapped)
        step=face.metrics('linespace')+2
        self.line_height=step
        capacity=max(1,(self.winfo_height()-6)//step)
        self.offset=min(self.offset,max(0,len(wrapped)-capacity))
        end=len(wrapped)-self.offset
        for n,line in enumerate(wrapped[max(0,end-capacity):end]):
            self.create_text(4,3+n*step,anchor='nw',text=line,font=face,
                             fill=self.ink,tags='logtext')
        self.tag_raise('logtext')


def progress_fraction(value,maximum):
    return max(0.0,min(1.0,float(value)/max(1.0,float(maximum))))


class ThemeProgress(OceanSurface):
    """Real progress with a theme-specific marker and a separate busy mode."""
    def __init__(self,parent):
        self.mode='determinate'
        self.maximum=1
        self.value=0
        self.theme='Standard'
        self.tick=0
        self.timer=None
        self.active=False
        self.last_fraction=0
        super().__init__(parent)
        self.configure(height=18)
        self.native=ttk.Progressbar(self,mode=self.mode,maximum=1)
        self.bind('<Configure>',lambda event:self.render())
        self.bind('<Destroy>',self.destroyed,add='+')
        self.render()

    def configure(self,cnf=None,**kwargs):
        if isinstance(cnf,dict):
            kwargs={**cnf,**kwargs}
            cnf=None
        changed={name:kwargs.pop(name) for name in ('mode','maximum','value') if name in kwargs}
        result=super().configure(cnf,**kwargs) if cnf is not None or kwargs else None
        for name,value in changed.items():
            setattr(self,name,value)
        if hasattr(self,'native'):
            if changed:
                self.native.configure(**changed)
                if 'value' in changed:
                    self.active=progress_fraction(self.value,self.maximum)<1
            self.render()
            self.schedule()
        return result

    config=configure

    def set_theme(self,name):
        self.theme=name
        super().configure(height=18 if name=='Standard' else 82 if name in ('Seattle','Seattle Rain') else 46)
        self.render()
        self.schedule()

    def clear_ocean(self,background,foreground):
        super().clear_ocean(background,foreground)
        if hasattr(self,'native'):
            self.render()

    def start(self,interval=15):
        self.active=True
        self.native.start(interval)
        self.schedule()

    def stop(self):
        self.active=False
        self.native.stop()
        if self.timer is not None:
            self.after_cancel(self.timer)
            self.timer=None
        self.render()

    def destroyed(self,event):
        if event.widget is self and self.timer is not None:
            self.after_cancel(self.timer)
            self.timer=None

    def schedule(self):
        if self.active and self.timer is None:
            self.timer=self.after(90,self.animate)

    def animate(self):
        self.timer=None
        if not self.active:
            return
        self.tick+=1
        if self.winfo_ismapped():
            self.render()
        self.schedule()

    def render(self):
        if not hasattr(self,'native') or not self.winfo_exists():
            return
        self.delete('progress')
        if self.theme=='Standard':
            self.native.place(x=0,rely=.5,relwidth=1,height=14,anchor='w')
            return
        self.native.place_forget()
        width=max(70,self.winfo_width())
        left,right=24,width-24
        fraction=progress_fraction(self.value,self.maximum)
        if self.mode=='indeterminate' and self.active:
            fraction=.5-.5*math.cos(self.tick*.09)
        self.last_fraction=fraction
        x=left+(right-left)*fraction
        y=19
        if self.theme in ('Seattle','Seattle Rain'):
            self.bouncing_salmon(width, fraction)
            return
        colors={'Arasaka':'#ff3458','Ocean':'#65d0c6','Tokyo':'#efb0c7'}
        color=colors.get(self.theme,'#8bd0b4')
        self.create_line(left,38,right,38,fill=self.ink,width=1,tags='progress')
        if fraction>0:
            self.create_line(left,38,x,38,fill=color,width=3,tags='progress')
        if self.theme=='Arasaka':
            alphabet='01ABCDEFGHIJKLMNOPQRSTUVWXYZアイウエオカキクケコ'
            count=max(1,int((x-left)/11))
            for col in range(count):
                for row in range(2):
                    glyph=alphabet[(self.tick*7+col*13+row*17)%len(alphabet)]
                    self.create_text(left+col*11,7+row*15,text=glyph,anchor='nw',
                                     font=('Courier',10,'bold'),fill='#ffd3dc' if row==0 else color,tags='progress')
        elif self.theme=='Tokyo':
            for px in range(int(left),int(x),40):
                self.flower(px,22,3,'#bd7d99')
            self.flower(x,y,5,'#f5c8d8')
        elif self.theme=='Ocean':
            self.crab(x,y)
        else:
            self.salmon(x,y)

    def flower(self,x,y,r,color):
        for n in range(5):
            angle=n*math.tau/5-math.pi/2
            px,py=x+math.cos(angle)*r,y+math.sin(angle)*r
            self.create_oval(px-r*.65,py-r*.65,px+r*.65,py+r*.65,
                             fill=color,outline='',tags='progress')
        self.create_oval(x-1.5,y-1.5,x+1.5,y+1.5,fill='#f5d78b',outline='',tags='progress')

    def bouncing_salmon(self, width, fraction):
        """The salmon bounces on a white rail; the lower fill tracks progress."""
        left, right = 40, max(40, width-40)
        rail_y = 68
        if self.active:
            phase = self.tick / 48
            travel = .5-.5*math.cos(math.tau*phase)
            bounce = abs(math.sin(math.pi*self.tick/12))
        else:
            travel, bounce = fraction, 0
        fish_x = left+(right-left)*travel
        fish_y = rail_y-13-30*bounce
        self.create_line(left,rail_y,right,rail_y,fill='#ffffff',width=2,tags='progress')
        if fraction>0:
            self.create_line(left,rail_y+5,left+(right-left)*fraction,rail_y+5,
                             fill='#8bd0b4',width=3,tags='progress')
        direction = 1 if math.sin(math.tau*self.tick/48)>=0 else -1
        self.salmon(fish_x,fish_y,direction=direction if self.active else 1)

    def salmon(self, x, y, direction=1):
        from PIL import Image, ImageOps, ImageTk
        if not hasattr(self, 'salmon_frames'):
            path = Path(__file__).resolve().parent/'assets'/'seattle_salmon.png'
            with Image.open(path) as source:
                sprite = source.convert('RGBA')
            bounds = sprite.getbbox()
            sprite = sprite.crop(bounds) if bounds else sprite
            self.salmon_sprite = sprite.resize(
                (72, max(1, round(sprite.height*72/sprite.width))), Image.Resampling.NEAREST)
            self.salmon_frames = {}
        # Cache the two travel directions for the bouncing sprite.
        key = direction
        if key not in self.salmon_frames:
            sprite = self.salmon_sprite
            if direction < 0:
                sprite = ImageOps.mirror(sprite)
            self.salmon_frames[key] = ImageTk.PhotoImage(sprite, master=self)
        self.create_image(x,y,image=self.salmon_frames[key],anchor='center',tags='progress')

    def crab(self,x,y):
        step=2*math.sin(self.tick*.7) if self.active else 0
        for side in (-1,1):
            for n in range(3):
                self.create_line(x+side*8,y+2+n*2,x+side*(15+n*2),y+8+n+step*side,
                                 fill='#dc7858',width=2,tags='progress')
            self.create_line(x+side*7,y-2,x+side*16,y-9,fill='#e5785b',width=2,tags='progress')
            self.create_polygon(x+side*14,y-8,x+side*20,y-14,x+side*20,y-5,
                                x+side*15,y-4,fill='#ef9673',outline='',tags='progress')
        self.create_oval(x-10,y-5,x+10,y+8,fill='#d9634a',outline='',tags='progress')
        for side in (-1,1):
            self.create_line(x+side*4,y-3,x+side*5,y-8,fill='#f5b18a',width=2,tags='progress')
            self.create_rectangle(x+side*5-1,y-10,x+side*5+1,y-8,fill='#172a30',outline='',tags='progress')


class OceanDrifter:
    """A bounded, smoothly steered random path in normalized water coordinates."""
    def __init__(self, depth, rng=None):
        self.rng=rng or random.Random()
        self.low=max(.10,depth-.10)
        self.high=min(.94,depth+.10)
        self.x=self.rng.uniform(.10,.90)
        self.y=self.rng.uniform(self.low,self.high)
        self.vx=self.vy=0.0
        self.direction=1
        self.remaining=0

    def step(self,width,height):
        if self.remaining<=0 or abs(self.x-getattr(self,'tx',0))+abs(self.y-getattr(self,'ty',0))<.025:
            self.tx=self.rng.uniform(.08,.92)
            self.ty=self.rng.uniform(self.low,self.high)
            self.remaining=self.rng.randint(70,180)
        self.remaining-=1
        dx=(self.tx-self.x)*width
        dy=(self.ty-self.y)*height
        length=max(1,math.hypot(dx,dy))
        self.vx+=(dx/length*1.0-self.vx)*.035
        self.vy+=(dy/length*.65-self.vy)*.035
        self.x=min(.95,max(.05,self.x+self.vx/max(width,1)))
        self.y=min(self.high,max(self.low,self.y+self.vy/max(height,1)))
        if abs(self.vx)>.08:
            self.direction=1 if self.vx>0 else -1
        return self.x*width,self.y*height,self.direction


def clean_sprite_colors(image, remove_magenta=False):
    """Preserve visible RGB; never include transparent key colors in a palette."""
    image=image.convert('RGBA')
    if remove_magenta:
        pixels=list(image.get_flattened_data() if hasattr(image,'get_flattened_data') else image.getdata())
        image.putdata([(r,g,b,0 if r>g+32 and b>g+32 else a)
                       for r,g,b,a in pixels])
    return image


def resize_sprite(image, size, mirrored=False):
    """Nearest-neighbor scaling keeps the source palette and alpha unchanged."""
    from PIL import Image, ImageOps
    image=image.resize((size//3,max(1,round(size/3*image.height/image.width))),Image.Resampling.NEAREST)
    image=image.resize((image.width*3,image.height*3),Image.Resampling.NEAREST)
    return ImageOps.mirror(image) if mirrored else image


class OceanAquarium(CyberTerminal):
    """Underwater gradient, drifting creatures, bubbles, and seabed."""

    def load_art(self):
        from PIL import Image, ImageOps, ImageTk
        assets = Path(__file__).resolve().parent / 'assets'
        self.fish_frames = {}
        sheets = [('ocean_fish_sheet.png', 4, 52), ('ocean_depth_fish.png', 8, 52),
                  ('ocean_mammals_flat.png', 4, 96)]
        species = 0
        for filename, rows, size in sheets:
            with Image.open(assets / filename) as image:
                sheet = clean_sprite_colors(image,remove_magenta=filename=='ocean_mammals_flat.png')
            for row in range(rows):
                frames = [sheet.crop((round(col*sheet.width/4), round(row*sheet.height/rows),
                                      round((col+1)*sheet.width/4), round((row+1)*sheet.height/rows)))
                          for col in range(4)]
                bounds = [im.getchannel('A').point(lambda v:255 if v>32 else 0).getbbox()
                          for im in frames]
                bounds = [box for box in bounds if box]
                box = (min(b[0] for b in bounds), min(b[1] for b in bounds),
                       max(b[2] for b in bounds), max(b[3] for b in bounds))
                for direction in (1, -1):
                    pictures = []
                    for frame in frames:
                        fish = frame.crop(box)
                        fish = resize_sprite(fish,size,mirrored=direction==-1)
                        pictures.append(ImageTk.PhotoImage(fish, master=self))
                    self.fish_frames[species, direction] = pictures
                species += 1
    def animate(self):
        self.timer = None
        if not self.running:
            return
        if self.winfo_ismapped():
            self.tick += 1
            self.delete('all')
            width, height = self.winfo_width(), self.winfo_height()
            self.configure(background='#062b40')
            self.draw_depth(width,height)
            for n in range(6):
                x = (n*83+math.sin(self.tick*.05+n)*5) % max(width,1)
                y = height-(self.tick*.7+n*17) % max(height,1)
                self.create_rectangle(x,y,x+2,y+2,outline='#79b7bf')
            # Decorative habitat bands, rather than a literal species-depth chart.
            depths = [.20,.31,.43,.53,.15,.24,.37,.46,.58,.73,.85,.94,.28,.40,.63,.49]
            population = list(range(16))
            if not hasattr(self,'drifters'):
                self.drifters=[OceanDrifter(depth) for depth in depths]
            for n in population:
                x,y,direction=self.drifters[n].step(width,height)
                self.create_image(x,y,image=self.fish_frames[n,direction][0])
        callback=getattr(self,'on_draw',None)
        if callback is not None:
            callback(self)
        self.timer = self.after(60, self.animate)

    def draw_depth(self,width,height):
        if not hasattr(self,'fish_frames'):
            self.load_art()
        # Color bands deepen from sunlit turquoise to nearly black blue.
        for y in range(0,height,8):
            t=y/max(height,1)
            color='#%02x%02x%02x' % (round(15*(1-t)+2*t),round(106*(1-t)**1.7+8*t),round(139*(1-t)**1.3+20*t))
            self.create_rectangle(0,y,width,y+8,fill=color,outline='')
        floor=height-32
        self.create_polygon(0,height,0,floor,width*.3,floor-8,width*.6,floor+3,
                            width,floor-4,width,height,fill='#73624b',outline='')
        for n in range(10):
            x=n*29 % max(width,1)
            self.create_rectangle(x,floor+12+(n%3)*5,x+3,floor+14+(n%3)*5,fill='#a38b63',outline='')
        for n in range(5):
            x=12+n*31 % max(width,1)
            for branch in range(3):
                sway=math.sin(self.tick*.05+n)*3
                self.create_line(x,floor+4,x+branch*3-3+sway,floor-15-branch*5,
                                 fill='#387f69',width=2)



def seattle_background(image,size):
    """Fill any window size without margins or changing the image proportions."""
    from PIL import Image, ImageOps
    scene=ImageOps.fit(image,size,method=Image.Resampling.NEAREST,centering=(.5,.5))
    return Image.blend(scene,Image.new('RGB',size,'#091e28'),.38)


class WeatherParticle:
    """Small screen-relative particles with gentle drift and bounded recycling."""
    def __init__(self,kind,rng=None):
        self.kind=kind
        self.rng=rng or random.Random()
        self.x=self.rng.random()
        self.y=self.rng.random()
        self.phase=self.rng.uniform(0,math.tau)
        self.speed=self.rng.uniform(16,28) if kind=='rain' else self.rng.uniform(.5,1.0)
        self.size=self.rng.uniform(12,24) if kind=='rain' else self.rng.uniform(2,4)

    def step(self,width,height):
        self.phase+=.075
        wind=-4.5 if self.kind=='rain' else .35+math.sin(self.phase)*.45
        self.x+=wind/max(1,width)
        self.y+=self.speed/max(1,height)
        if self.y>1.04 or self.x<-.05 or self.x>1.05:
            self.x=self.rng.random()
            self.y=-.04
        return self.x*width,self.y*height


class ArasakaDotRoom:
    """Perspective points on four mirrored walls recede toward a dark infinity."""
    def __init__(self, size):
        self.size = size
        self.phase = 0.0
        self.dots = []
        rng = random.Random(731)
        width, height = size
        # Use one focal length for both axes so the room retains its geometry.
        focal = max(width, height) * .65
        for layer in range(39):
            depth = .85 * 1.115 ** layer
            for side in range(4):
                for tick in range(13):
                    across = -1 + tick / 6
                    x, y = ((across, -.72) if side == 0 else
                            (across, .72) if side == 1 else
                            (-1, across * .72) if side == 2 else (1, across * .72))
                    px, py = width * .5 + focal * x / depth, height * .46 + focal * y / depth
                    if -8 <= px <= width + 8 and -8 <= py <= height + 8:
                        self.dots.append(dict(x=px, y=py, radius=max(.6, 2.4 / depth),
                                              depth=depth, phase=rng.uniform(0, math.tau),
                                              rate=rng.uniform(.65, 2.1), violet=rng.random()))

    def step(self, dt=.085):
        from PIL import Image, ImageChops, ImageDraw, ImageFilter
        self.phase += dt
        lights = Image.new('RGB', self.size)
        draw = ImageDraw.Draw(lights)
        for dot in self.dots:
            pulse = ((1 + math.sin(self.phase * dot['rate'] + dot['phase'])) / 2) ** 1.6
            level = (.18 + .82 * pulse) / (1 + dot['depth'] * .075)
            color = tuple(round(c * level) for c in (255, 25, 65 + 110 * dot['violet']))
            x, y, r = dot['x'], dot['y'], dot['radius']
            draw.ellipse((x-r, y-r, x+r, y+r), fill=color)
        glow = lights.filter(ImageFilter.GaussianBlur(2.2))
        return ImageChops.screen(Image.new('RGB', self.size, '#07050b'),
                                 ImageChops.screen(lights, glow))


class SeattleBackdrop(CyberTerminal):
    """Responsive theme artwork with optional rain or cherry blossom particles."""
    def set_scene(self,filename,effect=None):
        if (filename,effect)==(getattr(self,'scene_file',None),getattr(self,'effect',None)):
            return
        self.scene_file,self.effect=filename,effect
        self.scene_size=None
        self.line_pulse=None
        if hasattr(self,'skyline'):
            del self.skyline
        self.particles=[WeatherParticle(effect) for _ in range(200 if effect=='rain' else 22)] if effect else []

    def animate(self):
        self.timer=None
        if not self.running:
            return
        if self.winfo_ismapped():
            from PIL import Image, ImageOps, ImageTk
            size=(max(1,self.winfo_width()),max(1,self.winfo_height()))
            pulsing=getattr(self,'scene_file',None)=='arasaka_front.png'
            if not pulsing and not hasattr(self,'skyline'):
                filename=getattr(self,'scene_file','seattle_skyline.png')
                with Image.open(Path(__file__).resolve().parent/'assets'/filename) as image:
                    self.skyline=image.convert('RGB')
            if getattr(self,'scene_size',None)!=size or not self.find_withtag('backdrop'):
                if getattr(self,'scene_file',None)=='arasaka_front.png':
                    self.line_pulse=ArasakaDotRoom(size)
                    scene=self.line_pulse.step(0)
                else:
                    scene=seattle_background(self.skyline,size)
                if getattr(self,'effect',None)=='rain':
                    scene=Image.blend(scene,Image.new('RGB',size,'#202830'),.12)
                if pulsing:
                    self.photo=ImageTk.PhotoImage(scene,master=self)
                else:
                    self.photo=ImageTk.PhotoImage(scene,master=self)
                self.delete('all')
                self.create_image(0,0,image=self.photo,anchor='nw',tags='backdrop')
                self.scene_size=size
            if pulsing:
                self.photo=ImageTk.PhotoImage(self.line_pulse.step(),master=self)
                self.itemconfigure('backdrop',image=self.photo)
            if getattr(self,'effect',None)=='rain':
                count=max(160,min(360,round(size[0]*size[1]/1800)))
                if len(self.particles)<count:
                    self.particles.extend(WeatherParticle('rain') for _ in range(count-len(self.particles)))
                elif len(self.particles)>count:
                    del self.particles[count:]
            self.delete('weather')
            for particle in getattr(self,'particles',[]):
                x,y=particle.step(*size)
                if particle.kind=='rain':
                    self.create_line(x,y,x-4,y+particle.size,
                                     fill='#b0c4cd' if particle.size>19 else '#7899a9',
                                     width=1.5 if particle.size>19 else 1,tags='weather')
                else:
                    span=particle.size*(.35+abs(math.sin(particle.phase)))
                    self.create_polygon(x-span,y,x,y-particle.size*.5,x+span,y,
                                        x+span*.45,y+particle.size,x,y+particle.size*.7,
                                        x-span*.6,y+particle.size*.8,
                                        fill='#f5c3d1',outline='',tags='weather')
                    self.create_line(x,y,x+span*.3,y+particle.size*.6,
                                     fill='#ce8fa9',width=1,tags='weather')
            callback=getattr(self,'on_draw',None)
            if callback:
                callback(self)
        interval=85 if getattr(self,'scene_file',None)=='arasaka_front.png' else 60 if getattr(self,'effect',None) else 250
        self.timer=self.after(interval,self.animate)


DEFAULT_DETECTOR = 'Evidence-guided recovery'


class App:
    def __init__(self, root):
        self.root = root
        self.ocean_surfaces = []
        self.style = ttk.Style(root)
        self.default_theme = self.style.theme_use()
        self.theme = tk.StringVar(value='Standard')
        self.brand = tk.StringVar(value='RBC LINESCAN ANALYZER')
        root.title('RBC Linescan Analyzer')
        root.geometry('820x430')
        root.minsize(640, 360)
        self.events = queue.Queue()
        self.records = []
        self.index = 0
        self.busy = False
        self.process = None
        self.processes = []
        self.undo = []
        self.scale = 1.0
        self.source = tk.StringVar()
        self.fiji = tk.StringVar(value=str(find_fiji(Path(__file__).resolve().parent.parent) or ''))
        self.duration = tk.StringVar(value='1.0')
        self.calibration_settings = (None, None, False)
        self.workers = tk.IntVar(value=min(2, os.cpu_count() or 1))
        self.detector_mode = tk.StringVar(value=DEFAULT_DETECTOR)
        self.developer_mode = tk.BooleanVar(value=False)
        ttk.Label(root, textvariable=self.brand, style='Brand.TLabel', padding=(12, 10)).pack(fill='x')
        self.main_terminal = CyberTerminal(root)
        self.theme_terminals = [self.main_terminal]
        self.main_ocean = OceanAquarium(root, height=220)
        self.main_ocean.full_depth = True
        self.ocean_panels = [self.main_ocean]
        self.main_seattle = SeattleBackdrop(root)
        self.seattle_panels = [self.main_seattle]
        form = self.surface(root, padding=10)
        self.main_form = form
        form.pack(fill='x')
        for row, (label, variable, command) in enumerate((('Original scan folder', self.source, self.choose_source), ('Fiji', self.fiji, self.choose_fiji))):
            self.surface(form, label=True, text=label).grid(row=row, column=0, sticky='w')
            ttk.Entry(form, textvariable=variable, width=85).grid(row=row, column=1, sticky='ew')
            ttk.Button(form, text='Browse…', command=command).grid(row=row, column=2)
        form.columnconfigure(1, weight=1)
        self.surface(form, label=True, text='Fallback duration (seconds)').grid(row=2, column=0, sticky='w')
        ttk.Entry(form, textvariable=self.duration, width=12).grid(row=2, column=1, sticky='w')
        self.calibration_button = ttk.Button(form, text='Calibration…', command=self.configure_calibration)
        self.calibration_button.grid(row=2, column=2, sticky='ew')
        self.surface(form, label=True, text='Simultaneous images').grid(row=3, column=0, sticky='w')
        self.worker_control = ttk.Spinbox(form, from_=1, to=8, textvariable=self.workers, width=10)
        self.worker_control.grid(row=3, column=1, sticky='w')
        self.surface(form, label=True, text='Appearance').grid(row=4, column=0, sticky='w')
        themes = ttk.Combobox(form, textvariable=self.theme, values=('Standard', 'Arasaka', 'Ocean', 'Seattle', 'Seattle Rain', 'Tokyo'), state='readonly', width=18)
        themes.grid(row=4, column=1, sticky='w', pady=(6, 0))
        themes.bind('<<ComboboxSelected>>', self.apply_theme)
        self.developer_control = ttk.Checkbutton(
            form, text='Developer mode', variable=self.developer_mode, command=self.update_developer_mode)
        self.developer_control.grid(row=5, column=1, sticky='w', pady=(6, 0))
        self.detector_label = self.surface(form, label=True, text='Detector')
        self.detector_label.grid(row=7, column=0, sticky='w')
        self.adaptive_peak_control = ttk.Combobox(
            form, textvariable=self.detector_mode, state='readonly', width=30,
            values=(DEFAULT_DETECTOR, 'Legacy (v16)', 'Experimental crowded-scan', 'Three count profiles (trial)'))
        self.adaptive_peak_control.grid(row=7, column=1, sticky='w', pady=(6, 0))
        self.review_columns = tk.BooleanVar(value=False)
        self.column_review_control = ttk.Checkbutton(
            form, text='Select vessel columns before analysis', variable=self.review_columns)
        self.column_review_control.grid(row=6, column=1, sticky='w', pady=(6, 0))
        actions = self.surface(root, padding=(10, 0))
        self.action_bar = actions
        actions.pack(fill='x')
        self.run_button = ttk.Button(actions, text='Run entire folder', command=self.run)
        self.run_button.pack(side='left')
        self.resume_button = ttk.Button(actions, text='Resume saved review', command=self.resume)
        self.resume_button.pack(side='left', padx=10)
        ttk.Button(actions, text='LSPIV Velocity', command=self.open_lspiv).pack(side='left', padx=(0, 8))
        ttk.Button(actions, text='Data Compiler', command=self.open_data_compiler).pack(side='left', padx=(0, 8))
        self.status = tk.StringVar(value='Choose the original folder containing the numbered scans. Collection runs automatically.')
        self.surface(root, label=True, textvariable=self.status, padding=10, wraplength=1050).pack(fill='x')
        self.progress_text = tk.StringVar(value='Ready')
        self.surface(root, label=True, textvariable=self.progress_text, padding=(10, 0)).pack(anchor='w')
        self.progress = ThemeProgress(root)
        self.ocean_surfaces.append(self.progress)
        self.progress.pack(fill='x', padx=10, pady=8)
        self.open_editor_button = ttk.Button(actions, text='Open editor',
                                             command=lambda: self.open_editor(False), state='disabled')
        self.open_editor_button.pack(side='left')
        self.training_button = ttk.Button(actions, text='Training Mode',
                                          command=lambda: self.open_editor(True), state='disabled')
        self.build_editor()
        self.update_developer_mode()
        self.log = OverlayLog(root)
        self.ocean_surfaces.append(self.log)
        self.log.pack(fill='both', expand=True, padx=10, pady=8)
        self.default_root_bg = root.cget('background')
        self.style.configure('Brand.TLabel', font=('TkDefaultFont', 12, 'bold'))
        self.main_ocean.on_draw = self.paint_surfaces
        self.editor_ocean.on_draw = self.paint_surfaces
        self.main_seattle.on_draw = self.paint_surfaces
        self.editor_seattle.on_draw = self.paint_surfaces
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.after(150, self.poll)

    def update_developer_mode(self):
        enabled = self.developer_mode.get()
        for widget in (self.detector_label, self.adaptive_peak_control):
            if enabled:
                widget.grid()
            else:
                widget.grid_remove()
        if enabled:
            self.training_button.pack(side='left', after=self.open_editor_button, padx=(4, 0))
        else:
            self.training_button.pack_forget()
            self.detector_mode.set(DEFAULT_DETECTOR)
            if self.training_mode:
                self.training_mode = False
                self.training_panel.pack_forget()
                if self.editor.winfo_viewable():
                    self.open_editor(False)
        self.root.after_idle(self.fit_action_bar)

    def fit_action_bar(self):
        self.root.minsize(max(640, self.action_bar.winfo_reqwidth()), 360)

    def open_data_compiler(self):
        from data_compiler import DataCompilerWindow

        window = getattr(self, 'data_compiler_window', None)
        if window is not None and window.winfo_exists():
            window.lift()
            return
        self.data_compiler_window = DataCompilerWindow(self.root, self.source.get() or None)

    def open_lspiv(self):
        from lspiv_window import LspivWindow

        window = getattr(self, 'lspiv_window', None)
        if window is not None and window.winfo_exists():
            window.lift()
            return
        self.lspiv_window = LspivWindow(self.root, self.source.get() or None)

    def surface(self,parent,**kwargs):
        widget=OceanSurface(parent,**kwargs)
        self.ocean_surfaces.append(widget)
        return widget

    def paint_surfaces(self,source):
        for surface in self.ocean_surfaces:
            if surface.winfo_toplevel() == source.winfo_toplevel():
                surface.show_ocean(source)

    def apply_theme(self, event=None):
        dark = self.theme.get() == 'Arasaka'
        ocean = self.theme.get() == 'Ocean'
        seattle = self.theme.get() in ('Seattle','Seattle Rain')
        rain = self.theme.get() == 'Seattle Rain'
        tokyo = self.theme.get() == 'Tokyo'
        city = seattle or tokyo
        if (dark or ocean or city) and 'arasaka' not in self.style.theme_names():
            bg, panel, ink, red = '#111215', '#202126', '#f0eff0', '#ff2448'
            self.arasaka_settings = {
                '.': {'configure': {'background': bg, 'foreground': ink,
                    'fieldbackground': panel, 'bordercolor': '#454047',
                    'troughcolor': '#29292f', 'selectbackground': '#a5102b',
                    'selectforeground': '#ffffff', 'insertcolor': ink},
                    'map': {'foreground': [('disabled', '#8d858c')]}},
                'Brand.TLabel': {'configure': {'background': '#ba102f', 'foreground': '#ffffff',
                    'font': ('TkDefaultFont', 12, 'bold')}},
                'TButton': {'configure': {'background': panel, 'foreground': ink,
                    'padding': (7, 4), 'bordercolor': '#a61b35', 'lightcolor': panel,
                    'darkcolor': panel, 'focuscolor': red},
                    'map': {'background': [('disabled', '#191a1e'), ('pressed', '#9b122c'), ('active', '#51212c')],
                            'foreground': [('disabled', '#8d858c'), ('active', '#ffffff')]}},
                'TEntry': {'configure': {'fieldbackground': panel, 'foreground': ink}},
                'TSpinbox': {'configure': {'fieldbackground': panel, 'arrowcolor': red}},
                'TCombobox': {'configure': {'fieldbackground': panel, 'arrowcolor': red},
                    'map': {'fieldbackground': [('readonly', panel)], 'foreground': [('readonly', ink)],
                            'selectbackground': [('readonly', panel)], 'selectforeground': [('readonly', ink)]}},
                'TRadiobutton': {'configure': {'indicatorbackground': panel, 'indicatorforeground': red},
                    'map': {'indicatorbackground': [('selected', red)], 'background': [('active', panel)]}},
                'TCheckbutton': {'configure': {'indicatorbackground': panel, 'indicatorforeground': red},
                    'map': {'indicatorbackground': [('selected', red)], 'background': [('active', panel)]}},
                'Horizontal.TProgressbar': {'configure': {'background': red, 'bordercolor': bg,
                    'lightcolor': red, 'darkcolor': red}},
                'Horizontal.TScale': {'configure': {'background': red}},
                'TScrollbar': {'configure': {'background': '#454047', 'arrowcolor': red}},
                'TLabelframe': {'configure': {'bordercolor': '#612230'}},
                'TLabelframe.Label': {'configure': {'foreground': red}},
            }
            self.style.theme_create('arasaka', parent='clam', settings=self.arasaka_settings)
        if ocean and 'ocean' not in self.style.theme_names():
            palette = {'#111215': '#082c40', '#202126': '#12465b', '#f0eff0': '#e8f7f5',
                '#ff2448': '#54dbc9', '#454047': '#37758a', '#29292f': '#0b364a',
                '#a5102b': '#176d80', '#8d858c': '#91aeb8', '#ba102f': '#106681',
                '#a61b35': '#368e9f', '#191a1e': '#123344', '#9b122c': '#18768a',
                '#51212c': '#205e73', '#612230': '#37758a'}
            settings = json.dumps(self.arasaka_settings)
            for old, new in palette.items():
                settings = settings.replace(old, new)
            self.style.theme_create('ocean', parent='clam', settings=json.loads(settings))
        if seattle and 'seattle' not in self.style.theme_names():
            palette={'#111215':'#102f36','#202126':'#1a4148','#f0eff0':'#f2f6f1',
                '#ff2448':'#70cbaa','#454047':'#527781','#29292f':'#16363d',
                '#a5102b':'#21685c','#8d858c':'#a0b8bb','#ba102f':'#184f58',
                '#a61b35':'#4d978a','#191a1e':'#1c343c','#9b122c':'#286458',
                '#51212c':'#28505b','#612230':'#466d74'}
            settings=json.dumps(self.arasaka_settings)
            for old,new in palette.items():
                settings=settings.replace(old,new)
            self.style.theme_create('seattle',parent='clam',settings=json.loads(settings))
        if tokyo and 'tokyo' not in self.style.theme_names():
            palette={'#111215':'#302837','#202126':'#453746','#f0eff0':'#fff4eb',
                '#ff2448':'#f3b0ba','#454047':'#856e83','#29292f':'#382d3e',
                '#a5102b':'#744957','#8d858c':'#b9a8b6','#ba102f':'#694253',
                '#a61b35':'#a9798c','#191a1e':'#362e3a','#9b122c':'#805364',
                '#51212c':'#604858','#612230':'#8c687b'}
            settings=json.dumps(self.arasaka_settings)
            for old,new in palette.items():
                settings=settings.replace(old,new)
            self.style.theme_create('tokyo',parent='clam',settings=json.loads(settings))
        for panel in self.seattle_panels:
            panel.set_scene('tokyo_skyline.png' if tokyo else 'seattle_rain_skyline.png' if rain else 'arasaka_front.png' if dark else 'seattle_skyline.png',
                            'petals' if tokyo else 'rain' if rain else None)
        self.style.theme_use('tokyo' if tokyo else 'seattle' if seattle else 'ocean' if ocean else 'arasaka' if dark else self.default_theme)
        background,foreground=surface_theme_colors(self.root,self.style)
        for surface in self.ocean_surfaces:
            surface.clear_ocean(background,foreground)
        self.root.minsize(640, 360)
        self.root.configure(background='#302837' if tokyo else '#102f36' if seattle else '#082c40' if ocean else '#111215' if dark else self.default_root_bg)
        self.editor.configure(background='#302837' if tokyo else '#102f36' if seattle else '#082c40' if ocean else '#111215' if dark else self.default_root_bg)
        self.brand.set('TOKYO  //  LINESCAN EXPLORER' if tokyo else 'SEATTLE RAIN  //  LINESCAN EXPLORER' if rain else 'SEATTLE  //  LINESCAN EXPLORER' if seattle else 'OCEAN  //  LINESCAN EXPLORER' if ocean else 'ARASAKA  //  RBC LINESCAN SYSTEMS' if dark else 'RBC LINESCAN ANALYZER')
        self.progress.set_theme(self.theme.get())

        # Decorative backgrounds must not reserve space in the working layout.
        self.editor.minsize(460,480)
        self.main_form.pack_configure(pady=0)
        self.editor_sidebar.pack_configure(padx=(8 if ocean or city else 0),pady=(8 if ocean or city else 0))
        self.editor_viewport.pack_configure(padx=(8 if ocean or city else 0),pady=(8 if ocean or city else 0))
        for terminal in self.theme_terminals + self.ocean_panels + self.seattle_panels:
            active = (city or dark) if terminal in self.seattle_panels else ocean if terminal in self.ocean_panels else dark
            if active:
                if terminal in (self.main_ocean,self.main_seattle):
                    terminal.place(x=0,y=0,relwidth=1,relheight=1)
                    terminal.tk.call('lower',str(terminal))
                elif terminal is self.main_terminal:
                    terminal.pack(before=self.main_form, fill='x', padx=10)
                elif terminal in (self.editor_ocean,self.editor_seattle):
                    terminal.place(x=0,y=0,relwidth=1,relheight=1)
                    terminal.tk.call('lower',str(terminal))
                else:
                    terminal.pack(fill='x', pady=(8, 0))
                terminal.start()
            else:
                terminal.stop()
                terminal.pack_forget()
                terminal.place_forget()

    def build_editor(self):
        self.editor = tk.Toplevel(self.root)
        self.editor.title('Linescan editor')
        self.editor.geometry('580x900')
        self.editor.minsize(460, 480)
        self.editor.withdraw()
        self.editor.protocol('WM_DELETE_WINDOW', self.close_editor)
        self.editor_status = tk.StringVar(value='')
        self.training_mode = False
        self.training_summary = tk.StringVar()
        self.training_reasons = {reason: tk.BooleanVar(value=False) for reason in TRAINING_REASONS}
        self.measurements = tk.StringVar(value='')
        self.acquisition_label = tk.StringVar(value='')
        self.tool = tk.StringVar(value='add')
        self.selection_mode = tk.StringVar(value='circle')
        self.circle_diameter = tk.DoubleVar(value=24)
        self.circle_size_label = tk.StringVar(value='Circle size: 24 px')
        self.selection_pointer = None
        self.native_selection_cursor = NativeCircleCursor()
        self._space_pan = False
        self.shortcut_tag = f'RBCEditorKeys{id(self)}'
        self.show_lines = tk.BooleanVar(value=True)
        self._image_key = None
        self.preview_mode = tk.StringVar(value=PREVIEW_MODES[0])
        self.invert_preview = tk.BooleanVar(value=False)
        self.brightness = tk.DoubleVar(value=0)
        self.contrast = tk.DoubleVar(value=1)
        self._contrast_after = None
        self.origin_x = 0
        self.review_buttons = []
        sidebar = self.surface(self.editor, padding=12, width=200)
        sidebar.pack(side='right', fill='y')
        self.surface(sidebar, label=True, textvariable=self.acquisition_label).pack(anchor='w', pady=(0, 8))
        self.surface(sidebar, label=True, text='LINESCAN TOOLS', font=('TkDefaultFont', 11, 'bold')).pack(anchor='w', pady=(0, 8))
        readings = ttk.Frame(sidebar)
        readings.pack(fill='x', pady=(0, 4))
        self.readings = ttk.Treeview(readings, columns=('field','value'), show='headings', height=7)
        self.readings.heading('field', text='Measurement')
        self.readings.heading('value', text='Value')
        self.readings.column('field', width=112, stretch=False)
        self.readings.column('value', width=138, stretch=False)
        reading_scroll = ttk.Scrollbar(readings, command=self.readings.yview)
        self.readings.configure(yscrollcommand=reading_scroll.set)
        self.readings.pack(side='left', fill='both', expand=True)
        reading_scroll.pack(side='right', fill='y')
        self.readings.bind('<Double-1>', self.show_editor_field_value)
        ttk.Button(sidebar,text='Metadata',command=self.show_speed_details).pack(fill='x',pady=(0,2))
        for label, mode in [('Add / remove RBC lines', 'add'), ('Pan image', 'pan')]:
            button = ttk.Radiobutton(sidebar, text=label, variable=self.tool, value=mode, command=self.render)
            button.pack(anchor='w', pady=3)
            self.review_buttons.append(button)
        selection = ttk.Frame(sidebar)
        selection.pack(fill='x', pady=(2, 4))
        for label, value in [('Point selection','point'),('Circle selection','circle')]:
            control = ttk.Radiobutton(selection,text=label,variable=self.selection_mode,
                                      value=value,command=self.selection_changed)
            control.pack(side='left')
            self.review_buttons.append(control)
        self.surface(sidebar,label=True,textvariable=self.circle_size_label).pack(anchor='w')
        self.circle_size_control = ttk.Scale(sidebar,from_=8,to=160,variable=self.circle_diameter,
                                             command=self.selection_changed)
        self.circle_size_control.pack(fill='x',pady=(0,4))
        self.review_buttons.append(self.circle_size_control)
        bc = ttk.LabelFrame(sidebar, text='Image preview', padding=6)
        bc.pack(fill='x', pady=4)
        self.preview_control = ttk.Combobox(
            bc, textvariable=self.preview_mode, values=PREVIEW_MODES, state='readonly', width=20)
        self.preview_control.pack(fill='x')
        self.preview_control.bind('<<ComboboxSelected>>', self.adjust_contrast)
        for label, variable, low, high in [('Brightness', self.brightness, -127, 127),
                                          ('Contrast', self.contrast, .25, 4)]:
            ttk.Label(bc, text=label).pack(anchor='w')
            slider = ttk.Scale(bc, from_=low, to=high, variable=variable, command=self.adjust_contrast)
            slider.pack(fill='x')
            self.review_buttons.append(slider)
        preview_actions = ttk.Frame(bc)
        preview_actions.pack(fill='x', pady=(4, 0))
        invert = ttk.Checkbutton(preview_actions, text='Invert', variable=self.invert_preview,
                                 command=self.adjust_contrast)
        invert.pack(side='left')
        self.review_buttons.append(invert)
        button = ttk.Button(preview_actions, text='Reset preview', command=self.reset_preview)
        button.pack(side='right')
        self.review_buttons.append(button)
        ttk.Separator(sidebar).pack(fill='x', pady=10)
        for label, command in [('Clear, edit manually', self.clear_manual), ('Revert to original', self.reset)]:
            button = ttk.Button(sidebar, text=label, command=command, state='disabled')
            button.pack(fill='x', pady=3)
            self.review_buttons.append(button)
        self.favorite_scan = tk.BooleanVar(value=False)
        favorite = ttk.Checkbutton(sidebar, text='Favorite scan', variable=self.favorite_scan,
                                   command=self.set_favorite_scan)
        favorite.pack(anchor='w', pady=(4, 0))
        self.review_buttons.append(favorite)
        buttons = self.surface(sidebar)
        buttons.pack(fill='x')
        for column in range(2):
            buttons.columnconfigure(column, weight=1)
        for n, (label, command) in enumerate([
            ('Zoom +', lambda:self.zoom(1.5)), ('Zoom −', lambda:self.zoom(1/1.5)),
            ('Fit width', self.fit), ('Fit entire image', self.fit_image),
            ('100%', lambda:self.set_zoom(1)), ('Undo', self.undo_edit),
            ('Save', self.save), ('Finish / export', self.finish_review),
            ('Previous', lambda:self.move(-1)), ('Save / Next', lambda:self.move(1))]):
            button = ttk.Button(buttons, text=label, command=command, state='disabled')
            button.grid(row=n//2, column=n%2, sticky='ew', pady=3, padx=1)
            self.review_buttons.append(button)
        check = ttk.Checkbutton(sidebar, text='Show RBC lines', variable=self.show_lines, command=self.render)
        check.pack(anchor='w', pady=10)
        self.review_buttons.append(check)
        self.surface(sidebar, label=True, text='Left click: add • Right click: remove selected\nCircle size is in screen pixels\nHold Space: pan\n+ / −: zoom • Wheel: scroll\nCtrl + wheel: zoom', justify='left').pack(anchor='w', pady=8)
        self.editor_terminal = CyberTerminal(sidebar, height=64)
        self.theme_terminals.append(self.editor_terminal)
        self.editor_sidebar = sidebar
        self.editor_ocean = OceanAquarium(self.editor, height=80)
        self.editor_ocean.configure(width=148)
        self.editor_ocean.full_depth = True
        self.ocean_panels.append(self.editor_ocean)
        self.editor_seattle = SeattleBackdrop(self.editor)
        self.seattle_panels.append(self.editor_seattle)
        viewport = self.surface(self.editor)
        self.editor_viewport = viewport
        viewport.pack(side='left', fill='both', expand=True)
        self.surface(viewport, label=True, textvariable=self.editor_status, padding=8, wraplength=300).pack(fill='x')
        self.training_panel = ttk.LabelFrame(viewport, text='Training Mode', padding=6)
        ttk.Label(self.training_panel, textvariable=self.training_summary, justify='left').pack(anchor='w')
        ttk.Label(self.training_panel, text='Why did the detector disagree?').pack(anchor='w', pady=(4, 0))
        for reason, variable in self.training_reasons.items():
            button = ttk.Checkbutton(self.training_panel, text=reason, variable=variable,
                                     command=self.set_training_reasons)
            button.pack(anchor='w')
            self.review_buttons.append(button)
        frame = self.surface(viewport)
        self.editor_image_frame = frame
        frame.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(frame, background='#202020', highlightthickness=0)
        horizontal = ttk.Scrollbar(frame, orient='horizontal', command=self.canvas.xview)
        vertical = ttk.Scrollbar(frame, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        horizontal.grid(row=1, column=0, sticky='ew')
        vertical.grid(row=0, column=1, sticky='ns')
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self.canvas.bind('<Button-1>', self.click)
        self.canvas.bind('<B1-Motion>', self.drag)
        self.canvas.bind('<Button-3>', self.remove)
        self.canvas.bind('<Button-2>', self.remove)
        self.canvas.bind('<Control-Button-1>', self.remove)
        self.canvas.bind('<Configure>', self.resize_editor)
        self.canvas.bind('<Motion>', self.update_selection_cursor)
        self.canvas.bind('<Enter>', self.update_selection_cursor)
        self.canvas.bind('<Leave>', self.hide_selection_cursor)
        modifiers = ('Control', 'Command') if sys.platform == 'darwin' else ('Control',)
        for modifier in modifiers:
            self.editor.bind(f'<{modifier}-z>', lambda event:self.undo_edit())
            self.editor.bind(f'<{modifier}-s>', lambda event:self.save())
        # Run shortcuts before button/slider class bindings so Space cannot
        # accidentally activate a focused button while the user is panning.
        self.editor.bind_class(self.shortcut_tag, '<KeyPress-space>', self.start_space_pan)
        self.editor.bind_class(self.shortcut_tag, '<KeyRelease-space>', self.stop_space_pan)
        for key in ('plus', 'equal', 'KP_Add'):
            self.editor.bind_class(self.shortcut_tag, f'<KeyPress-{key}>', lambda event:self.key_zoom(1.5))
        for key in ('minus', 'KP_Subtract'):
            self.editor.bind_class(self.shortcut_tag, f'<KeyPress-{key}>', lambda event:self.key_zoom(1/1.5))
        self.editor.bind('<FocusOut>', self.editor_focus_out)
        self.bind_editor_scroll(self.editor)
        self.readings_wheel = MetadataWheelRegion(readings, lambda:self.readings)
        self.readings_wheel.row_height = int(self.style.lookup('Treeview','rowheight') or 20)

    def bind_editor_scroll(self, widget):
        widget.bindtags((self.shortcut_tag,) + widget.bindtags())
        # Widget bindings run before class/toplevel bindings. Returning "break"
        # in wheel() scrolls exactly once, including over buttons and scrollbars.
        bind_scroll_events(widget,self.wheel)
        for child in widget.winfo_children():
            self.bind_editor_scroll(child)

    def open_editor(self, training=None):
        if not self.records or self.busy:
            return
        if training is not None:
            self.training_mode = training and self.developer_mode.get()
        if self.training_mode:
            self.training_panel.pack(fill='x', padx=8, pady=(0, 4), before=self.editor_image_frame)
            self.refresh_training_panel(self.records[self.index])
        else:
            self.training_panel.pack_forget()
        title = 'Training Mode' if self.training_mode else 'Linescan'
        self.editor.title(f'{title} {self.index+1}/{len(self.records)} — {self.records[self.index]["image"]}')
        self.editor.deiconify()
        self.editor.lift()
        self.editor.update_idletasks()

    def refresh_training_panel(self, rec):
        added, removed = review_discrepancy(rec)
        self.training_summary.set(
            f'Automatic: {len(rec["automatic_peaks"])}   Current: {len(rec["peaks"])}\n'
            f'Count difference: {added - removed:+d}   Added: {added}   Removed: {removed}')
        for reason, variable in self.training_reasons.items():
            variable.set(reason in rec.get('training_reasons', []))

    def set_training_reasons(self):
        rec = self.records[self.index]
        rec['training_reasons'] = [reason for reason, selected in self.training_reasons.items() if selected.get()]

    def close_editor(self):
        if self.save():
            self.stop_space_pan()
            self.editor.withdraw()

    def resize_editor(self, event):
        if self.records and hasattr(self, 'image'):
            self.render()

    def drag(self, event):
        if self.active_tool() == 'pan' and not self.busy:
            self.canvas.scan_dragto(event.x, event.y, gain=1)

    def active_tool(self):
        return 'pan' if self._space_pan else self.tool.get()

    def start_space_pan(self, event=None):
        if self.records and not self.busy:
            self._space_pan = True
            self.canvas.configure(cursor='fleur')
            self.update_selection_cursor()
        return 'break'

    def stop_space_pan(self, event=None):
        self._space_pan = False
        self.canvas.configure(cursor='fleur' if self.active_tool() == 'pan' else 'crosshair')
        self.update_selection_cursor()
        return 'break'

    def editor_focus_out(self, event):
        def release_if_outside():
            focus = self.editor.focus_get()
            if focus is None or focus.winfo_toplevel() != self.editor:
                self.stop_space_pan()
        self.root.after_idle(release_if_outside)

    def key_zoom(self, factor):
        if self.records and not self.busy:
            self.zoom(factor)
        return 'break'

    def wheel(self,event,precise=False):
        if not self.records or self.busy:
            return 'break'
        dx,dy=wheel_pixels(event,precise=precise)
        if not dx and not dy:
            return 'break'
        if getattr(event,'state',0)&0x4:
            self.wheel_zoom_pending=getattr(self,'wheel_zoom_pending',0.0)+(dy or dx)
            if getattr(self,'wheel_zoom_timer',None) is None:
                self.wheel_zoom_timer=self.root.after(30,self.flush_wheel_zoom)
        else:
            if not hasattr(self,'wheel_accumulator'):
                self.wheel_accumulator=PixelScrollAccumulator()
            dx,dy=self.wheel_accumulator.take(dx,dy)
            scroll_canvas_pixels(self.canvas,dx,dy)
            if hasattr(self,'selection_mode'):
                self.update_selection_cursor()
        return 'break'

    def flush_wheel_zoom(self):
        self.wheel_zoom_timer=None
        pixels=getattr(self,'wheel_zoom_pending',0.0)
        self.wheel_zoom_pending=0.0
        if self.records and not self.busy and pixels:
            exponent=max(-5,min(5,-pixels/48))
            self.zoom(1.2**exponent)

    def configure_calibration(self):
        settings = calibration_dialog(self.root, self.calibration_settings)
        if settings is not None:
            self.calibration_settings = settings

    def choose_source(self):
        value = filedialog.askdirectory(title='Choose raw linescan experiment folder or collected_ome_tif')
        if value:
            self.source.set(value)

    def choose_fiji(self):
        value = filedialog.askopenfilename(parent=self.root, title='Choose the Fiji app or launcher')
        if value:
            self.fiji.set(value)

    def write_log(self, text):
        self.log.append(text)

    def set_busy(self, busy):
        self.busy = busy
        self.worker_control.configure(state='disabled' if busy else 'normal')
        self.calibration_button.configure(state='disabled' if busy else 'normal')
        self.developer_control.configure(state='disabled' if busy else 'normal')
        self.column_review_control.configure(state='disabled' if busy else 'normal')
        self.adaptive_peak_control.configure(state='disabled' if busy else 'readonly')
        self.preview_control.configure(state='disabled' if busy else 'readonly')
        for button in (self.run_button, self.resume_button):
            button.configure(state='disabled' if busy else 'normal')
        self.open_editor_button.configure(state='normal' if self.records and not busy else 'disabled')
        self.training_button.configure(state='normal' if self.records and not busy else 'disabled')
        for button in self.review_buttons:
            button.configure(state='normal' if self.records and not busy else 'disabled')
        self.circle_size_control.configure(state='normal' if self.records and not busy and self.selection_mode.get()=='circle' else 'disabled')

    def run(self):
        if self.records and not self.save():
            return
        try:
            from PIL import Image, ImageTk
            source = Path(self.source.get()).expanduser().resolve()
            fiji_path = self.fiji.get().strip()
            executable = resolve_fiji(Path(fiji_path).expanduser()) if fiji_path else None
            duration = float(self.duration.get())
            workers = self.workers.get()
            detector_mode = self.detector_mode.get() if self.developer_mode.get() else DEFAULT_DETECTOR
            if not 1 <= workers <= 8:
                raise ValueError('Simultaneous images must be between 1 and 8.')
            if not source.is_dir() or not self.source.get():
                raise ValueError('Choose an existing source folder.')
            if executable is None:
                raise ValueError('Use Browse beside Fiji to choose the app or launcher. You can also enter its installation folder.')
            if not math.isfinite(duration) or duration <= 0:
                raise ValueError('Fallback duration must be a positive number.')
        except (ValueError, ImportError, OSError, tk.TclError) as exc:
            message = path_error_message(exc)
            if isinstance(exc, ImportError):
                message += '\nRun First Time Setup to install the app dependencies.'
            messagebox.showerror('Cannot start', message)
            return
        # Every run is isolated, preserving previous analyses and source files.
        self.set_busy(True)
        self.status.set('Finding linescan channels…')
        self.progress.configure(mode='indeterminate')
        self.progress.start(15)
        self.progress_text.set('Finding channels…')
        threading.Thread(target=self.worker, args=(source, None, executable, duration, workers),
                         kwargs={'adaptive_peaks': detector_mode == 'Experimental crowded-scan',
                                 'count_profiles': detector_mode == 'Three count profiles (trial)',
                                 'evidence_recovery': detector_mode == DEFAULT_DETECTOR,
                                 'review_columns': self.review_columns.get(),
                                 'calibration_settings': self.calibration_settings},
                         daemon=True).start()

    def worker(self, source, output, executable, duration, workers=1, *, adaptive_peaks=False,
               count_profiles=False, evidence_recovery=None, review_columns=False,
               calibration_settings=(None, None, False)):
        if evidence_recovery is None:
            evidence_recovery = not (adaptive_peaks or count_profiles)
        processes = []
        try:
            log = lambda line: self.events.put(('log', line))
            if output is None:
                inventory = channel_inventory(discover_flux_images(source))
                if not inventory:
                    raise ValueError('No TIFF linescans found in the selected folder.')
                reply = queue.Queue()
                self.events.put(('channel_selection', (inventory, reply)))
                channels = reply.get()
                if channels is None:
                    self.events.put(('cancelled', 'Channel selection'))
                    return
                output = create_run_folder(source)
                self.events.put(('status', 'Collecting selected images and metadata…'))
                records = prepare(source, output, log, channels=channels, calibration_settings=calibration_settings)
            else:
                records = prepare(source, output, log)
            if not records:
                raise ValueError('No images to analyze.')
            if review_columns:
                reply = queue.Queue()
                self.events.put(('column_review', (records, output, reply)))
                selections = reply.get()
                if selections is None:
                    self.events.put(('cancelled', None))
                    return
                for index, columns in selections.items():
                    records[index]['analysis_columns'] = columns
            profile = 'v16-crowded-experimental' if adaptive_peaks else 'v16-standard'
            if count_profiles:
                profile = 'v17-count-profiles-trial'
            if evidence_recovery:
                profile = 'v18-evidence-recovery'
            for record in records:
                record['detector_profile'] = profile
            workers = min(max(1, workers), len(records))
            self.events.put(('log', f'Analyzing {len(records)} images with {workers} Fiji worker(s). Output: {output}'))
            if adaptive_peaks:
                self.events.put(('log', 'Experimental crowded-scan detection enabled.'))
            if count_profiles:
                self.events.put(('log', 'Three count profiles trial enabled.'))
            if evidence_recovery:
                self.events.put(('log', 'Evidence-guided recovery enabled.'))
            self.events.put(('status', f'Analyzing up to {workers} images simultaneously. The editor opens when the batch finishes.'))
            self.events.put(('progress', (0, len(records))))
            with ExitStack() as stack:
                summary = stack.enter_context((output / 'fiji.log').open('w'))
                jobs = []
                for worker in range(workers):
                    indices = list(range(worker, len(records), workers))
                    macro = output / ('run_analysis.ijm' if workers == 1 else f'run_analysis_worker_{worker+1}.ijm')
                    marker = 'complete.txt' if workers == 1 else f'worker_{worker+1}_complete.txt'
                    if workers == 1:
                        macro.write_text(build_macro(records, output, duration, adaptive_peaks=adaptive_peaks,
                                                     count_profiles=count_profiles,
                                                     evidence_recovery=evidence_recovery), encoding='utf-8')
                        log = summary
                    else:
                        macro.write_text(build_macro(records, output, duration, indices=indices,
                                                     completion_name=marker, adaptive_peaks=adaptive_peaks,
                                                     count_profiles=count_profiles,
                                                     evidence_recovery=evidence_recovery), encoding='utf-8')
                        log = stack.enter_context((output / f'fiji_worker_{worker+1}.log').open('w'))
                        summary.write(f'Worker {worker+1}: {len(indices)} images; log: {log.name}\n')
                        summary.flush()
                    process = subprocess.Popen([str(executable), '--headless', '--console', '-macro', str(macro)], stdout=log, stderr=subprocess.STDOUT)
                    processes.append(process)
                    jobs.append((process, output / marker, log.name))
                self.processes = processes
                self.process = processes[0]
                completed = -1
                while jobs:
                    count = completed_image_count(output, len(records))
                    if count != completed:
                        completed = count
                        self.events.put(('progress', (count, len(records))))
                    for job in jobs[:]:
                        process, marker, log_name = job
                        try:
                            code = process.wait(timeout=0.1)
                        except subprocess.TimeoutExpired:
                            continue
                        if code or not marker.exists():
                            raise RuntimeError(f'Fiji worker did not complete (exit {code}). See {log_name}.')
                        jobs.remove(job)
                if completed_image_count(output, len(records)) != len(records):
                    raise RuntimeError('Fiji finished without all expected image results. See the worker logs.')
                (output / 'complete.txt').write_text('complete')
            self.events.put(('progress', (len(records), len(records))))
            self.events.put(('status', 'Saving measurements and review session…'))
            import_detections(records, output)
            self.events.put(('done', (records, output)))
        except Exception as exc:
            for process in processes:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
            self.events.put(('error', path_error_message(exc)))
        finally:
            self.process = None
            self.processes = []

    def poll(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == 'log': self.write_log(value)
                elif kind == 'status': self.status.set(value)
                elif kind == 'progress':
                    done, total = value
                    self.progress.stop()
                    self.progress.configure(mode='determinate', maximum=max(total, 1), value=done)
                    self.progress_text.set(f'{done} / {total} images complete ({done/total:.0%})' if total else 'No images')
                elif kind == 'channel_selection':
                    inventory, reply = value
                    self.progress_text.set('Select channels')
                    try:
                        reply.put(select_channels(self.root, inventory))
                    except tk.TclError as exc:
                        reply.put(None)
                        messagebox.showerror('Cannot open channel selection', str(exc), parent=self.root)
                elif kind == 'column_review':
                    from column_selection import FluxColumnReview

                    records, output, reply = value
                    self.progress.stop()
                    self.progress_text.set('Select vessel columns')
                    self.status.set('Review scan columns before starting Flux analysis.')
                    try:
                        FluxColumnReview(self.root, records, output, reply)
                    except (OSError, tk.TclError) as exc:
                        reply.put(None)
                        messagebox.showerror('Cannot open column selection', str(exc), parent=self.root)
                elif kind == 'cancelled':
                    self.progress.stop()
                    self.progress_text.set('Ready')
                    self.set_busy(False)
                    self.status.set(f'{value or "Column selection"} cancelled. Analysis did not start.')
                elif kind == 'error':
                    self.progress.stop()
                    self.progress_text.set('Analysis stopped')
                    self.set_busy(False)
                    self.status.set('Analysis stopped. See error and Fiji log.')
                    messagebox.showerror('Analysis failed', value)
                elif kind == 'done':
                    self.records, self.output = value
                    self.index = 0
                    self.set_busy(False)
                    self.progress.stop()
                    self.progress.configure(mode='determinate', maximum=len(self.records), value=len(self.records))
                    self.progress_text.set(f'{len(self.records)} / {len(self.records)} images complete (100%)')
                    self.status.set(f'Analysis complete. Results: {self.output}')
                    self.load()
        except queue.Empty:
            pass
        self.root.after(150, self.poll)

    def resume(self):
        path = filedialog.askopenfilename(title='Choose session.json in an RBC Analysis folder', filetypes=[('Review session', '*.json')])
        if not path: return
        try:
            from PIL import Image, ImageTk
            records = json.loads(Path(path).read_text())
            output = Path(path).parent
            if not records or not all((output / 'previews' / f'{n}.png').exists() for n in range(len(records))):
                raise ValueError('Session has no images or is missing its previews.')
            for rec in records:
                for key in ('image', 'peaks', 'automatic_peaks', 'meta', 'angle', 'reviewed'):
                    rec[key]
            if self.records and not self.save(): return
            restore_acquisition_metadata(records, output)
            self.records, self.output = records, output
            self.index = next((i for i,r in enumerate(records) if not r['reviewed']), 0)
            self.set_busy(False)
            self.load()
        except Exception as exc:
            messagebox.showerror('Could not open session', str(exc))

    def load(self):
        if getattr(self,'wheel_zoom_timer',None) is not None:
            self.root.after_cancel(self.wheel_zoom_timer)
            self.wheel_zoom_timer=None
        self.wheel_zoom_pending=0.0
        self.wheel_accumulator=PixelScrollAccumulator()
        from PIL import Image
        with Image.open(self.output / 'previews' / f'{self.index}.png') as image:
            self.image = image.convert('RGB')
        if getattr(self, 'visibility_output', None) != self.output:
            self.visible_fields = read_visibility(self.output)
            self.visibility_output = self.output
        if not hasattr(self, 'raw_metadata_cache'):
            self.raw_metadata_cache = {}
        metadata_key = (str(self.output), self.records[self.index]['image'])
        if metadata_key not in self.raw_metadata_cache:
            self.raw_metadata_cache[metadata_key] = metadata_for_record(self.records[self.index], self.output)
        self.raw_metadata = self.raw_metadata_cache[metadata_key]
        self.undo = []
        self.favorite_scan.set(self.records[self.index].get('favorite', False))
        self._image_key = None
        self.reset_contrast()
        self.open_editor()
        self.fit()
        if getattr(self, 'metadata_window', None) is not None and self.metadata_window.winfo_exists():
            self.refresh_metadata_browser()

    def fit(self):
        if not self.records: return
        self.scale = min(8, max(.02, (self.canvas.winfo_width()-24)/self.image.width))
        self.render()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.update_selection_cursor()

    def fit_image(self):
        if not self.records: return
        self.scale = max(.005, min((self.canvas.winfo_width()-24)/self.image.width,
                                  (self.canvas.winfo_height()-24)/self.image.height, 8))
        self.render()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)
        self.update_selection_cursor()

    def zoom(self, factor):
        if self.records:
            self.set_zoom(self.scale * factor)

    def set_zoom(self, scale):
        if not self.records: return
        old_scale = self.scale
        center_y = self.canvas.canvasy(self.canvas.winfo_height()/2)/old_scale
        self.scale = min(8, max(.005, scale))
        self.render()
        height = max(self.canvas.winfo_height(), round(self.image.height*self.scale))
        self.canvas.yview_moveto(max(0, (center_y*self.scale-self.canvas.winfo_height()/2)/height))
        self.update_selection_cursor()

    def render(self):
        if not self.records or not hasattr(self, 'image'): return
        from PIL import Image, ImageTk
        w,h = max(1, round(self.image.width*self.scale)), max(1, round(self.image.height*self.scale))
        # Overlay edits reuse the bitmap. Display settings affect only this copy.
        settings = (self.preview_mode.get(), self.invert_preview.get(),
                    self.brightness.get(), self.contrast.get())
        key = (self.index, w, h, *settings)
        if key != self._image_key:
            display = prepare_preview(self.image, *settings)
            # Enlarging should reveal source pixels rather than blur their boundaries.
            resampling = Image.Resampling.NEAREST if self.scale >= 1 else Image.Resampling.LANCZOS
            self.photo = ImageTk.PhotoImage(display.resize((w,h), resampling))
            self.canvas.delete('bitmap')
            self.canvas.create_image(0, 0, image=self.photo, anchor='nw', tags='bitmap')
            self._image_key = key
        self.origin_x = max(12, (self.canvas.winfo_width()-w)/2)
        self.canvas.coords('bitmap', self.origin_x, 0)
        self.canvas.delete('lines')
        rec = self.records[self.index]
        if self.training_mode:
            self.refresh_training_panel(rec)
        self.selection_peaks = sorted(rec['peaks'])
        slope = streak_slope(rec)
        if self.show_lines.get() and slope is not None:
            for y in rec['peaks']:
                self.canvas.create_line(self.origin_x, y*self.scale,
                    self.origin_x+(self.image.width-1)*self.scale,
                    (y-(self.image.width-1)*slope)*self.scale,
                    fill='#ff3030', width=1, tags='lines')
        self.canvas.configure(scrollregion=(0,0,max(w+24,self.canvas.winfo_width()),max(h,self.canvas.winfo_height())))
        reviewed = sum(r['reviewed'] for r in self.records)
        self.editor_status.set(f'{self.index+1}/{len(self.records)} • {self.scale:.0%} • {reviewed} reviewed')
        fields = editor_fields(rec, getattr(self, 'raw_metadata', {}))
        self.current_metadata_fields = fields
        visible = getattr(self, 'visible_fields', DEFAULT_FIELDS)
        self.acquisition_label.set('\n'.join(f'{key}: {fields[key]}' for key in ('Date','Time') if key in visible))
        # Avoid rebuilding selected readings when only the image display changes.
        rows = [(key, fields.get(key,'N/A')) for key in visible if key not in ('Date','Time')]
        if rows != getattr(self, 'reading_rows', None):
            self.reading_rows = rows
            self.readings.delete(*self.readings.get_children())
            for key, value in rows:
                self.readings.insert('', 'end', values=(key, value))
        for key, variable in getattr(self, 'metadata_value_vars', {}).items():
            variable.set(self.metadata_preview(fields.get(key,'N/A')))
        self.canvas.configure(cursor='fleur' if self.active_tool() == 'pan' else 'crosshair')
        self.update_selection_cursor()

    def show_speed_details(self):
        if not self.records:
            messagebox.showinfo('Scan metadata','Open a review image to inspect its calibration.',parent=self.editor)
            return
        text = (
            'Current measurement values and their display switches are on the Display switches tab.\n\n'
            'Flux = reviewed RBC count / frame duration (s).\n'
            'Velocity and lineal density are available through LSPIV and the Data Compiler.\n\n'
            'XML and ENV values include instrument settings which may describe the overview image or '
            'other channels. Use the frame-level XML scan line period for linescan timing.\n'
            'Date/time use the instrument clock; the files do not specify a timezone.\n\n'
            'References: Kleinfeld et al. (1998); Drew et al. (2010); Chaigneau et al. (2019). '
            'Full measurement notes are included in the exported workbook.')
        existing = getattr(self, 'metadata_window', None)
        if existing is not None and existing.winfo_exists():
            existing.deiconify()
            existing.lift()
            self.refresh_metadata_browser()
            return
        window = self.metadata_window = tk.Toplevel(self.editor)
        window.title('Scan metadata and editor display')
        window.geometry('1000x720')
        window.minsize(680,480)
        notebook = ttk.Notebook(window)
        notebook.pack(fill='both',expand=True)
        metadata = ttk.Frame(notebook, padding=10)
        xml_tab = ttk.Frame(notebook, padding=10)
        notes = ttk.Frame(notebook, padding=10)
        notebook.add(metadata, text='Display switches')
        notebook.add(xml_tab, text='Metadata')
        notebook.add(notes, text='Documentation')
        self.metadata_notebook = notebook
        self.xml_source_label = tk.StringVar()
        ttk.Label(xml_tab,textvariable=self.xml_source_label,wraplength=900).pack(anchor='w',pady=(0,6))
        ttk.Button(xml_tab,text='Copy XML',command=lambda:self.copy_metadata_text(self.metadata_xml_text)).pack(anchor='w',pady=(0,6))
        xml_frame = ttk.Frame(xml_tab)
        xml_frame.pack(fill='both',expand=True)
        self.metadata_xml_text = tk.Text(xml_frame,wrap='none',font='TkFixedFont',padx=8,pady=8)
        xml_vertical = ttk.Scrollbar(xml_frame,command=self.metadata_xml_text.yview)
        xml_horizontal = ttk.Scrollbar(xml_frame,orient='horizontal',command=self.metadata_xml_text.xview)
        self.metadata_xml_text.configure(yscrollcommand=xml_vertical.set,xscrollcommand=xml_horizontal.set,state='disabled')
        self.metadata_xml_text.grid(row=0,column=0,sticky='nsew')
        xml_vertical.grid(row=0,column=1,sticky='ns')
        xml_horizontal.grid(row=1,column=0,sticky='ew')
        xml_frame.rowconfigure(0,weight=1)
        xml_frame.columnconfigure(0,weight=1)
        self.xml_display_key = None
        self.documentation_documents = documentation_documents(Path(__file__).resolve().parent.parent,text)
        docs_toolbar = ttk.Frame(notes)
        docs_toolbar.pack(fill='x',pady=(0,8))
        ttk.Label(docs_toolbar,text='Document:').pack(side='left')
        self.documentation_choice = tk.StringVar(value='SOP' if 'SOP' in self.documentation_documents else 'Measurements and calibration')
        documents = ttk.Combobox(docs_toolbar,textvariable=self.documentation_choice,
                                 values=list(self.documentation_documents),state='readonly',width=38)
        documents.pack(side='left',padx=8)
        documents.bind('<<ComboboxSelected>>',lambda event:self.refresh_documentation())
        ttk.Button(docs_toolbar,text='Copy document',command=lambda:self.copy_metadata_text(self.documentation_text)).pack(side='left')
        self.documentation_text = note_text = tk.Text(notes,wrap='word',padx=12,pady=12)
        note_scroll = ttk.Scrollbar(notes,command=note_text.yview)
        note_text.configure(yscrollcommand=note_scroll.set)
        note_scroll.pack(side='right',fill='y')
        note_text.pack(fill='both',expand=True)
        self.refresh_documentation()
        ttk.Label(metadata, text='Switch fields on to show them in the editor. Choices apply to every scan in this run.').pack(anchor='w')
        ttk.Label(metadata, text='Raw XML / ENV / TIFF fields are acquisition settings, not additional validated measurements. Click a value to read or copy it in full.').pack(anchor='w',pady=(0,8))
        toolbar = ttk.Frame(metadata)
        toolbar.pack(fill='x')
        ttk.Label(toolbar,text='Search:').pack(side='left')
        self.metadata_search = tk.StringVar()
        ttk.Entry(toolbar,textvariable=self.metadata_search).pack(side='left',fill='x',expand=True,padx=6)
        ttk.Button(toolbar,text='Default fields',command=self.reset_metadata_visibility).pack(side='left')
        self.metadata_search.trace_add('write',lambda *args:self.refresh_metadata_browser())
        self.metadata_count = tk.StringVar()
        ttk.Label(metadata,textvariable=self.metadata_count).pack(anchor='w',pady=6)
        navigation = ttk.Frame(metadata)
        navigation.pack(fill='x',side='bottom')
        ttk.Button(navigation,text='Previous page',command=lambda:self.change_metadata_page(-1)).pack(side='left')
        ttk.Button(navigation,text='Next page',command=lambda:self.change_metadata_page(1)).pack(side='left',padx=6)
        self.metadata_canvas = tk.Canvas(metadata,highlightthickness=0)
        scrollbar = ttk.Scrollbar(metadata,command=self.metadata_canvas.yview)
        self.metadata_canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side='right',fill='y')
        self.metadata_canvas.pack(side='left',fill='both',expand=True)
        self.metadata_body = ttk.Frame(self.metadata_canvas)
        body_id = self.metadata_canvas.create_window(0,0,window=self.metadata_body,anchor='nw')
        self.metadata_body.bind('<Configure>',lambda e:self.metadata_canvas.configure(scrollregion=self.metadata_canvas.bbox('all')))
        self.metadata_canvas.bind('<Configure>',lambda e:self.metadata_canvas.itemconfigure(body_id,width=e.width))
        self.metadata_wheel = MetadataWheelRegion(window,
            lambda: note_text if notebook.select()==str(notes) else self.metadata_xml_text if notebook.select()==str(xml_tab) else self.metadata_canvas)
        self.refresh_metadata_browser()

    def copy_metadata_text(self, widget):
        self.metadata_window.clipboard_clear()
        self.metadata_window.clipboard_append(widget.get('1.0','end-1c'))

    def refresh_documentation(self):
        self.documentation_text.configure(state='normal')
        self.documentation_text.delete('1.0','end')
        self.documentation_text.insert('1.0',self.documentation_documents.get(self.documentation_choice.get(),'Document unavailable.'))
        self.documentation_text.configure(state='disabled')
        self.documentation_text.yview_moveto(0)

    def refresh_metadata_xml(self):
        key=(str(self.output),self.records[self.index]['image'])
        if key==self.xml_display_key:
            return
        source,xml=associated_xml(self.records[self.index],self.output,getattr(self,'raw_metadata',{}))
        self.xml_source_label.set(source)
        self.metadata_xml_text.configure(state='normal')
        self.metadata_xml_text.delete('1.0','end')
        self.metadata_xml_text.insert('1.0',xml)
        self.metadata_xml_text.configure(state='disabled')
        self.metadata_xml_text.yview_moveto(0)
        self.metadata_xml_text.xview_moveto(0)
        self.xml_display_key=key

    @staticmethod
    def metadata_preview(value):
        text = str(value).replace('\n',' ')
        return text if len(text)<=110 else text[:107]+'…'

    def show_metadata_value(self,key):
        value = self.current_metadata_fields.get(key,'N/A')
        window = tk.Toplevel(self.metadata_window if getattr(self,'metadata_window',None) is not None and self.metadata_window.winfo_exists() else self.editor)
        window.title('Metadata value')
        window.geometry('800x440')
        ttk.Label(window,text=key,wraplength=760).pack(anchor='w',padx=12,pady=8)
        text = tk.Text(window,wrap='word',padx=10,pady=10)
        scroll = ttk.Scrollbar(window,command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y')
        text.pack(fill='both',expand=True)
        text.insert('1.0',value)
        text.configure(state='disabled')
        window.metadata_wheel = MetadataWheelRegion(window, lambda:text)

    def show_editor_field_value(self,event):
        item=self.readings.identify_row(event.y)
        if item:
            key=self.readings.item(item,'values')[0]
            self.show_metadata_value(key)
        return 'break'

    def persist_metadata_visibility(self):
        try:
            write_visibility(self.output,self.visible_fields)
        except OSError as exc:
            messagebox.showerror('Could not save display choices',str(exc),parent=self.metadata_window)
        self.render()

    def toggle_metadata_field(self,key,variable):
        if variable.get() and key not in self.visible_fields:
            self.visible_fields.append(key)
        elif not variable.get() and key in self.visible_fields:
            self.visible_fields.remove(key)
        self.persist_metadata_visibility()

    def reset_metadata_visibility(self):
        self.visible_fields = DEFAULT_FIELDS.copy()
        self.persist_metadata_visibility()
        self.refresh_metadata_browser()

    def change_metadata_page(self,delta):
        self.metadata_page=max(0,min(self.metadata_pages-1,self.metadata_page+delta))
        self.refresh_metadata_browser(reset=False)

    def refresh_metadata_browser(self,reset=True):
        if reset: self.metadata_page=0
        window=self.metadata_window
        window.title('Scan metadata — '+self.records[self.index]['image'])
        self.refresh_metadata_xml()
        query=self.metadata_search.get().strip().lower()
        fields=self.current_metadata_fields
        keys=[key for key,value in fields.items() if not query or query in key.lower() or query in str(value).lower()]
        self.metadata_pages=max(1,math.ceil(len(keys)/40))
        start=self.metadata_page*40
        self.metadata_count.set(f'{len(keys)} matching fields • Page {self.metadata_page+1}/{self.metadata_pages} • {len(self.visible_fields)} shown in editor')
        for child in self.metadata_body.winfo_children(): child.destroy()
        self.metadata_value_vars={}
        self.metadata_switch_vars=[]
        for key in keys[start:start+40]:
            row=ttk.Frame(self.metadata_body,padding=(4,6))
            row.pack(fill='x')
            variable=tk.BooleanVar(value=key in self.visible_fields)
            self.metadata_switch_vars.append(variable)
            ttk.Checkbutton(row,text='Show',variable=variable,
                            command=lambda k=key,v=variable:self.toggle_metadata_field(k,v)).pack(side='left',anchor='n')
            ttk.Label(row,text=key,wraplength=390,width=48).pack(side='left',anchor='n',padx=8)
            value=tk.StringVar(value=self.metadata_preview(fields[key]))
            self.metadata_value_vars[key]=value
            ttk.Button(row,textvariable=value,command=lambda k=key:self.show_metadata_value(k)).pack(side='left',fill='x',expand=True,anchor='n')
        self.metadata_wheel.attach()
        self.metadata_wheel.motion = PixelScrollAccumulator()
        self.metadata_canvas.yview_moveto(0)


    def selection_radius(self):
        return max(4,min(80,self.circle_diameter.get()/2)) if self.selection_mode.get()=='circle' else 4

    def selection_changed(self, value=None):
        diameter = round(self.circle_diameter.get())
        self.circle_size_label.set(f'Circle size: {diameter} px (diameter)')
        self.circle_size_control.configure(state='normal' if self.selection_mode.get()=='circle' and not self.busy else 'disabled')
        self.update_selection_cursor()

    def restore_selection_cursor(self):
        native = getattr(self,'native_selection_cursor',None)
        if native is not None and native.active:
            native.restore()
            self.canvas.configure(cursor='fleur' if self.active_tool()=='pan' else 'crosshair')

    def hide_selection_cursor(self, event=None):
        self.restore_selection_cursor()
        self.selection_pointer = None
        self.canvas.itemconfigure('selection_cursor', state='hidden')

    def update_selection_cursor(self, event=None):
        if (not self.records or self.busy or self.active_tool()=='pan' or
                not hasattr(self,'image')):
            self.restore_selection_cursor()
            self.canvas.itemconfigure('selection_cursor',state='hidden')
            return
        # Read the current OS pointer, rather than replaying coordinates from
        # motion events queued while a theme frame was being rendered.
        if event is not None:
            px = self.canvas.winfo_pointerx()-self.canvas.winfo_rootx()
            py = self.canvas.winfo_pointery()-self.canvas.winfo_rooty()
            self.selection_pointer = (px,py)
        if self.selection_pointer is None:
            return
        px, py = self.selection_pointer
        cx, cy = self.canvas.canvasx(px), self.canvas.canvasy(py)
        x, y = (cx-self.origin_x)/self.scale, cy/self.scale
        if not (0<=px<self.canvas.winfo_width() and 0<=py<self.canvas.winfo_height() and
                0<=x<self.image.width and 0<=y<self.image.height):
            self.restore_selection_cursor()
            self.canvas.itemconfigure('selection_cursor',state='hidden')
            return
        if not hasattr(self,'selection_items'):
            self.selection_items = {
                'highlight':self.canvas.create_line(0,0,0,0,fill='#ffd166',width=2,tags='selection_cursor',state='hidden'),
                'outer':self.canvas.create_oval(0,0,0,0,outline='#101010',width=2,tags='selection_cursor',state='hidden'),
                'inner':self.canvas.create_oval(0,0,0,0,outline='#ffffff',width=1,tags='selection_cursor',state='hidden'),
                'point':self.canvas.create_oval(0,0,0,0,fill='#ffffff',outline='#101010',tags='selection_cursor',state='hidden')}
            self.selection_highlights = [self.selection_items['highlight']]
        items=self.selection_items
        radius = self.selection_radius()
        circle = self.selection_mode.get()=='circle'
        native = getattr(self,'native_selection_cursor',None)
        system_ring = circle and native is not None and native.show(radius*2)
        if not circle:
            self.restore_selection_cursor()
        for key in ('outer','inner'):
            self.canvas.coords(items[key],cx-radius,cy-radius,cx+radius,cy+radius)
            self.canvas.itemconfigure(items[key],state='normal' if circle and not system_ring else 'hidden')
        self.canvas.coords(items['point'],cx-2,cy-2,cx+2,cy+2)
        self.canvas.itemconfigure(items['point'],state='hidden' if circle else 'normal')
        rec=self.records[self.index]
        slope=streak_slope(rec)
        hits=[]
        if slope is not None and self.show_lines.get():
            # Parallel lines outside this intercept interval cannot touch the
            # cursor. Bisect avoids testing every streak on each movement.
            from bisect import bisect_left, bisect_right
            intercept=y+x*slope
            tolerance=radius*math.hypot(1,slope)/self.scale
            peaks=self.selection_peaks
            candidates=peaks[bisect_left(peaks,intercept-tolerance):bisect_right(peaks,intercept+tolerance)]
            hits=streaks_in_radius(candidates,x,y,slope,self.image.width,self.image.height,self.scale,radius)
            if not circle:
                hits=hits[:1]
        # Reuse a pool of highlight items so bulk preview does not recreate
        # canvas graphics on each mouse movement.
        while len(self.selection_highlights)<len(hits):
            item=self.canvas.create_line(0,0,0,0,fill='#ffd166',width=2,
                                         tags='selection_cursor',state='hidden')
            self.canvas.tag_lower(item,items['outer'])
            self.selection_highlights.append(item)
        for index,item in enumerate(self.selection_highlights):
            if index>=len(hits):
                self.canvas.itemconfigure(item,state='hidden')
                continue
            ax,ay,bx,by=streak_segment(hits[index],slope,self.image.width,self.image.height)
            self.canvas.coords(item,self.origin_x+ax*self.scale,ay*self.scale,
                               self.origin_x+bx*self.scale,by*self.scale)
            self.canvas.itemconfigure(item,state='normal')
        self.canvas.tag_raise('selection_cursor')

    def click(self, event):
        self.canvas.focus_set()
        if self.active_tool() == 'pan':
            self.canvas.scan_mark(event.x, event.y)
            return
        return self.edit(event, False)

    def remove(self, event):
        if self.active_tool() != 'pan':
            self.edit(event, True)
        return 'break'

    def edit(self, event, remove):
        if not self.records or self.busy: return
        x,y = (self.canvas.canvasx(event.x)-self.origin_x)/self.scale, self.canvas.canvasy(event.y)/self.scale
        if not (0<=x<self.image.width and 0<=y<self.image.height): return
        rec = self.records[self.index]
        slope = streak_slope(rec)
        if slope is None:
            messagebox.showerror('Streak angle unavailable','This image has no valid streak angle. Reanalyze it before editing lines.',parent=self.editor)
            return
        intercept = y+x*slope
        peaks = rec['peaks']
        before = peaks.copy()
        if remove:
            hits = streaks_in_radius(peaks,x,y,slope,self.image.width,self.image.height,
                                    self.scale,self.selection_radius())
            if self.selection_mode.get()=='point':
                if hits:
                    peaks.remove(hits[0])
            elif hits:
                selected=set(hits)
                peaks[:]=[peak for peak in peaks if peak not in selected]
        elif not any(abs(p-intercept)<.5 for p in peaks):
            peaks.append(intercept)
            peaks.sort()
        if peaks == before:
            return
        self.undo.append((before, rec.get('manual_count', False)))
        rec['reviewed'] = False
        self.render()

    def set_favorite_scan(self):
        if self.records and not self.busy:
            self.records[self.index]['favorite'] = self.favorite_scan.get()

    def undo_edit(self):
        if self.undo:
            rec = self.records[self.index]
            rec['peaks'], rec['manual_count'] = self.undo.pop()
            rec['reviewed'] = False
            self.render()

    def reset(self):
        if self.records:
            rec = self.records[self.index]
            self.undo.append((rec['peaks'].copy(), rec.get('manual_count', False)))
            rec['peaks'] = rec['automatic_peaks'].copy()
            rec['manual_count'] = False
            rec['reviewed'] = False
            self.tool.set('add')
            self.show_lines.set(True)
            self.reset_contrast()
            self.render()

    def clear_manual(self):
        if not self.records or self.busy: return
        rec = self.records[self.index]
        self.undo.append((rec['peaks'].copy(), rec.get('manual_count', False)))
        rec['peaks'] = []
        rec['manual_count'] = True
        rec['reviewed'] = False
        self.tool.set('add')
        self.show_lines.set(True)
        self.render()

    def adjust_contrast(self, value=None):
        if self._contrast_after is not None:
            self.root.after_cancel(self._contrast_after)
        self._contrast_after = self.root.after(40, self.draw_contrast)

    def draw_contrast(self):
        self._contrast_after = None
        self.render()

    def reset_contrast(self):
        if self._contrast_after is not None:
            self.root.after_cancel(self._contrast_after)
            self._contrast_after = None
        self.brightness.set(0)
        self.contrast.set(1)
        self.render()

    def reset_preview(self):
        self.preview_mode.set(PREVIEW_MODES[0])
        self.invert_preview.set(False)
        self.reset_contrast()

    def save(self):
        if not self.records: return True
        try:
            from PIL import ImageDraw
            rec = self.records[self.index]
            annotated = self.image.copy()
            draw = ImageDraw.Draw(annotated)
            slope = streak_slope(rec)
            for y in (rec['peaks'] if slope is not None else []):
                draw.line((0,y,self.image.width-1,y-(self.image.width-1)*slope), fill=(255,0,0), width=1)
            path = self.output / 'RBC_Annotated' / (rec['image']+'_annotated.tif')
            temp = path.with_suffix('.tmp')
            original = self.output / 'original_annotations' / path.name
            if original.exists() and sorted(rec['peaks']) == sorted(rec['automatic_peaks']):
                shutil.copyfile(original, temp)
            else:
                annotated.save(temp, format='TIFF')
            temp.replace(path)
            rec['reviewed'] = True
            save_session(self.records, self.output)
            self.render()
            return True
        except Exception as exc:
            messagebox.showerror('Save failed', str(exc))
            return False

    def move(self, delta):
        if not self.records or not self.save(): return
        target = self.index+delta
        if target >= len(self.records):
            self.finish_review(save_current=False)
        elif target >= 0:
            self.index = target
            self.load()

    def finish_review(self, save_current=True):
        if not self.records or self.busy: return
        if save_current and not self.save(): return
        missing = next((i for i,r in enumerate(self.records) if not r['reviewed']), None)
        if missing is not None:
            messagebox.showinfo('Review remaining images', 'Review every image before exporting final results. Opening the first unreviewed image.', parent=self.editor)
            self.index = missing
            self.load()
            return
        messagebox.showinfo('Review complete', f'Final corrected results saved:\n{self.output / "RBC_Final_Results.xlsx"}\n{self.output / "RBC_Final_Results.csv"}', parent=self.editor)

    def close(self):
        if self.busy:
            messagebox.showinfo('Analysis running', 'Let analysis finish before closing this window. Fiji progress is recorded in the run folder’s fiji.log.')
            return
        if self.records and not self.save(): return
        self.root.destroy()


if __name__ == '__main__':
    root = tk.Tk()
    App(root)
    root.mainloop()
