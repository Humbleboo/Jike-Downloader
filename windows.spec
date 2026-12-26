# -*- mode: python ; coding: utf-8 -*-
from runpy import run_path
file_version = run_path('windows_version.py')['file_version']
a = Analysis(['desktop.py'], excludes=['tkinter','matplotlib','pandas','scipy',
    'torch','IPython','PyQt5','PyQt6','PySide6.QtWebEngineWidgets'])
pyz = PYZ(a.pure)
options = dict(console=False, upx=False, icon='build/plane.ico')
portable = EXE(pyz, a.scripts, [], exclude_binaries=True, name='即刻',
               version=file_version('即刻.exe'), **options)
folder = COLLECT(portable, a.binaries, a.datas, upx=False, name='即刻')
single = EXE(pyz, a.scripts, a.binaries, a.datas, [], name='即刻-Windows-x64',
             version=file_version('即刻-Windows-x64.exe'), runtime_tmpdir='.', **options)
