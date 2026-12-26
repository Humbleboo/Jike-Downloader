"""Read-only Quark API benchmark. Browser is used only for interactive login."""
import time
import sys
import json
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from bench import benchmark, InvalidDownload, MiB

BASE = "https://drive.quark.cn/1/clouddrive/file/"
PARAMS = dict(pr="ucpro", fr="pc", uc_param_str="")


def call(ctx, headers, endpoint, **args):
    params = {**PARAMS, **args.pop("params", {})}
    resp = ctx.request.fetch(BASE + endpoint, headers=headers, params=params,
                             max_redirects=0, timeout=20000, **args)
    try:
        if resp.status != 200:
            try:
                code = resp.json().get("code")
            except ValueError:
                code = None
            suffix = f" API code {code}" if isinstance(code, int) else ""
            raise InvalidDownload(f"{endpoint} HTTP {resp.status}{suffix}")
        data = resp.json()
        if data.get("code", 0) != 0 or data.get("status", 200) != 200:
            code = data.get("code")
            raise InvalidDownload(f"{endpoint} API code {code if isinstance(code,int) else -1}")
        return data
    finally:
        resp.dispose()


def files(ctx, headers, folder="0"):
    for page in range(1, 501):
        body = call(ctx, headers, "sort", method="GET", params=dict(
            pdir_fid=folder, _page=page, _size=100, _fetch_total=1,
            _fetch_sub_dirs=0, _sort="file_type:asc,updated_at:desc", fetch_all_file=1))
        items = body["data"]["list"]
        yield from items
        if not items or page*100 >= int(body.get("metadata", {}).get("_total", 10**9)):
            return
        if len(items) < 100 and "_total" not in body.get("metadata", {}):
            return
    raise InvalidDownload("目录过大")


def choose(items):
    large = [f for f in items if int(f.get("size") or 0) >= 16*MiB and not f.get("dir")]
    if not large:
        raise InvalidDownload("根目录无 16 MiB 以上文件")
    import tkinter as tk
    win = tk.Tk()
    win.title("选择授权测速文件（双击确认）")
    win.attributes("-topmost", True)
    box = tk.Listbox(win, width=88, height=16)
    box.pack()
    for f in large:
        box.insert(tk.END, f'{int(f["size"])/MiB:.1f} MiB    {f["file_name"]}')
    selected = []
    def pick(event):
        if box.curselection():
            selected.append(large[box.curselection()[0]])
            win.destroy()
    box.bind("<Double-Button-1>", pick)
    win.after(180000, win.destroy)
    win.mainloop()
    if not selected:
        raise InvalidDownload("未选择文件")
    return selected[0]


def acquire():
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=False)
        ctx = browser.new_context()
        tab = ctx.new_page()
        tab.goto("https://pan.quark.cn/", wait_until="domcontentloaded", timeout=60000)
        headers = {"User-Agent": tab.evaluate("navigator.userAgent"), "Referer": "https://pan.quark.cn/"}
        print("请登录网盘，登录后无需点击下载。", flush=True)
        until = time.monotonic()+300
        failures = 0
        while time.monotonic() < until and ctx.pages:
            ctx.pages[-1].wait_for_timeout(2000)
            if not any(c["name"] in ("__puus","__pus","__kp") for c in ctx.cookies([BASE])):
                continue
            try:
                items = list(files(ctx, headers))
                break
            except InvalidDownload as exc:
                failures += 1
                if failures >= 3:
                    raise
                print(exc, flush=True)
        else:
            raise InvalidDownload("登录等待结束")
        print("已读取根目录", flush=True)
        f = choose(items)
        print(f'文件大小 {int(f["size"])/MiB:.2f} MiB', flush=True)
        body = call(ctx, headers, "download", method="POST", data={"fids":[f["fid"]]})
        link = body["data"][0]
        url = link.get("download_url","")
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname or u.username or u.password:
            raise InvalidDownload("未返回有效 HTTPS 下载地址")
        cookies = ctx.cookies([url])
        if cookies:
            headers["Cookie"] = "; ".join(c["name"]+"="+c["value"] for c in cookies)
        browser.close()
        return url, headers, int(f["size"])


if __name__ == "__main__":
    try:
        url, headers, size = acquire()
        name = time.strftime("quark-api-%Y%m%d-%H%M%S.json")
        report = benchmark(url, headers, filename=name, expected_size=size, long_run='--long' in sys.argv)
        Path(name).write_text(json.dumps(report, indent=2))
    except InvalidDownload as exc:
        raise SystemExit(str(exc))
    except Exception as exc:
        import traceback
        raise SystemExit(f"{type(exc).__name__} at " + str([(x.name,x.lineno) for x in traceback.extract_tb(exc.__traceback__) if x.filename.endswith(("quark_api.py","bench.py"))]))
