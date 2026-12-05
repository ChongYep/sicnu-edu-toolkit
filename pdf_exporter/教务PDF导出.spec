# -*- mode: python ; coding: utf-8 -*-
import os

BASE_DIR = os.path.abspath(SPECPATH)
ROOT_DIR = os.path.dirname(BASE_DIR)

a = Analysis(
    [os.path.join(BASE_DIR, 'main.py')],
    pathex=[BASE_DIR],
    binaries=[],
    datas=[],
    hiddenimports=['cryptography', 'lxml', 'lxml.etree', 'lxml.html'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tkinter', '_tkinter', 'PIL', 'unittest', 'pydoc', 'doctest',
        'PyQt6.QtQml', 'PyQt6.QtQuick', 'PyQt6.QtQuickWidgets',
        'PyQt6.QtNetwork', 'PyQt6.QtSql', 'PyQt6.QtMultimedia',
        'PyQt6.QtMultimediaWidgets', 'PyQt6.QtOpenGL', 'PyQt6.QtOpenGLWidgets',
        'PyQt6.QtPrintSupport', 'PyQt6.QtSvg', 'PyQt6.QtSvgWidgets',
        'PyQt6.QtBluetooth', 'PyQt6.QtNfc', 'PyQt6.QtPositioning',
        'PyQt6.QtSensors', 'PyQt6.QtSerialPort', 'PyQt6.QtTest',
        'PyQt6.QtWebChannel', 'PyQt6.QtWebSockets', 'PyQt6.QtXml',
        'PyQt6.QtDBus', 'PyQt6.QtDesigner', 'PyQt6.QtHelp', 'PyQt6.QtPdf',
    ],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='教务PDF导出',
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
    icon=[os.path.join(ROOT_DIR, 'app.ico')],
)
