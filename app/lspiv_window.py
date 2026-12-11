"""Separate desktop workflow for a longscan velocity trace."""
import queue
import threading
import tkinter as tk
import xml.etree.ElementTree as ET
from datetime import datetime
from itertools import count
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageOps, ImageTk

from lspiv_figures import export_figures

from lspiv import (
    PRESETS, analyze, calibration, discover_scans, estimate_pulse, export_csv, export_summary,
    load_scan, results_parent, scan_number, summarize, summary_row, validate_settings,
)


class LspivWindow(tk.Toplevel):
    def __init__(self, parent, initial_folder):
        super().__init__(parent)
        self.title('LSPIV Longscan Velocity')
        self.minsize(590, 550)
        self.initial_folder = initial_folder
        self.image = None
        self.preview_source = None
        self.scans = []
        self.source_folder = None
        self.scan_index = 0
        self.output = None
        self.selections = {}
        self.results = {}
        self.points = []
        self.pulse_rows = frozenset()
        self.events = queue.Queue()
        self.poll_id = None
        self.period = self.scale = None
        self.first = tk.StringVar(value='1')
        self.last = tk.StringVar()
        self.preset = tk.StringVar(value='Capillary')
        self.parameters = [tk.StringVar(value=value) for value in PRESETS['Capillary']]
        form = ttk.Frame(self, padding=10)
        form.pack(fill='both', expand=True)
        self.filename = tk.StringVar(value='Choose a grayscale linescan TIFF')
        sources = ttk.Frame(form)
        sources.pack(anchor='w')
        self.folder_button = ttk.Button(sources, text='Open scan folder…', command=self.open_folder)
        self.folder_button.pack(side='left')
        self.open_button = ttk.Button(sources, text='Open TIFF…', command=self.open_image)
        self.open_button.pack(side='left', padx=8)
        self.wrapping_labels = []
        self.add_wrapping_label(form, self.filename)
        ttk.Label(form, text='Select the vessel columns, then click Next to review the next scan.').pack(anchor='w', pady=(8, 0))
        self.preview = tk.Canvas(form, width=520, height=175, background='#222222', highlightthickness=0)
        self.preview.pack(fill='both', expand=True)
        self.preview.bind('<Configure>', self.draw_preview)
        self.preview.bind('<ButtonPress-1>', self.start_selection)
        self.preview.bind('<B1-Motion>', self.drag_selection)

        columns = ttk.Frame(form)
        columns.pack(anchor='w', pady=4)
        for label, variable in (('First column', self.first), ('Last column', self.last)):
            ttk.Label(columns, text=label).pack(side='left')
            ttk.Entry(columns, textvariable=variable, width=7).pack(side='left', padx=(4, 12))
            variable.trace_add('write', self.draw_selection)

        options = ttk.Frame(form)
        options.pack(anchor='w', pady=4)
        preset = ttk.Combobox(options, textvariable=self.preset, values=tuple(PRESETS), state='readonly', width=10)
        preset.pack(side='left', padx=(0, 12))
        preset.bind('<<ComboboxSelected>>', self.set_preset)
        self.controls = []
        for label, variable in zip(('Average span', 'Stride', 'Lag'), self.parameters):
            ttk.Label(options, text=label).pack(side='left')
            entry = ttk.Entry(options, textvariable=variable, width=6)
            entry.pack(side='left', padx=(4, 12))
            self.controls.append(entry)
        self.set_preset()
        self.calibration_text = tk.StringVar()
        self.add_wrapping_label(form, self.calibration_text)
        actions = ttk.Frame(form)
        actions.pack(anchor='w', pady=6)
        self.previous_button = ttk.Button(actions, text='Previous', command=lambda: self.navigate(-1))
        self.next_button = ttk.Button(actions, text='Next', command=lambda: self.navigate(1))
        self.run_button = ttk.Button(actions, text='Analyze', command=self.run)
        self.retry_button = ttk.Button(actions, text='Retry open', command=self.open_current)
        for button in (self.previous_button, self.next_button, self.run_button, self.retry_button):
            button.pack(side='left', padx=(0, 8))
        self.retry_button.pack_forget()
        self.update_actions()
        self.location = tk.StringVar()
        self.add_wrapping_label(form, self.location)
        self.status = tk.StringVar()
        self.add_wrapping_label(form, self.status)
        self.plot = tk.Canvas(form, width=550, height=150, background='white', highlightthickness=0)
        self.plot.pack(fill='both', expand=True, pady=(4, 0))
        self.plot.bind('<Configure>', self.draw_plot)
        form.bind('<Configure>', self.wrap_labels)

    def add_wrapping_label(self, parent, variable):
        label = ttk.Label(parent, textvariable=variable, wraplength=550)
        label.pack(fill='x')
        self.wrapping_labels.append(label)

    def wrap_labels(self, event):
        width = max(1, event.width - 20)
        for label in self.wrapping_labels:
            label.configure(wraplength=width)

    def set_preset(self, event=None):
        for entry, variable, value in zip(self.controls, self.parameters, PRESETS[self.preset.get()]):
            variable.set(value)
            entry.configure(state='normal' if self.preset.get() == 'Custom' else 'readonly')

    def open_folder(self):
        folder = filedialog.askdirectory(parent=self, initialdir=self.initial_folder,
                                         title='Choose a folder containing linescans')
        if folder:
            source = Path(folder)
            self.initial_folder = source
            self.background(lambda: discover_scans(source),
                            lambda paths: self.start_queue(paths, source), 'Finding linescans…')

    def open_image(self):
        path = filedialog.askopenfilename(parent=self, initialdir=self.initial_folder,
                                          filetypes=[('TIFF linescans', '*.tif *.tiff')])
        if path:
            self.initial_folder = Path(path).parent
            self.start_queue([Path(path)], self.initial_folder)

    def start_queue(self, paths, source_folder):
        if not paths:
            self.status.set('No linescan TIFFs found.')
            return
        self.scans = paths
        self.source_folder = source_folder
        self.scan_index = 0
        self.selections.clear()
        self.results.clear()
        self.output = None
        self.location.set('')
        self.status.set('')
        self.open_current()

    def open_current(self):
        self.image = self.lines = self.preview_source = None
        self.points = []
        self.preview.delete('all')
        self.draw_plot()
        self.calibration_text.set('')
        self.retry_button.pack_forget()
        path = self.scans[self.scan_index]
        number = scan_number(path)
        label = f'Scan {number}  •  ' if number else ''
        self.filename.set(f'{self.scan_index + 1}/{len(self.scans)}  •  {label}{path.name}')

        def read():
            lines = load_scan(path)
            sample = lines[:400]
            low, high = sample.min(), sample.max()
            if high > low:
                sample = ((sample.astype(float) - low) * (255 / (float(high) - float(low)))).clip(0, 255)
            preview = ImageOps.autocontrast(Image.fromarray(sample.astype('uint8')))
            try:
                period, scale = calibration(path)
            except (OSError, ET.ParseError):
                period = scale = None
            return lines, preview, period, scale

        def show(result):
            self.lines, self.preview_source, self.period, self.scale = result
            self.image = path
            self.width = self.lines.shape[1]
            self.calibration_text.set(
                f'PrairieView calibration   {self.period:g} s/line   {self.scale:g} µm/pixel'
                if self.period and self.scale else 'Physical velocity requires a matching PrairieView XML.')
            saved = self.selections.get(self.scan_index)
            if saved:
                preset, settings = saved
                self.preset.set(preset)
                self.set_preset()
                for variable, value in zip((self.first, self.last, *self.parameters), settings):
                    variable.set(value)
            else:
                self.first.set('1')
                self.last.set(str(self.width))
            self.draw_preview()
            self.show_scan_status()
            self.update_actions()

        self.background(read, show, 'Opening scan…', preserve_status=True)

    def update_actions(self):
        self.previous_button.configure(state='normal' if self.scan_index > 0 else 'disabled')
        self.next_button.configure(state='normal' if self.scan_index + 1 < len(self.scans) else 'disabled')
        self.run_button.configure(state='normal' if self.image is not None or self.selections else 'disabled')
        self.retry_button.configure(state='normal')

    def save_selection(self):
        if self.image is None:
            return True
        try:
            settings = tuple(int(variable.get()) for variable in (self.first, self.last, *self.parameters))
        except ValueError:
            messagebox.showerror('LSPIV settings', 'Enter whole numbers for columns, averaging span, stride, and lag.', parent=self)
            return False
        try:
            validate_settings(self.lines.shape, settings)
        except ValueError as exc:
            messagebox.showerror('LSPIV settings', str(exc), parent=self)
            return False
        self.selections[self.scan_index] = (self.preset.get(), settings)
        return True

    def navigate(self, step):
        if self.save_selection():
            self.scan_index += step
            self.open_current()

    def show_scan_status(self):
        self.points = []
        self.pulse_rows = frozenset()
        status = f'{len(self.selections)}/{len(self.scans)} scan selections saved.'
        result = self.results.get(self.scan_index)
        if result is not None:
            settings, points, row, period, scale, pulse = result
            if self.selections.get(self.scan_index) == settings:
                self.points, self.period, self.scale = points, period, scale
                mean, sd, unit = (*row[5:7], 'mm/s') if row[5] is not None else (*row[3:5], 'px/line')
                summary = f'Mean {mean:.4g} {unit} · SD {sd:.4g} {unit} · {row[8]}' if mean is not None else row[8]
                status += f' {summary} · {row[9]}/{row[10]} accepted.'
                self.pulse_rows = pulse.peak_rows or frozenset()
                if pulse.bpm is not None:
                    status += f' Pulse {pulse.bpm:.0f} bpm · {len(self.pulse_rows)} peaks.'
                if pulse.qc != 'OK':
                    status += f' Pulse {pulse.qc}.'
        self.status.set(status)
        self.draw_plot()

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

    def run(self):
        if not self.save_selection() or not self.selections:
            return
        pending = len(self.scans) - len(self.selections)
        if pending and not messagebox.askyesno(
            'Skip unreviewed scans?',
            f'{pending} of {len(self.scans)} scans still need a selection. '
            f'Skip them and analyze the {len(self.selections)} saved scan selections now?\n\n'
            'Choose No to keep reviewing.',
            parent=self,
        ):
            self.show_scan_status()
            return

        selections = sorted(self.selections.items())
        scans = tuple(self.scans)
        current = self.scan_index
        output_parent = results_parent(scans, self.source_folder)
        current_data = (self.lines, self.period, self.scale) if self.image is not None else None

        def compute():
            run_name = datetime.now().strftime('LSPIV Results %Y-%m-%d %H-%M-%S')
            for attempt in count(1):
                output = output_parent / (run_name if attempt == 1 else f'{run_name} ({attempt})')
                try:
                    output.mkdir()
                except FileExistsError:
                    continue
                break
            rows, results, failures = [], {}, []
            for position, (index, selection) in enumerate(selections, 1):
                image = scans[index]
                number = scan_number(image)
                label = f'Scan {number}' if number else image.name
                self.events.put(('progress', f'Analyzing {position}/{len(selections)} · {label}'))
                try:
                    if index == current and current_data is not None:
                        lines, period, scale = current_data
                    else:
                        lines = load_scan(image)
                        try:
                            period, scale = calibration(image)
                        except (OSError, ET.ParseError):
                            period = scale = None
                    _, settings = selection
                    diagnostics = {}
                    points = analyze(image, *settings, lines=lines, diagnostics=diagnostics)
                    pulse = estimate_pulse(points, period)
                    row = summary_row(image, points, period, scale, pulse=pulse)
                    stem = f'{index + 1:03d}_{image.stem}'
                    if number:
                        stem = f'Scan {number}_{stem}'
                    export_figures(output, stem, lines, settings[:2], points, diagnostics, pulse_rows=pulse.peak_rows)
                    export_csv(output / f'{stem}_velocity.csv', image, points, settings, period, scale, pulse=pulse)
                    export_summary(output, [*rows, row])
                except (OSError, ValueError, RuntimeError) as exc:
                    failures.append(f'{image.name}: {exc}')
                    continue
                rows.append(row)
                results[index] = selection, points, row, period, scale, pulse
            return output, results, failures

        def show(result):
            self.output, self.results, failures = result
            self.location.set(str(self.output))
            self.show_scan_status()
            self.status.set(f'Exported {len(self.results)}/{len(selections)} selected scans. ' + self.status.get())
            if failures:
                messagebox.showwarning('Some scans could not be exported', '\n'.join(failures), parent=self)

        self.background(compute, show, 'Starting analysis…')

    def background(self, work, on_success, message, *, preserve_status=False):
        previous_status = self.status.get()
        self.status.set(message)
        buttons = (self.open_button, self.folder_button, self.run_button,
                   self.previous_button, self.next_button, self.retry_button)
        for button in buttons:
            button.configure(state='disabled')

        def worker():
            try:
                self.events.put((True, work()))
            except Exception as exc:
                self.events.put((False, exc))

        def poll():
            self.poll_id = None
            try:
                success, result = self.events.get_nowait()
            except queue.Empty:
                self.poll_id = self.after(75, poll)
                return
            if success == 'progress':
                self.status.set(result)
                self.poll_id = self.after(0, poll)
                return
            for button in buttons[:2]:
                button.configure(state='normal')
            self.update_actions()
            if success:
                if preserve_status:
                    self.status.set(previous_status)
                on_success(result)
            else:
                self.status.set(f'{message.rstrip("…")} failed.')
                if preserve_status:
                    self.retry_button.pack(side='left')
                messagebox.showerror('LSPIV', str(result), parent=self)

        threading.Thread(target=worker, daemon=True).start()
        self.poll_id = self.after(75, poll)

    def destroy(self):
        if self.poll_id is not None:
            self.after_cancel(self.poll_id)
        super().destroy()

    def draw_plot(self, event=None):
        self.plot.delete('all')
        points = [p for p in self.points if p.status != 'fit_failed']
        if not points:
            return
        width, height = self.plot.winfo_width(), self.plot.winfo_height()
        left, right, top, bottom = 66, width - 10, 20, height - 28
        if right <= left or bottom <= top:
            return
        factor = self.scale / self.period / 1000 if self.scale and self.period else 1
        mean, _, _, _ = summarize(self.points)
        low = min(p.velocity * factor for p in points)
        if mean is not None:
            low = min(low, mean * factor)
        high = max(p.velocity * factor for p in points)
        margin = (high - low) * .06 or max(abs(high) * .05, .01)
        low, high = low - margin, high + margin
        first, last = self.points[0].start_row, self.points[-1].start_row
        unit = 'mm/s' if self.scale and self.period else 'px/line'
        title = f'Speed ({unit})'
        if mean is not None:
            title += f'   Mean {mean * factor:.4g} {unit}'
        self.plot.create_text(5, 8, text=title, anchor='w', fill='#262626')
        intervals = 5 if height >= 190 else 3
        for index in range(intervals + 1):
            fraction = index / intervals
            y = bottom - fraction * (bottom - top)
            self.plot.create_line(left, y, right, y,
                                  fill='#dedede' if 0 < index < intervals else '#262626')
            self.plot.create_text(left - 5, y, text=f'{low + fraction * (high - low):.3g}',
                                  anchor='e', fill='#262626')
        for index in range(6):
            fraction = index / 5
            x = left + fraction * (right - left)
            self.plot.create_line(x, top, x, bottom, fill='#dedede' if 0 < index < 5 else '#262626')
            if first != last or index == 0:
                row = first + fraction * (last - first)
                label = f'{(row - 1) * self.period:.3g} s' if self.period else f'Row {row:.4g}'
                anchor = 'w' if index == 0 else 'e' if index == 5 else 'center'
                self.plot.create_text(x, bottom + 11, text=label, anchor=anchor, fill='#262626')
        if mean is not None:
            y = bottom - (mean * factor - low) / (high - low) * (bottom - top)
            self.plot.create_line(left, y, right, y, fill='black', dash=(6, 4), width=2)
        for point in points:
            x = left + (point.start_row - first) / max(1, last - first) * (right - left)
            y = bottom - (point.velocity * factor - low) / (high - low) * (bottom - top)
            if point.status == 'outlier':
                self.plot.create_oval(x - 4, y - 4, x + 4, y + 4, outline='#d62728', width=2)
            elif point.start_row in self.pulse_rows:
                self.plot.create_polygon(x, y - 5, x + 5, y, x, y + 5, x - 5, y, fill='#168353')
            else:
                self.plot.create_oval(x - 2, y - 2, x + 2, y + 2, fill='#0072bd', outline='')
