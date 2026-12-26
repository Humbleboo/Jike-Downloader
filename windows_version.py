"""Windows file properties shared by both portable builds."""
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable,
    VarFileInfo, VarStruct, VSVersionInfo,
)

VERSION = (1, 0, 0, 0)
PUBLISHER = 'Humbleboo'


def file_version(filename):
    fields = {
        'CompanyName': PUBLISHER,
        'FileDescription': '即刻 · 夸克网盘下载工具',
        'FileVersion': '.'.join(map(str, VERSION)),
        'InternalName': '即刻',
        'LegalCopyright': f'© 2026 {PUBLISHER}',
        'OriginalFilename': filename,
        'ProductName': '即刻',
        'ProductVersion': '.'.join(map(str, VERSION[:3])),
    }
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=VERSION, prodvers=VERSION, mask=0x3f,
                          flags=0, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
        kids=[
            StringFileInfo([StringTable('080404B0', [
                StringStruct(key, value) for key, value in fields.items()
            ])]),
            VarFileInfo([VarStruct('Translation', [0x0804, 1200])]),
        ],
    )
