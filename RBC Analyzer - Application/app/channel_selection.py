"""Channel inventory and shared import dialog for Flux and LSPIV."""
from collections import Counter, defaultdict
from pathlib import Path
import tkinter as tk
from tkinter import ttk
import xml.etree.ElementTree as ET

from collect_linescans_updated import image_channel
from rbc_workflow import channel_name


def channel_inventory(paths):
    """Count actual image files, with channel labels from companion XML."""
    counts = Counter()
    names = defaultdict(set)
    metadata = {}
    for path in paths:
        path = Path(path)
        channel = image_channel(path.name)
        counts[channel] += 1
        if channel is None:
            continue
        base = path.name.split('_Cycle')[0] + '.xml'
        xml = path.parent / base
        if path.parent.name == 'collected_ome_tif' and not xml.is_file():
            xml = path.parent.parent / 'collected_xml' / base
        if xml not in metadata:
            try:
                metadata[xml] = ET.parse(xml).getroot()
            except (OSError, ET.ParseError):
                metadata[xml] = None
        root = metadata[xml]
        name = channel_name(root, path.name) if root is not None else None
        if name:
            names[channel].add(name)
    return [(channel, ' / '.join(sorted(names[channel])), count)
            for channel, count in sorted(counts.items(), key=lambda item: (item[0] is None, item[0] or 0))]


def select_channels(parent, inventory):
    """Return selected channel IDs, or None on cancellation."""
    if not inventory:
        return set()
    if len(inventory) == 1:
        return {inventory[0][0]}

    dialog = tk.Toplevel(parent)
    dialog.title('Select channels')
    dialog.transient(parent)
    dialog.resizable(False, False)
    form = ttk.Frame(dialog, padding=16)
    form.pack(fill='both', expand=True)
    ttk.Label(form, text='Choose channels to analyze').pack(anchor='w', pady=(0, 8))
    variables = {channel: tk.BooleanVar(dialog, value=True) for channel, _, _ in inventory}
    total = tk.StringVar(dialog)
    result = None

    def update():
        count = sum(count for channel, _, count in inventory if variables[channel].get())
        total.set(f'{count} of {sum(item[2] for item in inventory)} images selected')
        confirm.configure(state='normal' if count else 'disabled')

    for channel, name, count in inventory:
        label = f'Ch{channel}' if channel is not None else 'Unidentified channel'
        if name:
            label += f' · {name}'
        label += f' ({count} images)'
        ttk.Checkbutton(form, text=label, variable=variables[channel], command=update).pack(anchor='w', pady=3)

    def set_all(value):
        for variable in variables.values():
            variable.set(value)
        update()

    controls = ttk.Frame(form)
    controls.pack(fill='x', pady=(8, 4))
    ttk.Button(controls, text='Select all', command=lambda: set_all(True)).pack(side='left')
    ttk.Button(controls, text='Clear all', command=lambda: set_all(False)).pack(side='left', padx=6)
    ttk.Label(form, textvariable=total).pack(anchor='w', pady=6)

    def accept():
        nonlocal result
        result = {channel for channel, variable in variables.items() if variable.get()}
        if result:
            dialog.destroy()

    actions = ttk.Frame(form)
    actions.pack(fill='x', pady=(6, 0))
    ttk.Button(actions, text='Cancel', command=dialog.destroy).pack(side='right')
    confirm = ttk.Button(actions, text='Continue', command=accept)
    confirm.pack(side='right', padx=6)
    dialog.bind('<Escape>', lambda _: dialog.destroy())
    dialog.protocol('WM_DELETE_WINDOW', dialog.destroy)
    update()
    dialog.grab_set()
    parent.wait_window(dialog)
    return result


def filter_channels(paths, channels):
    return [path for path in paths if image_channel(Path(path).name) in channels]
