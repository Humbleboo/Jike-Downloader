"""Local verification and non-overwriting recovery of completed transfers."""
import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path
from bench import InvalidDownload

SAVED='已保留（MD5异常）'

def side(target,suffix):
    return target.with_name(target.name+suffix)

def zip_status(path):
    try:
        with zipfile.ZipFile(path) as archive:
            members=archive.infolist()
            if any(i.flag_bits & 1 for i in members):
                return '加密 ZIP，未检查'
            if sum(i.file_size for i in members)>min(32*1024**3,200*path.stat().st_size):
                return '解压量过大，未检查'
            if archive.testzip() is not None:
                return 'ZIP CRC 失败'
            return f'ZIP CRC 通过（{len(members)} 项）'
    except NotImplementedError:
        return '压缩方式不支持，未检查'
    except Exception:
        return 'ZIP 检查失败'

def mismatch(target,expected,actual,sha):
    path=side(target,'.part')
    with path.open('rb') as src:
        again=hashlib.file_digest(src,'md5').hexdigest()
    if again!=actual:
        raise InvalidDownload('两次本地 MD5 不一致，请检查磁盘。已保留断点。')
    return dict(complete=False,md5_verified=False,mismatch=True,expected=expected,
                actual=actual,sha256=sha,size=path.stat().st_size,
                archive=zip_status(path) if target.suffix.lower()=='.zip' else '非 ZIP 文件')

def read_warning(target):
    try:
        report=json.loads(side(target,'.stats.json').read_text(encoding='utf8'))
        if report.get('mismatch') and report['size']==side(target,'.part').stat().st_size:
            return report
    except (OSError,ValueError,KeyError,AttributeError):
        pass

def verify_again(target,report):
    path=side(target,'.part')
    with path.open('rb') as src:
        if hashlib.file_digest(src,'sha256').hexdigest()!=report['sha256']:
            raise InvalidDownload('临时文件内容已变化，停止操作。')
    return path

def saved_dir(target):
    dest=target.parent/SAVED
    dest.mkdir(exist_ok=True)
    if dest.resolve().parent!=target.parent.resolve() or dest.is_symlink():
        raise InvalidDownload('保留目录路径异常')
    return dest

def retain(target,report):
    src=verify_again(target,report)
    dest=saved_dir(target)
    name=target.name[11:]
    out=dest/name
    if out.exists():
        if not out.is_symlink() and out.is_file():
            with out.open('rb') as f:
                if hashlib.file_digest(f,'sha256').hexdigest()==report['sha256']:
                    return out
        out=dest/target.name
    if out.exists():
        raise InvalidDownload('同名文件已存在，未覆盖。')
    with tempfile.NamedTemporaryFile(dir=dest,delete=False) as tmp:
        stage=Path(tmp.name)
    try:
        shutil.copyfile(src,stage)
        with stage.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=report['sha256']:
                raise InvalidDownload('副本校验失败，原文件已保留。')
        os.link(stage,out)
    finally:
        stage.unlink(missing_ok=True)
    return out

def archive_for_retry(target,report):
    verify_again(target,report)
    dest=Path(tempfile.mkdtemp(prefix='原始断点-',dir=saved_dir(target)))
    moved=[]
    try:
        for suffix in ('.part','.resume.json','.stats.json'):
            old=side(target,suffix)
            new=dest/old.name
            old.rename(new)
            moved.append((old,new))
    except OSError:
        for old,new in reversed(moved):
            new.rename(old)
        raise
    return dest
