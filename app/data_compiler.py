"""Combine Flux and LSPIV exports in the Chronic Window worksheet layout."""
import csv
import math
import posixpath
import re
import statistics
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from rbc_workflow import _write_workbook, finite_number, natural_key


HEADERS = ['Line scan #', 'Linear density', '# of lines', 'pixels/line',
           'line scan period (s)', 'total time (s)', '# of RBCs', '# RBCs/s',
           'Matlab velocity (pixels/scan)', 'St dev (pixel/scan)', 'Velocity (mm/s)',
           'St dev (mm/s)', '# of hearthbeats', '# of hearthbeats/s', 'Straightness']


def read_export(path, sheet_name, image_headers):
    if path.suffix.lower() == '.csv':
        with path.open(encoding='utf-8-sig', newline='') as file:
            rows = list(csv.DictReader(file))
        if rows and any(header in rows[0] for header in image_headers):
            return rows
    else:
        with ZipFile(path) as book:
            workbook = ET.fromstring(book.read('xl/workbook.xml'))
            relationships = ET.fromstring(book.read('xl/_rels/workbook.xml.rels'))
            targets = {rel.get('Id'): rel.get('Target') for rel in relationships}
            sheets = workbook.findall('.//{*}sheet')
            sheet = next((item for item in sheets if item.get('name') == sheet_name), None)
            if sheet is None:
                raise ValueError(f'{path.name} is missing the {sheet_name} worksheet.')
            rel_id = next(value for key, value in sheet.attrib.items() if key.endswith('}id'))
            target = targets[rel_id]
            member = target.lstrip('/') if target.startswith('/') else posixpath.join('xl', target)
            grid = ET.fromstring(book.read(member))
            strings = []
            if 'xl/sharedStrings.xml' in book.namelist():
                shared = ET.fromstring(book.read('xl/sharedStrings.xml'))
                strings = [''.join(node.text or '' for node in item.findall('.//{*}t')) for item in shared]
        headers = {}
        rows = []
        for row in grid.findall('.//{*}sheetData/{*}row'):
            cells = {}
            for cell in row.findall('{*}c'):
                column = cell.get('r', '').rstrip('0123456789')
                value = cell.findtext('{*}v')
                if cell.get('t') == 's' and value is not None:
                    value = strings[int(value)]
                elif cell.get('t') == 'inlineStr':
                    value = ''.join(node.text or '' for node in cell.findall('.//{*}t'))
                cells[column] = value
            if headers:
                record = {label: cells.get(column) for column, label in headers.items() if label}
                if any(record.get(header) for header in image_headers):
                    rows.append(record)
            elif any(header in cells.values() for header in image_headers):
                headers = cells
        if rows:
            return rows
    raise ValueError(f'{path.name} contains no scan rows in the expected export format.')


def image_key(name):
    return re.sub(r'^\d+_(?=LineScan-)', '', Path(name).name, flags=re.I).casefold()


def index_scans(rows, name_fields):
    indexed = {}
    for row in rows:
        name = next((row[key] for key in name_fields if row.get(key)), None)
        if not name:
            continue
        key = image_key(name)
        if key in indexed:
            raise ValueError(f'Multiple rows match {name}. Select an export with one row per linescan.')
        indexed[key] = row
    return indexed


def extract_number(row, *fields):
    for field in fields:
        number = finite_number(row.get(field))
        if number is not None:
            return number
    return None


def compile_exports(flux_path, velocity_path, destination):
    """Write the combined workbook and return matched and unmatched scan counts."""
    if destination.resolve() in (flux_path.resolve(), velocity_path.resolve()):
        raise ValueError('Choose a different filename for the compiled workbook.')
    flux = index_scans(read_export(flux_path, 'Results', ('Image',)), ('Image',))
    velocity_names = ('Linescan Name', 'Image')
    velocity = index_scans(read_export(velocity_path, 'LSPIV Summary', velocity_names), velocity_names)
    matched = flux.keys() & velocity.keys()
    if not matched:
        raise ValueError('These exports have no matching linescan filenames.')

    data = []
    for key in flux.keys() | velocity.keys():
        count_row, speed_row = flux.get(key, {}), velocity.get(key, {})
        image = count_row.get('Image') or speed_row.get('Linescan Name') or speed_row['Image']
        scan = extract_number(speed_row, 'Linescan #', 'Scan number')
        if scan is None:
            scan = extract_number(count_row, 'Line scan #')
        if scan is None:
            prefix = re.match(r'(\d+)_', image)
            scan = int(prefix[1]) if prefix else None
        period = extract_number(count_row, 'Scan Line Period (s)', 'line scan period (s)')
        period = period or extract_number(speed_row, 'Scan line period (s)')
        duration = extract_number(count_row, 'Frame Period (s)', 'total time (s)')
        duration = duration or extract_number(speed_row, 'Total scan time (s)')
        line_count = extract_number(count_row, '# of lines')
        if line_count is None and period and period > 0 and duration and duration > 0:
            estimate = duration / period
            if math.isclose(estimate, round(estimate), abs_tol=1e-6):
                line_count = round(estimate)
        pixels = extract_number(count_row, 'pixels/line')
        if pixels is None and count_row:
            image_path = flux_path.parent / 'collected_ome_tif' / Path(image).name
            if image_path.is_file():
                from PIL import Image
                with Image.open(image_path) as tif:
                    pixels = tif.width
        count = extract_number(count_row, 'Final RBC Count', '# of RBCs')
        flux_rate = count / duration if count is not None and duration and duration > 0 else None
        speed = extract_number(speed_row, 'Velocity (mm/s)', 'Mean speed (mm/s)')
        density = flux_rate / speed if flux_rate is not None and speed and speed > 0 else None
        beats = extract_number(speed_row, 'Heartbeats Detected', 'Detected pulse peaks')
        beats_per_second = extract_number(speed_row, 'Heartbeats per Second', 'Beats per second (count / time)')
        if beats_per_second is None and beats is not None and duration and duration > 0:
            beats_per_second = beats / duration
        data.append((key, [scan, density, line_count, pixels, period, duration, count, flux_rate,
                           extract_number(speed_row, 'Velocity (pixels/scan)', 'Mean speed (px/line)'),
                           extract_number(speed_row, 'Standard Deviation (pixels/scan)', 'SD (px/line)'),
                           speed, extract_number(speed_row, 'Standard Deviation (mm/s)', 'SD (mm/s)'),
                           beats, beats_per_second, extract_number(count_row, 'Straightness')]))

    data.sort(key=lambda item: (item[1][0] is None, item[1][0] or 0, natural_key(item[0])))
    values = [row for _, row in data]
    table = [[], HEADERS]
    for number, row in enumerate(values, 3):
        cells = row.copy()
        for column, formula in ((1, f'H{number}/K{number}'), (7, f'G{number}/F{number}')):
            if row[column] is not None:
                cells[column] = ('formula', formula, row[column])
        table.append(cells)
    last = len(table)
    for label, function, excel in (('Average', statistics.mean, 'AVERAGE'),
                                   ('St Dev', statistics.stdev, 'STDEV')):
        summary = [label] + [None] * (len(HEADERS) - 1)
        for index, column in ((7, 'H'), (10, 'K'), (11, 'L'), (13, 'N'), (14, 'O')):
            numeric = [row[index] for row in values if row[index] is not None]
            if numeric and (excel == 'AVERAGE' or len(numeric) > 1):
                summary[index] = ('formula', f'{excel}({column}3:{column}{last})', function(numeric))
        table.append(summary)
    _write_workbook(destination, [('Layer 4 all vessels', table, 2)], presentation=True)
    return len(matched), len(flux.keys() - velocity.keys()), len(velocity.keys() - flux.keys())


class DataCompilerWindow(tk.Toplevel):
    def __init__(self, parent, initial_folder):
        super().__init__(parent)
        self.title('Data Compiler')
        self.minsize(580, 195)
        self.initial_folder = initial_folder
        self.flux_path, self.velocity_path = tk.StringVar(), tk.StringVar()
        self.status = tk.StringVar()
        form = ttk.Frame(self, padding=12)
        form.pack(fill='both', expand=True)
        form.columnconfigure(1, weight=1)
        for row, (label, variable, filetypes) in enumerate((
            ('Flux export', self.flux_path, [('Final results', '*.csv *.xlsx')]),
            ('Velocity export', self.velocity_path, [('LSPIV workbook', '*.xlsx')]),
        )):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky='w', pady=5)
            ttk.Entry(form, textvariable=variable, width=58).grid(row=row, column=1, sticky='ew', padx=8)
            ttk.Button(form, text='Browse…',
                       command=lambda v=variable, f=filetypes: self.choose(v, f)).grid(row=row, column=2)
        ttk.Button(form, text='Compile and export Excel…', command=self.compile).grid(
            row=2, column=1, sticky='w', padx=8, pady=8)
        ttk.Label(form, textvariable=self.status, wraplength=540).grid(
            row=3, column=0, columnspan=3, sticky='w')

    def choose(self, variable, filetypes):
        path = filedialog.askopenfilename(parent=self, initialdir=self.initial_folder, filetypes=filetypes)
        if path:
            variable.set(path)
            self.initial_folder = Path(path).parent

    def compile(self):
        flux = Path(self.flux_path.get().strip()).expanduser()
        velocity = Path(self.velocity_path.get().strip()).expanduser()
        if not flux.is_file() or not velocity.is_file():
            messagebox.showerror('Data Compiler', 'Choose a Flux export and a velocity workbook.', parent=self)
            return
        target = filedialog.asksaveasfilename(parent=self, initialdir=flux.parent.parent,
                                              initialfile='Compiled Linescan Data.xlsx',
                                              defaultextension='.xlsx',
                                              filetypes=[('Excel Workbook', '*.xlsx')])
        if not target:
            return
        try:
            matched, flux_only, velocity_only = compile_exports(flux, velocity, Path(target))
        except (OSError, ValueError, BadZipFile, ET.ParseError, KeyError) as exc:
            messagebox.showerror('Could not compile exports', str(exc), parent=self)
            return
        message = f'Saved {matched} matched scans.'
        if flux_only or velocity_only:
            message += f' Also included {flux_only} Flux-only and {velocity_only} LSPIV-only scans.'
        self.status.set(f'{message}\n{target}')
