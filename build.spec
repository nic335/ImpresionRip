# PyInstaller spec file for ImpresionRip

block_cipher = None

# Collect data files
import os
import sys

datas = [
    ('resources', 'resources'),
]

# Hidden imports for Dear PyGui and dependencies
hiddenimports = [
    'dearpygui',
    'dearpygui.dearpygui',
    'PIL',
    'PIL.Image',
    'PIL.ImageFile',
    'PIL.PngImagePlugin',
    'PIL.JpegImagePlugin',
    'PIL.TiffImagePlugin',
    'numpy',
    'numpy.core.multiarray',
    'numpy.lib.format',
    'imageio',
    'imageio.plugins',
    'colour',
    'colour.io',
    'colour.models',
    'colour.colorimetry',
    'networkx',
    'skimage',
    'skimage.color',
    'skimage.filters',
    'skimage.restoration',
    'scipy',
    'scipy.ndimage',
    'scipy.interpolate',
    'scipy.signal',
    'json',
    'base64',
    'pathlib',
    'dataclasses',
    'typing',
]

# Exclude unnecessary modules to reduce size
excludes = [
    'tkinter',
    'matplotlib',
    'pandas',
    'jupyter',
    'notebook',
    'IPython',
    'pytest',
    'black',
    'ruff',
    'mypy',
    'sphinx',
    'setuptools',
    'wheel',
    'pip',
]

a = Analysis(
    ['src/main.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='ImpresionRip',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='resources/icons/app.ico' if os.path.exists('resources/icons/app.ico') else None,
)