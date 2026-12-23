"""Separate desktop workflow for a longscan velocity trace."""
import queue
import tempfile
import threading
import tkinter as tk
import xml.etree.ElementTree as ET
from datetime import datetime
from itertools import count
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageOps

from column_selection import ColumnSelection
from scan_calibration import calibration_dialog
from channel_selection import channel_inventory, select_channels, filter_channels

from lspiv_figures import export_figures

from lspiv import (
    PRESETS, analyze, assess_columns, beats_per_second, discover_scans, estimate_pulse, export_csv, export_summary,
    load_scan, results_parent, review_pulse, scan_metadata, scan_number, summarize, summary_row, validate_settings,
    velocity_conversion_factor,
)


class LspivWindow(tk.Toplevel, ColumnSelection):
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
        self.pulse_drafts = {}
        self.plot_dots = {}
        self.selected_peak_row = None
        self.hover_peak_row = None
        self.points = []
        self.pulse_rows = frozenset()
        self.events = queue.Queue()
        self.poll_id = None
        self.period = self.scale = self.duration = None
        self.calibration_settings = (None, None, False)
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
        self.calibration_button = ttk.Button(sources, text='Calibration…', command=self.configure_calibration)
        self.calibration_button.pack(side='left')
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
        self.save_peaks_button = ttk.Button(actions, text='Save peak edits', command=self.save_peaks)
        for button in (self.previous_button, self.next_button, self.run_button, self.save_peaks_button, self.retry_button):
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
        self.plot.bind('<Motion>', self.hover_peak)
        self.plot.bind('<Leave>', self.clear_peak_hover)
        self.plot.bind('<Button-1>', lambda event: self.edit_peak(event, add=True))
        for event in ('<Button-2>', '<Button-3>', '<Control-Button-1>'):
            self.plot.bind(event, lambda event: self.edit_peak(event, add=False))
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

    def configure_calibration(self):
        settings = calibration_dialog(self, self.calibration_settings)
        if settings is not None:
            self.calibration_settings = settings
            if self.scans:
                self.open_current()

    def open_folder(self):
        folder = filedialog.askdirectory(parent=self, initialdir=self.initial_folder,
                                         title='Choose a folder containing linescans')
        if folder:
            source = Path(folder)
            self.initial_folder = source
            def discover():
                paths = discover_scans(source)
                return paths, channel_inventory(paths)

            def choose(result):
                paths, inventory = result
                channels = select_channels(self, inventory)
                if channels is not None:
                    self.start_queue(filter_channels(paths, channels), source)
                else:
                    self.status.set('Channel selection cancelled.')

            self.background(discover, choose, 'Finding linescans…')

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
        self.pulse_drafts.clear()
        self.output = None
        self.location.set('')
        self.status.set('')
        self.open_current()

    def open_current(self):
        self.selected_peak_row = self.hover_peak_row = None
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
                period, scale, duration = scan_metadata(path, self.calibration_settings)
            except (OSError, ET.ParseError):
                period = scale = duration = None
            return lines, preview, period, scale, duration

        def show(result):
            self.lines, self.preview_source, self.period, self.scale, self.duration = result
            self.image = path
            self.width = self.lines.shape[1]
            calibration = (
                f'{self.period * 1000:g} ms/line   |   {self.scale:g} µm/pixel'
                if self.period and self.scale else 'Velocity in mm/s requires spatial and temporal calibration.')
            self.calibration_text.set(f'{self.width} × {self.lines.shape[0]} pixels   |   {calibration}')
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
        self.save_peaks_button.configure(state='normal' if self.scan_index in self.pulse_drafts else 'disabled')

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
            settings, points, row, period, scale, duration, pulse = result
            if self.selections.get(self.scan_index) == settings:
                self.points, self.period, self.scale = points, period, scale
                mean, sd, unit = (*row[5:7], 'mm/s') if row[5] is not None else (*row[3:5], 'px/line')
                summary = f'Mean {mean:.4g} {unit} · SD {sd:.4g} {unit} · {row[8]}' if mean is not None else row[8]
                status += f' {summary} · {row[9]}/{row[10]} accepted.'
                draft = self.pulse_drafts.get(self.scan_index)
                pulse = draft if draft is not None else pulse
                self.pulse_rows = pulse.peak_rows or frozenset()
                if pulse.peak_rows is not None:
                    status += f' Pulse peaks {len(self.pulse_rows)}.'
                if draft is not None:
                    status += ' Unsaved peak edits.'
                rate = beats_per_second(pulse, duration)
                if rate is not None:
                    status += f' {rate:.2f} beats/s (count ÷ scan time).'
                if pulse.bpm is not None:
                    status += f' Pulse {pulse.bpm:.0f} bpm.'
                if pulse.qc != 'OK':
                    status += f' Pulse {pulse.qc}.'
        self.status.set(status)
        self.draw_plot()

    def scan_stem(self, index, image):
        number = scan_number(image)
        stem = f'{index + 1:03d}_{image.stem}'
        return f'Scan {number}_{stem}' if number else stem

    def nearest_plot_dot(self, event, *, peaks_only=False):
        candidates = (((x - event.x)**2 + (y - event.y)**2, row)
                      for row, (x, y) in self.plot_dots.items() if not peaks_only or row in self.pulse_rows)
        distance, row = min(candidates, default=(float('inf'), None))
        return row if distance <= 8**2 else None

    def hover_peak(self, event):
        row = self.nearest_plot_dot(event) if self.poll_id is None else None
        if row != self.hover_peak_row:
            self.hover_peak_row = row
            self.draw_peak_highlights()

    def clear_peak_hover(self, event=None):
        self.hover_peak_row = None
        self.draw_peak_highlights()

    def draw_peak_highlights(self):
        self.plot.delete('peak_highlight')
        for row, color in ((self.hover_peak_row, '#b45309'), (self.selected_peak_row, '#172c66')):
            if row in self.plot_dots:
                x, y = self.plot_dots[row]
                self.plot.create_oval(x - 8, y - 8, x + 8, y + 8,
                                      outline=color, width=2, tags='peak_highlight')

    def edit_peak(self, event, *, add):
        if self.poll_id is not None:
            return 'break'
        row = self.nearest_plot_dot(event, peaks_only=not add)
        if row is None:
            return 'break'
        self.selected_peak_row = row
        if add and row in self.pulse_rows:
            self.draw_peak_highlights()
            return 'break'
        peaks = set(self.pulse_rows)
        (peaks.add if add else peaks.remove)(row)
        original = self.results[self.scan_index][-1]
        if frozenset(peaks) == original.peak_rows:
            self.pulse_drafts.pop(self.scan_index, None)
        else:
            self.pulse_drafts[self.scan_index] = review_pulse(self.points, peaks, self.period)
        self.show_scan_status()
        self.update_actions()
        return 'break'

    def save_peaks(self):
        index = self.scan_index
        pulse = self.pulse_drafts.get(index)
        if pulse is None:
            return
        selection, points, previous_row, period, scale, duration, _ = self.results[index]
        _, settings = selection
        image = self.scans[index]
        output = self.output
        lines = self.lines if self.image == image else None
        stem = self.scan_stem(index, image)
        row = summary_row(image, points, period, scale, pulse=pulse, duration=duration,
                          column_qc=previous_row[18] if len(previous_row) > 18 else None,
                          dimensions=previous_row[20] if len(previous_row) > 20 else None)
        rows = [row if i == index else saved[2] for i, saved in sorted(self.results.items())]

        def compute():
            raw = load_scan(image) if lines is None else lines
            diagnostics = {}
            analyze(image, *settings, lines=raw, diagnostics=diagnostics)
            trace_name = f'{stem}_velocity.csv'
            with tempfile.TemporaryDirectory(prefix='.lspiv-edit-', dir=output) as directory:
                staged = Path(directory)
                export_summary(staged, rows)
                export_csv(staged / trace_name, image, points, settings, period, scale, pulse=pulse)
                export_figures(staged, stem, raw, settings[:2], points, diagnostics, pulse_rows=pulse.peak_rows)
                for name in ('lineScanData.xlsx', trace_name, f'{stem} Figure 1.png', f'{stem} Figure 2.png'):
                    (staged / name).replace(output / name)

        def show(_):
            self.results[index] = selection, points, row, period, scale, duration, pulse
            self.pulse_drafts.pop(index)
            self.show_scan_status()
            self.update_actions()
            self.status.set('Peak edits saved to Excel, CSV, and figures. ' + self.status.get())

        self.background(compute, show, 'Saving peak edits…')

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
        current_data = (self.lines, self.period, self.scale, self.duration) if self.image is not None else None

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
                        lines, period, scale, duration = current_data
                    else:
                        lines = load_scan(image)
                        try:
                            period, scale, duration = scan_metadata(image, self.calibration_settings)
                        except (OSError, ET.ParseError):
                            period = scale = duration = None
                    _, settings = selection
                    diagnostics = {}
                    points = analyze(image, *settings, lines=lines, diagnostics=diagnostics)
                    pulse = estimate_pulse(points, period)
                    column_qc = assess_columns(lines, settings, points)
                    row = summary_row(image, points, period, scale, pulse=pulse, duration=duration,
                                      column_qc=column_qc, dimensions=(lines.shape[1], lines.shape[0]))
                    stem = self.scan_stem(index, image)
                    export_figures(output, stem, lines, settings[:2], points, diagnostics, pulse_rows=pulse.peak_rows)
                    export_csv(output / f'{stem}_velocity.csv', image, points, settings, period, scale, pulse=pulse)
                    export_summary(output, [*rows, row])
                except (OSError, ValueError, RuntimeError) as exc:
                    failures.append(f'{image.name}: {exc}')
                    continue
                rows.append(row)
                results[index] = selection, points, row, period, scale, duration, pulse
            return output, results, failures

        def show(result):
            self.output, self.results, failures = result
            self.pulse_drafts.clear()
            self.update_actions()
            self.location.set(str(self.output))
            self.show_scan_status()
            self.status.set(f'Exported {len(self.results)}/{len(selections)} selected scans. ' + self.status.get())
            if failures:
                messagebox.showwarning('Some scans could not be exported', '\n'.join(failures), parent=self)

        self.background(compute, show, 'Starting analysis…')

    def background(self, work, on_success, message, *, preserve_status=False):
        previous_status = self.status.get()
        self.status.set(message)
        buttons = (self.open_button, self.folder_button, self.calibration_button, self.run_button,
                   self.previous_button, self.next_button, self.retry_button, self.save_peaks_button)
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
            for button in buttons[:3]:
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
        self.plot_dots.clear()
        points = [p for p in self.points if p.status != 'fit_failed']
        if not points:
            return
        width, height = self.plot.winfo_width(), self.plot.winfo_height()
        left, right, top, bottom = 66, width - 10, 20, height - 28
        if right <= left or bottom <= top:
            return
        factor = velocity_conversion_factor(self.period, self.scale) or 1
        mean, _, _, _ = summarize(self.points)
        low = min(p.velocity * factor for p in points)
        if mean is not None:
            low = min(low, mean * factor)
        high = max(p.velocity * factor for p in points)
        margin = (high - low) * .06 or max(abs(high) * .05, .01)
        low, high = low - margin, high + margin
        first, last = self.points[0].start_row, self.points[-1].start_row
        unit = 'mm/s' if self.period and self.scale else 'px/line'
        title = f'Speed ({unit})'
        if mean is not None:
            title += f'   Mean {mean * factor:.4g} {unit}'
        title += '   •   Left-click to add a peak · Right-click to remove'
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
            else:
                self.plot_dots[point.start_row] = (x, y)
            if point.start_row in self.pulse_rows:
                self.plot.create_polygon(x, y - 5, x + 5, y, x, y + 5, x - 5, y, fill='#168353')
            elif point.status != 'outlier':
                self.plot.create_oval(x - 2, y - 2, x + 2, y + 2, fill='#0072bd', outline='')
        self.draw_peak_highlights()
