import asyncio
import aiohttp
from yarl import URL


import hashlib
import json
import os
import shutil
import time
from collections import Counter, deque
from route_metrics import Route, proxy_mode
from threading import local

import requests
from bench import MiB, InvalidDownload
from integrity import mismatch,side
from fastcrc import crc64
from lane_monitor import LaneMonitor

PART = MiB//2
tls = local()


def atomic(path, value):
    tmp = path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value, indent=2), encoding='utf8')
    for attempt in range(5):
        try:
            tmp.replace(path)
            break
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(.05)


def fetch(url, headers, start, end, size, tag, progress=None, stop=None, direct=False):
    if not hasattr(tls,'client'):
        tls.client = requests.Session()
    tls.client.trust_env = not direct
    h = dict(headers, Range=f'bytes={start}-{end}', **{'Accept-Encoding':'identity'})
    with tls.client.get(url, headers=h, stream=True, timeout=(8,20), allow_redirects=False) as r:
        if r.status_code in (408,429,500,502,503,504):
            raise requests.HTTPError(str(r.status_code))
        if r.status_code != 206:
            raise InvalidDownload(f'HTTP {r.status_code}')
        if r.headers.get('Content-Range') != f'bytes {start}-{end}/{size}':
            raise InvalidDownload('错误分片范围')
        if tag and r.headers.get('ETag') != tag:
            raise InvalidDownload('ETag 变化')
        data = bytearray()
        for block in r.iter_content(32*1024):
            if stop and stop.is_set():
                return None
            if progress:
                progress(len(block))
            data.extend(block)
            if len(data)>end-start+1:
                raise InvalidDownload('分片超长')
        if len(data)!=end-start+1:
            raise requests.ConnectionError('短分片')
        return data


def tune(n, speed, previous, failed, cap):
    if failed or previous and speed < previous*.70:
        return max(2,n//2) if cap>=2 else 1
    if not previous or speed >= previous*.97:
        return min(cap,n+2)
    return n


def open_session(cap, direct, route=None):
    return aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(limit=cap, limit_per_host=cap),
        timeout=aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=20),
        auto_decompress=False, trust_env=not direct,
        trace_configs=[route.trace] if route else [],
        cookie_jar=aiohttp.DummyCookieJar(),
    )


async def read_range(session, url, headers, start, end, size, tag=None, progress=None, probe=None):
    h = dict(headers, Range=f'bytes={start}-{end}', **{'Accept-Encoding':'identity'})
    async with session.get(URL(url, encoded=True), headers=h, allow_redirects=False) as r:
        if r.status in (408, 500, 502, 504):
            raise aiohttp.ClientConnectionError(str(r.status))
        if r.status != 206:
            raise InvalidDownload(f'HTTP {r.status}')
        if r.headers.get('Content-Range') != f'bytes {start}-{end}/{size}':
            raise InvalidDownload('错误分片范围')
        current = r.headers.get('ETag')
        if probe is not None:
            probe['crc']=valid_crc(r.headers.get('x-oss-hash-crc64ecma'))
        if tag and current != tag:
            raise InvalidDownload('ETag 变化')
        data = bytearray()
        async for block in r.content.iter_chunked(32768):
            if progress:
                progress(len(block))
            data.extend(block)
            if len(data) > end-start+1:
                raise InvalidDownload('分片超长')
        if len(data) != end-start+1:
            raise aiohttp.ClientPayloadError('短分片')
        return data, current


def transfer(*args, **kwargs):
    return asyncio.run(transfer_async(*args, **kwargs))


async def transfer_async(url, headers, target, size, key, md5='', cap=12, pause_mb=0, direct=False, dynamic=False, fixed_cap=False,
                         on_progress=None, cancel=None, diagnostics=True, on_network=None):
    if not 1 <= cap <= 256:
        raise ValueError('并发范围 1–256')
    route = Route(live=bool(on_network)) if diagnostics or on_network else None
    if on_network:
        route.proxy=proxy_mode(url,direct)
        on_network(route.snapshot())
    async with open_session(cap, direct, route) as session:
        probe={}
        _, tag = await read_range(session, url, headers, 0, 0, size,probe=probe)
        return await _download(session, url, headers, target, size, key, md5, cap, pause_mb, direct, tag, route, dynamic, fixed_cap, on_progress, cancel,probe.get('crc'),on_network)


UNIT = PART//4


class AdaptiveLimit:
    """Only change admission of new requests. Never cancel useful in-flight work."""
    def __init__(self,cap):
        self.cap=cap
        self.limit=min(cap,32)
        self.elapsed=self.baseline=self.hold=self.slow=0
        self.before=None

    def update(self,seconds,rate,errors,finished):
        old=self.limit
        self.elapsed+=seconds
        self.hold=max(0,self.hold-seconds)
        overloaded=errors>=max(2,old*.04,finished*.08) or (errors and old<=8)
        if overloaded:
            self.limit=max(1,old*2//3)
            self.hold=12
        elif rate<=0 or errors:
            return old
        elif self.before and self.elapsed>=4:
            prior,base=self.before
            self.before=None
            if rate<base*1.05:
                self.limit=prior
                self.hold=20
            elif rate>=base*1.25 and old<self.cap:
                self.before=(old,rate)
                self.limit=min(self.cap,old*2)
        elif self.baseline and rate<self.baseline*.65:
            self.slow+=1
            if self.slow>=2:
                self.limit=max(1,old*3//4)
                self.hold=12
        elif not self.hold and self.elapsed>=4 and old<self.cap:
            self.before=(old,rate)
            self.limit=min(self.cap,old*2)
        else:
            self.slow=0
        if old!=self.limit:
            if self.limit<old:
                self.before=None
            self.elapsed=self.baseline=self.slow=0
        elif not self.slow:
            self.baseline=rate if not self.baseline else .7*self.baseline+.3*rate
        return self.limit


class Scheduler:
    """Network ranges may be smaller or larger than persistent checkpoints."""
    def __init__(self, offsets, size, dynamic):
        self.size = size
        self.dynamic = dynamic
        self.queue = deque(i for pos in offsets for i in range(pos, min(pos+PART,size), UNIT))
        self.width = 2 if dynamic else 4
        self.rate = None
        self.counts = Counter()
        self.fragments = {}
        self.last_width=0

    def take(self, lanes=1):
        first = self.queue.popleft()
        length = 1
        # Leave several batches for faster lanes to pick up near the end.
        width = self.width
        if self.dynamic:
            width = min(width, max(1, (len(self.queue)+1)//(3*lanes)))
        while length < width and self.queue and self.queue[0] == first + length*UNIT:
            self.queue.popleft()
            length += 1
        end = min(first + length*UNIT, self.size)
        self.last_width=end-first
        self.counts[str(end-first)] += 1
        return first, end

    def retry(self, start, end):
        self.queue.extend(range(start,end,UNIT))
        if self.dynamic:
            self.width = max(1,self.width//2)

    def observe(self, count, elapsed):
        if not self.dynamic:
            return
        rate = count/max(elapsed,0.001)
        self.rate = rate if self.rate is None else 0.7*self.rate+0.3*rate
        target = self.rate*6/UNIT
        if target < self.width*0.75:
            self.width = max(1,self.width//2)
        elif target > self.width*1.5:
            self.width = min(16,self.width*2)

    def commit(self, out, done, start, data):
        out.seek(start)
        out.write(data)
        saved = 0
        for pos in range(start,start+len(data),UNIT):
            base = pos//PART*PART
            self.fragments[base] = self.fragments.get(base,0)+min(UNIT,self.size-pos)
            expected = min(PART,self.size-base)
            if self.fragments[base] == expected:
                del self.fragments[base]
                out.seek(base)
                block = out.read(expected)
                if len(block)!=expected:
                    raise InvalidDownload('落盘长度异常')
                done[str(base)] = hashlib.sha256(block).hexdigest()
                saved += expected
        return saved


async def _download(session, url, headers, target, size, key, md5, cap, pause_mb, direct, tag, route, dynamic, fixed_cap, on_progress, cancel,storage_crc,on_network):
    path = target.with_name(target.name+'.part')
    state = target.with_name(target.name+'.resume.json')
    report = target.with_name(target.name+'.stats.json')
    if target.exists():
        raise InvalidDownload('目标已存在')
    identity = [key,size,tag,md5,PART]
    meta = dict(identity=identity, done={})
    if state.exists():
        meta = json.loads(state.read_text())
        old = meta['identity']
        if old[:-1]==identity[:-1] and old[-1]!=PART and old[-1]%PART==0 and path.exists():
            converted = {}
            with path.open('rb') as src:
                for offset, checksum in meta['done'].items():
                    src.seek(int(offset))
                    raw = src.read(old[-1])
                    if hashlib.sha256(raw).hexdigest()==checksum:
                        for j in range(0,len(raw),PART):
                            converted[str(int(offset)+j)] = hashlib.sha256(raw[j:j+PART]).hexdigest()
            meta = dict(identity=identity, done=converted)
        if meta['identity']!=identity:
            raise InvalidDownload('文件版本不匹配，保留已有分片')
    elif path.exists():
        raise InvalidDownload('已有未知临时文件')
    if not path.exists() and shutil.disk_usage(target.parent).free < size+64*MiB:
        raise InvalidDownload('磁盘空间不足')
    done = meta['done']
    pending = deque()
    with path.open('r+b' if path.exists() else 'x+b') as out:
        out.truncate(size)
        for pos in range(0,size,PART):
            if str(pos) in done:
                out.seek(pos)
                if hashlib.sha256(out.read(min(PART,size-pos))).hexdigest()==done[str(pos)]:
                    continue
                del done[str(pos)]
            pending.append(pos)
        atomic(state,meta)
        total = size-sum(min(PART,size-i) for i in pending)
        initial = total
        print(f'已验证 {total/MiB:.1f}/{size/MiB:.1f} MiB',flush=True)
        stats = dict(size=size,resumed=initial,windows=[],retries=0,complete=False,direct=direct)
        controller=AdaptiveLimit(cap)
        n = cap if fixed_cap else controller.limit
        stats.update(adaptive=not fixed_cap,cap=cap,adjustments=[])
        # Limit a comparison round to an exact set of checkpoints.
        if fixed_cap and pause_mb:
            pending = list(pending)[:pause_mb*MiB//PART]
        scheduler = Scheduler(pending,size,dynamic)
        stats.update(dynamic=dynamic,range_bytes=scheduler.counts)
        active, retries = {}, {}
        start = tick = time.monotonic()
        received = last = 0
        last_ui = start
        last_bytes = 0
        if on_progress:
            on_progress(total, size, 0, 0, 0, 0)

        buffered = {}
        watch=LaneMonitor(cap)
        def publish():
            sample=route.snapshot(time.monotonic()-start,total-initial)
            sample.update(watch.snapshot(time.monotonic()))
            sample.update(limit=n,cap=cap,range_size=scheduler.last_width,adaptive=not fixed_cap,dynamic=dynamic)
            on_network(sample)

        async def monitor():
            while True:
                publish()
                await asyncio.sleep(1)

        ticker=asyncio.create_task(monitor()) if on_network else None
        async def request(lane):
            pos,end=lane.start,lane.end
            begin = time.monotonic()
            first = True
            def progress(count):
                nonlocal received, first
                if first and route:
                    route.times['first_byte'].append(time.monotonic()-begin)
                    first = False
                received += count
                lane.receive(count)
                buffered[pos] = buffered.get(pos,0) + count
            data, _ = await read_range(session,url,headers,pos,end-1,size,tag,progress)
            return data, time.monotonic()-begin

        sample_start=start
        sample_bytes=sample_errors=sample_finished=0
        try:
            while scheduler.queue or active:
                limit = min(n, 8 + int((time.monotonic()-start)*16)) if fixed_cap else n
                while scheduler.queue and len(active)<limit:
                    # Reserve enough small ranges for lanes that join during ramp-up.
                    pos,end = scheduler.take(cap if dynamic and not controller.hold else n)
                    lane=watch.assign(pos,end,retries.get(pos,0))
                    task = asyncio.create_task(request(lane))
                    active[task] = lane
                ready,_ = await asyncio.wait(active,timeout=.25 if limit<n else 1,return_when=asyncio.FIRST_COMPLETED)
                if not (cancel and cancel.is_set()):
                    watch.inspect(active,not scheduler.queue and len(active)<=max(2,n//8),time.monotonic())
                    stats['stall_resets']=watch.rescues
                delay = 0
                for task in ready:
                    lane=active.pop(task)
                    watch.release(lane)
                    pos,end=lane.start,lane.end
                    sample_finished+=1
                    buffered.pop(pos,None)
                    if route:
                        route.finished+=1
                    try:
                        if lane.expired and task.cancelled():
                            raise asyncio.TimeoutError('分片停滞')
                        data, elapsed = task.result()
                    except (aiohttp.ClientConnectionError, aiohttp.ClientPayloadError, asyncio.TimeoutError) as exc:
                        if route and isinstance(exc,asyncio.TimeoutError):
                            route.timeouts+=1
                        stats['retries']+=1
                        retries[pos] = retries.get(pos,0)+1
                        if retries[pos]>4:
                            raise InvalidDownload('分片重试次数耗尽') from None
                        sample_errors+=1
                        scheduler.retry(pos,end)
                        if route:
                            route.retries+=1
                        delay = max(delay,min(5,0.25*2**retries[pos]))
                        continue
                    scheduler.observe(len(data),elapsed)
                    total += scheduler.commit(out,done,pos,data)
                if ready:
                    out.flush()
                    atomic(state,meta)
                if delay:
                    until = time.monotonic()+delay
                    while time.monotonic()<until and not (cancel and cancel.is_set()):
                        await asyncio.sleep(min(.1,until-time.monotonic()))
                now = time.monotonic()
                if not fixed_cap and scheduler.queue and now-sample_start>=4:
                    rate=(received-sample_bytes)/(now-sample_start)
                    new=controller.update(now-sample_start,rate,sample_errors,sample_finished)
                    if new!=n:
                        stats['adjustments'].append(dict(at=round(now-start,1),before=n,
                            after=new,errors=sample_errors,KiB_s=round(rate/1024,1)))
                        n=new
                    sample_start,sample_bytes=now,received
                    sample_errors=sample_finished=0
                if on_progress and (now-last_ui>=0.5 or total==size):
                    on_progress(total,size,(received-last_bytes)/max(now-last_ui,0.001),len(active),stats['retries'],sum(buffered.values())+sum(scheduler.fragments.values()))
                    last_ui, last_bytes = now, received
                pausing = total<size and ((pause_mb and total-initial>=pause_mb*MiB) or (target.parent/'PAUSE').exists() or (cancel and cancel.is_set()))
                if now-tick>=15 or total==size or pausing:
                    current = received
                    speed=(current-last)/MiB/(now-tick)
                    stats['windows'].append(dict(seconds=now-tick,MiB_s=speed,connections=n,received=current-last))
                    stats.update(seconds=now-start,bytes=total-initial,received=current,route=route.report() if route else {})
                    atomic(report,stats)
                    print(f'{100*total/size:.1f}%  {speed:.2f} MiB/s  n={n}  retries={stats["retries"]}',flush=True)
                    last,tick=current,now
                if pausing:
                    if on_progress:
                        on_progress(total,size,0,0,stats['retries'],0)
                    os.fsync(out.fileno())
                    print('已暂停，进度已保存',flush=True)
                    return False
        finally:
            if ticker:
                ticker.cancel()
                await asyncio.gather(ticker,return_exceptions=True)
            for task in active:
                task.cancel()
            await asyncio.gather(*active, return_exceptions=True)
            if ticker:
                watch.lanes.clear()
                watch.tail=False
                publish()
        out.flush()
        os.fsync(out.fileno())
    return await finalize(target,meta,stats,storage_crc,session,url,headers)


def valid_crc(value):
    text=str(value)
    if text.isascii() and text.isdecimal() and len(text)<=20 and int(text)<2**64:
        return str(int(text))


async def head_crc(session,url,headers,size,tag):
    if not tag or not url:
        return None
    try:
        async with session.head(URL(url,encoded=True),headers=headers,allow_redirects=False,
                                timeout=aiohttp.ClientTimeout(total=8)) as resp:
            if (resp.status==200 and resp.headers.get('ETag')==tag
                    and resp.content_length==size):
                return valid_crc(resp.headers.get('x-oss-hash-crc64ecma'))
    except (aiohttp.ClientError,asyncio.TimeoutError):
        pass
    return None


async def finalize(target,meta,stats,storage_crc=None,session=None,url=None,headers=None):
    # A local recheck never opens a session. Always recompute from saved bytes.
    path=side(target,'.part')
    report=side(target,'.stats.json')
    _,size,tag,md5,part=meta['identity']
    if target.exists() or path.stat().st_size!=size or part<=0:
        raise InvalidDownload('目标已存在或临时文件大小异常')
    storage_crc=valid_crc(storage_crc)
    digest=hashlib.md5(usedforsecurity=False)
    sha=hashlib.sha256()
    crc=0
    with path.open('rb') as src:
        for pos in range(0,size,part):
            data=src.read(part)
            if hashlib.sha256(data).hexdigest()!=meta['done'].get(str(pos)):
                raise InvalidDownload('落盘分片校验失败')
            digest.update(data)
            sha.update(data)
            crc=crc64.xz(data,crc)
    actual=digest.hexdigest()
    md5_ok=bool(md5) and actual==md5.lower()
    if not md5_ok and storage_crc is None and session is not None:
        storage_crc=await head_crc(session,url,headers,size,tag)
    crc_ok=storage_crc==str(crc)
    stats.update(size=size,expected=md5,actual=actual,sha256=sha.hexdigest(),
                 md5_verified=md5_ok,crc64_verified=crc_ok,storage_crc64=storage_crc,
                 local_crc64=str(crc),mismatch=False)
    if not (md5_ok or crc_ok) and (md5 or storage_crc is not None):
        stats.update(mismatch(target,md5,actual,sha.hexdigest()))
        atomic(report,stats)
        raise InvalidDownload('服务端校验未通过（MD5 / CRC64），已保留文件。')
    if crc_ok and md5 and not md5_ok:
        note='CRC64 通过 · MD5 不符'
    elif md5_ok and storage_crc is not None and not crc_ok:
        note='MD5 通过 · CRC64 不符'
    elif not (md5_ok or crc_ok):
        note='仅本地分片校验'
    else:
        note=''
    stats.update(complete=True,verification_note=note)
    path.rename(target)
    try:
        atomic(report,stats)
    except OSError:
        target.rename(path)
        raise
    side(target,'.resume.json').unlink(missing_ok=True)
    print('下载完成 '+note,flush=True)
    return True
