#!/usr/bin/env python3
"""First-time setup. Run with an installed Python 3.10+ interpreter."""
import errno
import os
import plistlib
from pathlib import Path
import shutil
import subprocess
import sys
import uuid
import venv


def resolve_fiji(path):
    """Resolve a Fiji launcher, application bundle, or installation folder."""
    if path.is_file():
        return path.absolute()
    info = path / 'Contents/Info.plist'
    if path.suffix.lower() == '.app' and info.is_file():
        try:
            with info.open('rb') as stream:
                name = plistlib.load(stream).get('CFBundleExecutable')
        except (OSError, ValueError, plistlib.InvalidFileException):
            name = None
        if isinstance(name, str) and name == Path(name).name:
            candidate = path / 'Contents/MacOS' / name
            if candidate.is_file():
                return candidate.absolute()
    for relative in ('Contents/MacOS/ImageJ-macosx', 'Contents/MacOS/fiji-macos',
                     'ImageJ-win64.exe', 'fiji-windows-x64.exe', 'ImageJ-linux64', 'fiji-linux-x64'):
        candidate = path / relative
        if candidate.is_file():
            return candidate.absolute()
    return None


def find_fiji(project):
    for location in (Path('/Applications/Fiji.app'), Path.home() / 'Applications/Fiji.app',
                     project / 'Fiji.app', project / 'Fiji', Path.home() / 'Fiji.app',
                     Path('C:/Fiji.app'), Path('C:/Program Files/Fiji.app')):
        launcher = resolve_fiji(location)
        if launcher is not None:
            return launcher
    for name in ('fiji', 'ImageJ-linux64', 'ImageJ-win64.exe', 'fiji-windows-x64.exe'):
        location = shutil.which(name)
        if location:
            return Path(location)
    return None


def path_error_message(exc):
    if getattr(exc, 'winerror', None) == 206 or getattr(exc, 'errno', None) == errno.ENAMETOOLONG:
        return f'{exc}\nMove the app or scan folder to a shorter path and try again.'
    return str(exc)


def main():
    if sys.version_info < (3, 10):
        raise RuntimeError('Install Python 3.10 or newer from https://www.python.org/downloads/ and run setup again.')
    # Check before replacing any existing environment. Tk is supplied by Python,
    # rather than pip, and is needed for the desktop interface.
    try:
        import tkinter
        tkinter.Tcl()
    except (ImportError, RuntimeError) as exc:
        raise RuntimeError('This Python installation needs Tkinter/Tk. Install Python with Tcl/Tk support, then run setup again.') from exc

    project = Path(__file__).resolve().parent.parent
    environment = project / '.venv'
    backup = project / ('.venv.previous-' + uuid.uuid4().hex[:8])
    if environment.exists() or environment.is_symlink():
        environment.rename(backup)
        print(f'Previous environment saved as {backup.name}', flush=True)
    try:
        print('Creating a Python environment for this computer...', flush=True)
        venv.EnvBuilder(with_pip=True, symlinks=False).create(environment)
        python = environment / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        print('Installing image dependencies (internet access required)...', flush=True)
        subprocess.run([str(python), '-m', 'pip', 'install', '-r', str(project / 'requirements.txt')], check=True)
        subprocess.run([str(python), '-c', 'import tkinter; from PIL import Image, ImageTk; import rbc_app'], cwd=project / 'app', check=True)
    except Exception:
        # Restore the original environment if installation fails.
        if environment.is_dir() and not environment.is_symlink():
            shutil.rmtree(environment)
        if backup.exists() or backup.is_symlink():
            backup.rename(environment)
        raise

    fiji = find_fiji(project)
    print('\nPython setup complete.', flush=True)
    if fiji:
        print(f'Fiji found: {fiji}')
    else:
        print('Fiji is also required for analysis. Download it from https://fiji.sc/ and install it.')
    print('In the app, use Browse beside Fiji to select the Fiji app or launcher if needed.')
    print('Open Launch RBC Analyzer.command (Mac) or Launch RBC Analyzer.bat (Windows).')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print(f'\nSetup failed: {path_error_message(exc)}', file=sys.stderr)
        sys.exit(1)
