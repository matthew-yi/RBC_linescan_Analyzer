"""Resizable image preview with a one-based spatial column selection."""
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageOps, ImageTk


class ColumnSelection:
    def draw_preview(self, event=None):
        if self.preview_source is None:
            return
        size = self.preview.winfo_width(), self.preview.winfo_height()
        scaled = self.preview_source.resize(size, Image.Resampling.BILINEAR)
        self.preview_image = ImageTk.PhotoImage(scaled, master=self)
        self.preview.delete('all')
        self.preview.create_image(0, 0, image=self.preview_image, anchor='nw')
        self.draw_selection()

    def column_at(self, x):
        preview_width = self.preview.winfo_width()
        return max(1, min(self.width, x * self.width // preview_width + 1))

    def start_selection(self, event):
        if self.image:
            self.anchor_column = self.column_at(event.x)

    def drag_selection(self, event):
        if self.image and hasattr(self, 'anchor_column'):
            first, last = sorted((self.anchor_column, self.column_at(event.x)))
            self.first.set(str(first))
            self.last.set(str(last))

    def draw_selection(self, *args):
        self.preview.delete('roi')
        if self.image:
            try:
                first, last = int(self.first.get()), int(self.last.get())
            except ValueError:
                return
            if 1 <= first <= last <= self.width:
                width, height = self.preview.winfo_width(), self.preview.winfo_height()
                if width < 3 or height < 3:
                    return
                self.preview.create_rectangle(max(1, (first - 1) * width / self.width), 1,
                                              min(width - 1, last * width / self.width), height - 1,
                                              outline='#ffcc52', width=2, tags='roi')


class FluxColumnReview(tk.Toplevel, ColumnSelection):
    def __init__(self, parent, records, output, reply):
        super().__init__(parent)
        self.withdraw()
        self.title('Select Columns for Flux Analysis')
        self.transient(parent)
        self.minsize(570, 350)
        self.geometry('740x460')
        self.records, self.output, self.reply = records, output, reply
        self.index = 0
        self.selections = {}
        self.image = self.preview_source = None
        self.first, self.last = tk.StringVar(), tk.StringVar()
        self.label = tk.StringVar()
        frame = ttk.Frame(self, padding=12)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, textvariable=self.label, wraplength=540).pack(anchor='w')
        ttk.Label(frame, text='Drag across the vessel to select columns. Unreviewed scans use full width.').pack(anchor='w')
        self.preview = tk.Canvas(frame, background='#222222', highlightthickness=0)
        self.preview.pack(fill='both', expand=True, pady=8)
        self.preview.bind('<Configure>', self.draw_preview)
        self.preview.bind('<ButtonPress-1>', self.start_selection)
        self.preview.bind('<B1-Motion>', self.drag_selection)
        fields = ttk.Frame(frame)
        fields.pack(fill='x')
        for label, variable in (('First column', self.first), ('Last column', self.last)):
            ttk.Label(fields, text=label).pack(side='left')
            ttk.Entry(fields, textvariable=variable, width=7).pack(side='left', padx=(4, 12))
            variable.trace_add('write', self.draw_selection)
        actions = ttk.Frame(frame)
        actions.pack(fill='x', pady=(8, 0))
        self.previous = ttk.Button(actions, text='Previous', command=lambda: self.move(-1))
        self.next = ttk.Button(actions, text='Next', command=lambda: self.move(1))
        self.previous.pack(side='left')
        self.next.pack(side='left', padx=8)
        ttk.Button(actions, text='Cancel', command=lambda: self.finish(None)).pack(side='right')
        self.analyze = ttk.Button(actions, text='Start Flux Analysis', command=self.start_analysis)
        self.analyze.pack(side='right', padx=8)
        self.protocol('WM_DELETE_WINDOW', lambda: self.finish(None))
        self.deiconify()
        self.grab_set()
        self.load()

    def load(self):
        self.image = self.preview_source = None
        self.preview.delete('all')
        self.previous.configure(state='normal' if self.index else 'disabled')
        self.next.configure(state='normal' if self.index + 1 < len(self.records) else 'disabled')
        name = self.records[self.index]['image']
        self.label.set(f'{self.index + 1}/{len(self.records)}  ·  {name}')
        try:
            with Image.open(self.output / 'analysis_input' / f'{self.index}.tif') as source:
                if source.n_frames != 1:
                    raise ValueError('Column selection requires a single-plane linescan.')
                self.width = source.width
                sample = source.crop((0, 0, source.width, min(400, source.height)))
                if sample.mode in ('I', 'F', 'I;16', 'I;16L', 'I;16B'):
                    low, high = sample.getextrema()
                    if high > low:
                        sample = sample.convert('F').point(lambda value: (value - low) * (255 / (high - low)))
                self.preview_source = ImageOps.autocontrast(sample.convert('L'))
        except (OSError, ValueError) as exc:
            messagebox.showerror('Unable to preview scan', str(exc), parent=self)
            return

        self.image = name
        first, last = self.selections.get(self.index, (1, self.width))
        self.first.set(first)
        self.last.set(last)
        self.draw_preview()

    def save_selection(self):
        if self.image is None:
            return True
        try:
            first, last = int(self.first.get()), int(self.last.get())
            if not 1 <= first < last <= self.width:
                raise ValueError
        except ValueError:
            messagebox.showerror('Invalid column selection', f'Choose at least two columns within 1–{self.width}.', parent=self)
            return False
        if (first, last) == (1, self.width):
            self.selections.pop(self.index, None)
        else:
            self.selections[self.index] = (first, last)
        return True

    def move(self, step):
        if self.save_selection():
            self.index += step
            self.load()

    def start_analysis(self):
        if self.save_selection():
            self.finish(self.selections)

    def finish(self, selections):
        self.reply.put(selections)
        self.destroy()
