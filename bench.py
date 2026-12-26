import json
import os
import sys
import re
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import requests

MiB = 1024 ** 2


class InvalidDownload(Exception):
    pass


def sample(url, headers, start, end, size=None, tag=None, client=requests):
    h = {**headers, "Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"}
    with client.get(url, headers=h, stream=True, allow_redirects=False,
                      timeout=(8, 15)) as response:
        if response.status_code != 206:
            raise InvalidDownload(f"需要 HTTP 206，收到 {response.status_code}")
        match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
        if not match or tuple(map(int, match.groups()[:2])) != (start, end):
            raise InvalidDownload("Content-Range 与请求不符")
        total = int(match[3])
        current = response.headers.get("ETag")
        if total <= end or (size is not None and total != size) or (tag and current != tag):
            raise InvalidDownload("文件大小或 ETag 发生变化")
        count = sum(len(block) for block in response.iter_content(32768))
        if count != end - start + 1:
            raise InvalidDownload("分片长度不符")
        return total, current


def benchmark(url, headers, length=2*MiB, filename=None, expected_size=None, long_run=False):
    size, tag = sample(url, headers, 0, 0, expected_size)
    order = [1, 2, 4, 8, 8, 4, 2, 1]
    length = min(length, 680*1024, size // len(order) // 8 * 8)
    if long_run:
        order = [1, 8, 8, 1]
        length = min(2*MiB, size // 16 // 8 * 8)
    if not length:
        raise InvalidDownload("文件小于 64 字节")
    print(f"每轮 {length} bytes", flush=True)
    results = []
    offset = 0
    failures = []
    def save():
        if filename:
            Path(filename).write_text(json.dumps(dict(file_bytes=size, bytes_per_batch=length, rounds=results, failures=failures), indent=2))
    for i, n in enumerate(order):
        step = length // n
        repeats = min(10, 2*MiB // length - 1)
        if long_run:
            repeats = 3
            offset = i * 4 * length
        for attempt in range(1 if long_run else 2):
            clients = [requests.Session() for _ in range(n)]
            try:
                with ThreadPoolExecutor(n) as pool:
                    for k in range(repeats + 1):
                        tasks = []
                        if k == 1:
                            before = time.perf_counter()
                        for j in range(n):
                            start = offset + j * step
                            tasks.append(pool.submit(sample, url, headers, start, start+step-1, size, tag, clients[j]))
                        for task in tasks:
                            task.result()
                        offset = (offset + length) % ((size // length) * length)
                        if not long_run and k >= 1 and time.perf_counter()-before >= 5:
                            break
                    elapsed = time.perf_counter() - before
                speed = length * k / 1024 / elapsed
                print(f"{n} 连接  {elapsed:.3f} s  {speed:.1f} KiB/s", flush=True)
                results.append(dict(connections=n, seconds=elapsed, KiB_s=speed, measured_bytes=k*length, retries=attempt))
                save()
                break
            except requests.RequestException as exc:
                print(type(exc).__name__, flush=True)
                failures.append(dict(round_index=i, connections=n, error=type(exc).__name__, attempt=attempt))
                save()
            finally:
                for client in clients:
                    client.close()
    med = {n: statistics.median(r["KiB_s"] for r in results if r["connections"] == n)
           for n in sorted({r["connections"] for r in results})}
    summary = {n: dict(KiB_s=v, ratio=v/med[1] if 1 in med else None) for n, v in med.items()}
    print(json.dumps(summary, indent=2))
    return dict(file_bytes=size, bytes_per_batch=length, rounds=results, failures=failures, summary=summary)


def quark(filename):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        exe = Path(os.environ["LOCALAPPDATA"]) / "Programs/Quark/quark.exe"
        opts = {"channel": "msedge"} if "--edge" in sys.argv else {"executable_path": str(exe)}
        browser = p.chromium.launch(**opts, headless=False, timeout=20000)
        ctx = browser.new_context(accept_downloads=False)
        found = []
        def on_download(download):
            u = urlsplit(download.url)
            if u.scheme == "https" and (u.hostname or "").endswith((".quark.cn", ".quarkpan.cn")):
                found.append(download.url)
                download.cancel()

        ctx.on("page", lambda tab: tab.on("download", on_download))
        page = ctx.new_page()
        def is_link(r):
            u = urlsplit(r.url)
            return (u.scheme == "https" and (u.hostname or "").endswith(".quark.cn")
                    and u.path.endswith("/file/download") and r.request.method == "POST")
        print("请在临时浏览器登录普通账号，选一个自有文件，点击下载。", flush=True)
        ctx.on("response", lambda r: found.append(r) if is_link(r) else None)
        page.goto("https://pan.quark.cn/", wait_until="domcontentloaded", timeout=60000)
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline and ctx.pages:
            if not found:
                ctx.pages[-1].wait_for_timeout(250)
                continue
            event = found.pop(0)
            if isinstance(event, str):
                url = event
                break
            data = event.json().get("data")
            if isinstance(data, list) and len(data) == 1 and data[0].get("download_url"):
                url = data[0]["download_url"]
                break
            print("网页未返回单文件直链，可改选较小文件。", flush=True)
        else:
            raise InvalidDownload("未收到浏览器下载链接，原生网盘任务无法直接测速")
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname or u.username or u.password:
            raise InvalidDownload("下载地址不符合要求")
        headers = {"User-Agent": ctx.pages[-1].evaluate("navigator.userAgent"),
                   "Referer": "https://pan.quark.cn/"}
        cookies = ctx.cookies([url])
        if cookies:
            headers["Cookie"] = "; ".join(c["name"]+"="+c["value"] for c in cookies)
        browser.close()
    return benchmark(url, headers, filename=filename)


if __name__ == "__main__":
    try:
        filename = time.strftime("quark-%Y%m%d-%H%M%S.json")
        report = quark(filename)
        Path(filename).write_text(json.dumps(report, indent=2))
        print(filename)
    except InvalidDownload as exc:
        raise SystemExit(str(exc))
    except Exception as exc:
        raise SystemExit(f"测试中止 {type(exc).__name__}，为保护登录信息已隐藏请求详情")
