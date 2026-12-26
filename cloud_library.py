"""Small, account-bound directory snapshots. Only cloud metadata is cached."""
import hashlib
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode

import requests
import win32crypt

from drive import STORE
from quark_api import BASE, PARAMS, InvalidDownload


def seal(value):
    raw=json.dumps(value,ensure_ascii=False).encode()
    return win32crypt.CryptProtectData(raw,'即刻',None,None,None,1)


def unseal(raw):
    return json.loads(win32crypt.CryptUnprotectData(raw,None,None,None,1)[1])


def write_private(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.'+uuid.uuid4().hex+'.tmp')
    tmp.write_bytes(seal(value))
    tmp.replace(path)


def identity():
    if not STORE.exists():
        return None
    cookies,_=unseal(STORE.read_bytes())
    stable=sorted((c['name'],c['value']) for c in cookies if c['name']=='__pus')
    return hashlib.sha256(json.dumps(stable or cookies,sort_keys=True).encode()).hexdigest()


def cached_path(folder):
    return STORE.parent/'index'/(hashlib.sha256(str(folder).encode()).hexdigest()+'.bin')


def snapshot(folder,owner):
    try:
        val=unseal(cached_path(folder).read_bytes())
        if owner and val['owner']==owner and time.time()-val['time']<7*86400:
            return val
    except Exception:
        pass
    return None


def remember(folder,owner,rows):
    if owner and owner==identity():
        safe=[{k:v for k,v in r.items() if k not in ('thumbnail','big_thumbnail','preview_url')} for r in rows]
        write_private(cached_path(folder),dict(owner=owner,time=time.time(),rows=safe))


def clear_index():
    for p in (STORE.parent/'index').glob('*.bin'):
        p.unlink(missing_ok=True)


def session():
    if not STORE.exists():
        raise InvalidDownload('请先登录夸克网盘。')
    cookies,headers=unseal(STORE.read_bytes())
    client=requests.Session()
    client.headers.update(headers)
    for c in cookies:
        client.cookies.set(c['name'],c['value'],domain=c['domain'],path=c.get('path','/'),secure=c.get('secure',True))
    return client


def check(response):
    try:
        body=response.json()
    except ValueError:
        raise InvalidDownload('网盘响应异常，请检查网络设置。') from None
    if response.status_code in (401,403) or body.get('code') in (401,41001):
        raise InvalidDownload('登录状态失效，请重新扫码。')
    if response.status_code!=200 or body.get('code',0)!=0 or body.get('status',200)!=200:
        code=body.get('code')
        raise InvalidDownload(f"网盘请求失败（{code if isinstance(code,int) else response.status_code}）")
    return body


def pages(client,folder):
    seen=set()
    for page in range(1,501):
        args=dict(PARAMS,pdir_fid=folder,_page=page,_size=100,_fetch_total=1,
                  _fetch_sub_dirs=0,_sort='file_type:asc,updated_at:desc',fetch_all_file=1)
        body=check(client.get(BASE+'sort',params=args,timeout=(6,12),allow_redirects=False))
        items=body['data']['list']
        batch=[]
        for f in items:
            if f['fid'] in seen:
                continue
            seen.add(f['fid'])
            batch.append({k:f[k] for k in ('file_name','size','dir','fid','file_type','md5','updated_at','thumbnail','big_thumbnail','preview_url') if k in f})
        yield batch
        total=body.get('metadata',{}).get('_total')
        if not items or (total is not None and page*100>=int(total)) or (total is None and len(items)<100):
            return
        if not batch:
            raise InvalidDownload('目录分页异常，请刷新。')
    raise InvalidDownload('目录过大，请在子目录中查看。')


def mutate(client,action,items,name=None,folder='0'):
    if action=='delete' and items:
        data=dict(action_type=1,exclude_fids=[],filelist=[x['fid'] for x in items])
    elif action=='rename' and len(items)==1 and name:
        data=dict(fid=items[0]['fid'],file_name=name)
    elif action=='mkdir' and name:
        action=''
        data=dict(pdir_fid=folder,file_name=name,dir_path='',dir_init_lock=False)
    else:
        raise InvalidDownload('操作参数无效')
    return check(client.post(BASE+action if action else BASE.rstrip('/'),params=PARAMS,json=data,
                             timeout=(6,20),allow_redirects=False))


def qr_login(stop,emit):
    from reportlab.graphics.barcode.qrencoder import QRCode,QRErrorCorrectLevel
    base='https://uop.quark.cn/cas/ajax/'
    with requests.Session() as c:
        c.headers.update({'Referer':'https://pan.quark.cn/','User-Agent':'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36'})
        def request(method,**args):
            r=c.get(base+method,params=dict(client_id='532',v='1.2',request_id=str(uuid.uuid4()),**args),timeout=(5,10))
            return (r.json().get('data') or {}).get('members') or {}
        token=request('getTokenForQrcodeLogin').get('token')
        if not token:
            raise InvalidDownload('二维码暂时不可用，请重试。')
        link='https://su.quark.cn/4_eMHBJ?'+urlencode(dict(token=token,client_id='532',ssb='weblogin',
            uc_param_str='',uc_biz_str='S:custom|OPT:SAREA@0|OPT:IMMERSIVE@1|OPT:BACK_BTN_STYLE@0'))
        qr=QRCode(None,QRErrorCorrectLevel.M)
        qr.addData(link)
        qr.make()
        emit(qr.modules)
        deadline=time.monotonic()+135
        while time.monotonic()<deadline and not stop.wait(2):
            ticket=request('getServiceTicketByQrcodeToken',token=token).get('service_ticket')
            if not ticket:
                continue
            c.get('https://pan.quark.cn/account/info',params={'st':ticket,'lw':'scan'},timeout=(6,12)).raise_for_status()
            next(pages(c,'0'))
            cookies=[dict(name=k.name,value=k.value,domain=k.domain,path=k.path,secure=k.secure,
                          expires=k.expires or -1,httpOnly=k.has_nonstandard_attr('HttpOnly'),sameSite='Lax')
                     for k in c.cookies if k.domain.lstrip('.')=='quark.cn' or k.domain.endswith('.quark.cn')]
            if cookies and not stop.is_set():
                return [cookies,{k:c.headers[k] for k in ('Referer','User-Agent')}]
        if not stop.is_set():
            raise InvalidDownload('二维码已过期，请刷新。')
