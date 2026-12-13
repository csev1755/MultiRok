# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['MultiRok.py'],
    pathex=[],
    binaries=[('bin', 'bin')],
    datas=[('server', 'server'), ('settings.ini', '.')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MultiRok',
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
    icon=['server/web/favicon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='MultiRok',
)
app = BUNDLE(
    coll,
    name='MultiRok.app',
    icon='server/web/favicon.ico',
    bundle_identifier=None,
)
