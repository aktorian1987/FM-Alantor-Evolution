# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = []
hiddenimports += collect_submodules('fmsave')
hiddenimports += collect_submodules('backports.zstd')


a = Analysis(
    ['C:/AI/FM-Dynamic-Evolution/fmde_desktop_entry.py'],
    pathex=['C:/AI/FM-Dynamic-Evolution', 'C:/AI/FM-Dynamic-Evolution/third_party/fmsave/src'],
    binaries=[],
    datas=[('C:/AI/FM-Dynamic-Evolution/assets', 'assets'), ('C:/AI/FM-Dynamic-Evolution/fmde_desktop/locales', 'fmde_desktop/locales'), ('C:/AI/FM-Dynamic-Evolution/fmde/profiles/fm27', 'fmde/profiles/fm27'), ('C:/AI/FM-Dynamic-Evolution/third_party/FMLibreEditor/profiles/fm27', 'third_party/FMLibreEditor/profiles/fm27'), ('C:/AI/FM-Dynamic-Evolution/LICENSE', '.'), ('C:/AI/FM-Dynamic-Evolution/THIRD_PARTY_NOTICES.md', '.'), ('C:/AI/FM-Dynamic-Evolution/CREDITS.md', '.')],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PySide6.QtWebEngine', 'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtPdf', 'PySide6.QtPdfWidgets', 'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.QtQuick', 'PySide6.QtQml', 'PySide6.QtMultimedia'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='FMAE',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version='C:/AI/FM-Dynamic-Evolution/build/version.txt',
    icon=['C:/AI/FM-Dynamic-Evolution/assets/alantor_shield.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='FMAE',
)
