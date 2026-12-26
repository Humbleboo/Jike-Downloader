"""Windows-only, user-scoped encrypted Quark session."""
import hashlib
import json
import os
import time
from pathlib import Path
from collections import deque
from urllib.parse import urlsplit

import win32crypt
from playwright.sync_api import sync_playwright
from quark_api import BASE, call, files, InvalidDownload, MiB

STORE = Path(os.environ['LOCALAPPDATA']) / 'HighSpeedDown' / 'session.bin'
GIB = 1024*MiB


def save(ctx, headers):
    state = ctx.storage_state()
    cookies = [c for c in state['cookies'] if c['domain'].lstrip('.') == 'quark.cn'
               or c['domain'].endswith('.quark.cn')]
    payload = json.dumps([cookies, headers]).encode()
    STORE.parent.mkdir(exist_ok=True, parents=True)
    tmp = STORE.with_suffix('.tmp')
    tmp.write_bytes(win32crypt.CryptProtectData(payload, 'HighSpeedDown', None, None, None, 1))
    tmp.replace(STORE)


def login(p, force=False, stop=None):
    if STORE.exists() and not force:
        cookies, headers = json.loads(win32crypt.CryptUnprotectData(STORE.read_bytes(), None, None, None, 1)[1])
        ctx = p.chromium.launch(channel='msedge').new_context()
        ctx.add_cookies(cookies)
        try:
            items = list(files(ctx, headers))
            print('已复用加密登录状态', flush=True)
            return ctx, headers, items
        except InvalidDownload as exc:
            ctx.browser.close()
            if not str(exc).startswith(('sort HTTP 401','sort API code 41001','sort API code 401')):
                raise
    ctx = p.chromium.launch(channel='msedge', headless=False).new_context()
    tab = ctx.new_page()
    tab.goto('https://pan.quark.cn/', wait_until='domcontentloaded', timeout=60000)
    headers = {'User-Agent':tab.evaluate('navigator.userAgent'), 'Referer':'https://pan.quark.cn/'}
    print('请登录，登录后会自动保存会话', flush=True)
    for _ in range(150):
        if stop and stop.is_set():
            ctx.browser.close()
            raise InvalidDownload('已取消登录')
        tab.wait_for_timeout(2000)
        if any(c['name'] in ('__puus','__pus') for c in ctx.cookies([BASE])):
            items = list(files(ctx, headers))
            save(ctx, headers)
            print('已保存加密登录状态', flush=True)
            return ctx, headers, items
    raise InvalidDownload('登录超时')


def file_key(f):
    return hashlib.sha256(str(f['fid']).encode()).hexdigest()


def find_large(ctx, headers, items, wanted=None):
    queue = deque()
    best = None
    for i in range(100):
        for f in items:
            if f.get('dir') or f.get('file_type') == 'folder':
                queue.append(f['fid'])
                continue
            size = int(f.get('size') or 0)
            if wanted:
                if file_key(f) == wanted:
                    return f
                continue
            if 2*GIB <= size <= 5*GIB:
                return f
            if 0 < size <= 8*GIB and (not best or abs(size-2*GIB)<abs(int(best['size'])-2*GIB)):
                best = f
        if not queue:
            break
        time.sleep(.2)
        items = list(files(ctx, headers, queue.popleft()))
    if best is None:
        raise InvalidDownload('未找到可测文件')
    return best


DOWNLOAD_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                       '(KHTML, like Gecko) quark-cloud-drive/2.5.56 Chrome/100.0.4896.160 '
                       'Electron/18.3.5.12-a038f7b798 Safari/537.36 Channel/pckk_other_ch')

def resolve(ctx, headers, fid):
    h = headers.copy()
    # Desktop API compatibility header used by QuarkLite's getDownloadInfo.
    h['User-Agent'] = DOWNLOAD_AGENT
    item = call(ctx, h, 'download', method='POST', data={'fids':[fid]})['data'][0]
    url = item.get('download_url','')
    u = urlsplit(url)
    if u.scheme != 'https' or not u.hostname or u.username or u.password:
        raise InvalidDownload('下载链接无效')
    save(ctx, headers)
    cookies = ctx.cookies([url])
    if cookies:
        h['Cookie'] = '; '.join(c['name']+'='+c['value'] for c in cookies)
    return url, h, item


def select_large(force=False):
    with sync_playwright() as p:
        ctx, h, items = login(p, force)
        f = find_large(ctx, h, items)
        save(ctx,h)
        print(f"候选文件 {int(f['size'])/GIB:.3f} GiB", flush=True)
        return f


if __name__ == '__main__':
    try:
        select_large()
    except InvalidDownload as e:
        raise SystemExit(str(e))
    except Exception as e:
        raise SystemExit(type(e).__name__)
