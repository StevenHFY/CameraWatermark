# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
project = Path(SPECPATH)
a = Analysis(
    [str(project / 'desktop_app.py')],
    pathex=[str(project)],
    binaries=[],
    datas=[(str(project / 'settings.json'), '.'), (str(project / 'assets'), 'assets')],
    hiddenimports=[], hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name='相机水印', debug=False, bootloader_ignore_signals=False,
    strip=False, upx=False, console=False, disable_windowed_traceback=False,
    icon=str(project / 'assets/app.ico'),
    version=str(project / 'version_info.txt'),
)
