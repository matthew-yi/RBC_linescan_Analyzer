"""Calibration for linescan TIFFs exported from PrairieView or ImageJ."""
import math
import tkinter as tk
from tkinter import ttk, messagebox
import xml.etree.ElementTree as ET

from PIL import Image


def positive(value):
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) and value > 0 else None


def spatial_factor(unit):
    return {'um': 1, 'micron': 1, 'microns': 1, 'micrometer': 1,
            'micrometers': 1, 'nm': .001, 'mm': 1000, 'cm': 10000,
            'm': 1000000, 'inch': 25400, 'in': 25400}.get(normalize_unit(unit))


def temporal_factor(unit):
    return {'ms': .001, 'millisecond': .001, 'milliseconds': .001,
            's': 1, 'sec': 1, 'second': 1, 'seconds': 1,
            'us': .000001, 'microsecond': .000001}.get(normalize_unit(unit))


def normalize_unit(unit):
    return str(unit or '').strip().lower().replace('µ', 'u').replace('μ', 'u').replace('\\u00b5', 'u')


def tiff_calibration(path, *, pixel_height_ms=False):
    """Return seconds/line, micrometers/pixel, and number of image rows."""
    try:
        with Image.open(path) as image:
            tags = image.tag_v2
            height = image.height
            description = tags.get(270, '')
            if isinstance(description, bytes):
                description = description.decode('utf-8', errors='replace')
            properties = dict(line.split('=', 1) for line in description.splitlines() if '=' in line)
            unit = properties.get('unit')
            resolution_unit = tags.get(296)
            x_unit = properties.get('xunit') or unit or {2: 'inch', 3: 'cm'}.get(resolution_unit)
            y_unit = properties.get('yunit') or unit
            x_resolution, y_resolution = positive(tags.get(282)), positive(tags.get(283))
            x_factor = spatial_factor(x_unit)
            y_factor = temporal_factor(y_unit)
            scale = x_factor / x_resolution if x_factor and x_resolution else None
            period = y_factor / y_resolution if y_factor and y_resolution else None
            # ImageJ's shared spatial unit can conceal a deliberately entered time axis.
            if pixel_height_ms and y_resolution and period is None:
                period = .001 / y_resolution

            if description.lstrip().startswith('<'):
                try:
                    root = ET.fromstring(description)
                except ET.ParseError:
                    root = None
                if root is not None:
                    pixels = root.find('.//{*}Pixels')
                    if pixels is not None:
                        x = positive(pixels.get('PhysicalSizeX'))
                        factor = spatial_factor(pixels.get('PhysicalSizeXUnit', 'µm'))
                        if x and factor:
                            scale = x * factor
                        y = positive(pixels.get('PhysicalSizeY'))
                        factor = temporal_factor(pixels.get('PhysicalSizeYUnit'))
                        if y and factor:
                            period = y * factor
                        elif y and pixel_height_ms and period is None:
                            period = y / 1000
            return period, scale, height
    except (OSError, ValueError, AttributeError):
        return None, None, None


def resolve_calibration(path, period=None, scale=None, duration=None, settings=(None, None, False)):
    """Prefer manual overrides, then PrairieView XML, then embedded TIFF calibration."""
    manual_scale, manual_ms, pixel_height_ms = settings
    period, scale, duration = positive(period), positive(scale), positive(duration)
    tiff_period, tiff_scale, height = tiff_calibration(path, pixel_height_ms=pixel_height_ms)
    recorded_lines = duration / period if duration and period else height
    line_source = 'PrairieView XML' if period else 'TIFF metadata' if tiff_period else 'Unavailable'
    scale_source = 'PrairieView XML' if scale else 'TIFF metadata' if tiff_scale else 'Unavailable'
    if manual_scale is not None:
        scale, scale_source = manual_scale, 'Manual'
    else:
        scale = scale or tiff_scale
    if manual_ms is not None:
        period, line_source = manual_ms / 1000, 'Manual'
        duration = period * recorded_lines if recorded_lines else None
    elif not period:
        period = tiff_period
        if period and height and not duration:
            duration = period * height
    elif not duration and height:
        duration = period * height
    return period, scale, duration, line_source, scale_source


def calibration_dialog(parent, current):
    """Set optional batch-wide calibration overrides and TIFF time-axis convention."""
    dialog = tk.Toplevel(parent)
    dialog.title('Scan calibration')
    dialog.transient(parent)
    dialog.resizable(False, False)
    form = ttk.Frame(dialog, padding=16)
    form.pack(fill='both', expand=True)
    ttk.Label(form, text='Leave either field blank to use metadata automatically.').grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 10))
    spatial = tk.StringVar(dialog, value='' if current[0] is None else str(current[0]))
    temporal = tk.StringVar(dialog, value='' if current[1] is None else str(current[1]))
    height_ms = tk.BooleanVar(dialog, value=current[2])
    for row, (label, variable) in enumerate((('Spatial resolution (µm/pixel)', spatial),
                                              ('Temporal resolution (ms/line)', temporal)), 1):
        ttk.Label(form, text=label).grid(row=row, column=0, sticky='w', pady=4)
        ttk.Entry(form, textvariable=variable, width=14).grid(row=row, column=1, sticky='ew', padx=(12, 0))
    ttk.Checkbutton(form, text='Treat TIFF Pixel Height as ms/line when its time unit is unspecified',
                    variable=height_ms).grid(row=3, column=0, columnspan=2, sticky='w', pady=8)
    ttk.Label(form, text='Manual values override metadata for every image in this run.').grid(row=4, column=0, columnspan=2, sticky='w')
    result = None

    def save():
        nonlocal result
        values = [positive(value.get().strip()) if value.get().strip() else None for value in (spatial, temporal)]
        if any(variable.get().strip() and value is None for variable, value in zip((spatial, temporal), values)):
            messagebox.showerror('Invalid calibration', 'Enter positive numeric resolutions or leave the fields blank.', parent=dialog)
            return
        result = (*values, height_ms.get())
        dialog.destroy()

    actions = ttk.Frame(form)
    actions.grid(row=5, column=0, columnspan=2, sticky='e', pady=(12, 0))
    ttk.Button(actions, text='Cancel', command=dialog.destroy).pack(side='right')
    ttk.Button(actions, text='Save', command=save).pack(side='right', padx=6)
    dialog.bind('<Escape>', lambda _: dialog.destroy())
    dialog.grab_set()
    parent.wait_window(dialog)
    return result
