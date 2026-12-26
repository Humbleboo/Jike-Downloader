"""Build portable Windows distributions from the desktop entry point."""
from pathlib import Path
import os
import platform
import shutil
import subprocess
import sys
import zipfile


def build():
    if sys.platform!='win32' or sys.maxsize<=2**32 or platform.machine().upper() not in ('AMD64','X86_64'):
        raise SystemExit('Use Windows x64 and 64-bit Python to build this release.')
    root=Path(__file__).resolve().parent
    os.chdir(root)
    from PySide6.QtWidgets import QApplication
    from PIL import Image
    from appearance import plane_icon
    app=QApplication(['builder','-platform','offscreen'])
    Path('build').mkdir(exist_ok=True)
    icon=Image.fromqpixmap(plane_icon().pixmap(192,192))
    icon.save('build/plane.ico',sizes=[(d,d) for d in (16,24,32,48,64,96,128,192)])
    subprocess.run([sys.executable,'-X','utf8','-m','PyInstaller',
                    '--noconfirm','--distpath','dist/windows','windows.spec'],check=True)
    out=root/'dist/windows'
    folder=out/'即刻'
    for target in (out,folder):
        shutil.copyfile(root/'LICENSE',target/'LICENSE')
    for path in folder.rglob('*'):
        if path.name.lower() in {'session.bin','session.tmp','downloads','.lock','cookies'} or path.suffix=='.part':
            raise RuntimeError('Unexpected user data in the output directory')
    with zipfile.ZipFile(out/'即刻-Windows-x64.zip','w',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for path in sorted(folder.rglob('*')):
            if path.is_file():
                archive.write(path,path.relative_to(out))


if __name__=='__main__':
    build()
