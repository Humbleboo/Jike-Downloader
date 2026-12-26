"""Local transfer records. Queue metadata uses Windows user encryption."""
import json
import re
from pathlib import Path
from PySide6.QtCore import QFile
from cloud_library import unseal, write_private
from drive import file_key


def completed(folder):
    rows=[]
    for report in folder.glob('*.stats.json'):
        target=report.with_name(report.name.removesuffix('.stats.json'))
        try:
            data=json.loads(report.read_text(encoding='utf8'))
            if not data.get('complete') or not target.is_file() or not re.match(r'^[0-9a-f]{10}-',target.name):
                continue
            rows.append(dict(file_name=target.name[11:],target=target,size=target.stat().st_size,
                             verification_note=data.get('verification_note',''),finished=report.stat().st_mtime))
        except (OSError,ValueError,AttributeError):
            continue
    return sorted(rows,key=lambda r:r['finished'],reverse=True)


def queue_path(folder,owner):
    import hashlib
    return folder/('.jike-'+hashlib.sha256(owner.encode()).hexdigest()[:16]+'.bin')


def enqueue(folder,owner,rows):
    items=queued(folder,owner)
    keys={r['key'] for r in items}
    for r in rows:
        if 'fid' not in r or file_key(r) in keys:
            continue
        key=file_key(r)
        keys.add(key)
        items.append(dict(fid=r['fid'],file_name=r['file_name'],size=int(r['size']),md5=r.get('md5'),
                          key=key,saved=0))
    write_private(queue_path(folder,owner),dict(owner=owner,items=items))


def queued(folder,owner):
    if not owner:
        return []
    try:
        data=unseal((queue_path(folder,owner)).read_bytes())
        if data['owner']==owner:
            return data['items']
    except Exception:
        pass
    return []


def drop(folder,owner,keys):
    items=queued(folder,owner)
    if items:
        write_private(queue_path(folder,owner),dict(owner=owner,items=[r for r in items if r['key'] not in keys]))


def combine(folder,owner,partials):
    by_key={r['key']:r for r in partials}
    for row in queued(folder,owner):
        by_key[row['key']]={**row,**by_key.get(row['key'],{})}
    return list(by_key.values())


def recycle(path):
    if path.exists():
        if path.is_symlink() or not path.is_file():
            raise OSError('unsupported path')
        result=QFile.moveToTrash(str(path))
        ok=result[0] if isinstance(result,tuple) else result
        if not ok:
            raise OSError('recycle failed')


def remove_local(folder,rows,finished,delete_files,owner):
    for r in rows:
        p=r.get('target')
        if p is None:
            continue
        if p.parent.resolve()!=folder.resolve() or not re.match(r'^[0-9a-f]{10}-',p.name):
            raise OSError('invalid target')
        if finished:
            if delete_files:
                recycle(p)
            recycle(p.with_name(p.name+'.stats.json'))
        else:
            for suffix in ('.part','.resume.json','.stats.json'):
                recycle(p.with_name(p.name+suffix))
    if not finished:
        drop(folder,owner,{r['key'] for r in rows})
