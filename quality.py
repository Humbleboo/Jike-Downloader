"""Bounded in-memory throughput tests. Never save URLs, cookies, or payloads."""
import asyncio
import statistics
import time
from urllib.parse import urlsplit
import aiohttp
import requests
from cloud_library import BASE, PARAMS, STORE, check, identity, session, unseal, pages
from route_metrics import Route, proxy_mode, idle_probe, handshake
from transfer import open_session, read_range
from bench import InvalidDownload

LEVELS=(1,8,32,64,128,256,256,128,64,32,8,1)
WIDTH=128*1024
MIN_SIZE=64*1024**2


class ProbeError(Exception):
    pass


def eligible(row):
    return row.get('fid') and not row.get('dir') and int(row.get('size') or 0)>=MIN_SIZE


def source(chosen=None):
    owner=identity()
    if not owner:
        raise ProbeError('请先登录夸克网盘。')
    if chosen:
        if owner!=chosen[0]:
            raise ProbeError('账号已变化，请重新选择文件。')
        row=chosen[1]
    else:
        candidates=[]
        for p in (STORE.parent/'index').glob('*.bin'):
            try:
                data=unseal(p.read_bytes())
                if data['owner']==owner:
                    candidates.extend(r for r in data['rows'] if eligible(r))
            except (OSError,KeyError,ValueError):
                continue
        row=max(candidates,key=lambda r:int(r['size']),default=None)
    with session() as c:
        if not row:
            row=next((r for r in next(pages(c,'0'),[]) if eligible(r)),None)
        if not row or not eligible(row):
            raise ProbeError('请先在网盘中选中一个 ≥64 MiB 的文件。')
        if identity()!=owner:
            raise ProbeError('登录状态已变化，请重试。')
        from drive import DOWNLOAD_AGENT
        c.headers['User-Agent']=DOWNLOAD_AGENT
        data=check(c.post(BASE+'download',params=PARAMS,json={'fids':[row['fid']]},
                          timeout=(5,10),allow_redirects=False))['data'][0]
        url=data['download_url']
        u=urlsplit(url)
        if u.scheme!='https' or not (u.hostname or '').endswith('.quark.cn') or u.username or u.password:
            raise ProbeError('无法确认测速地址，已停止。')
        if data.get('fid')!=row['fid'] or int(data['size'])!=int(row['size']):
            raise ProbeError('文件已变化，请刷新网盘。')
        req=c.prepare_request(requests.Request('GET',url))
        headers={k:v for k,v in req.headers.items() if k.lower() in ('cookie','user-agent','referer')}
        return url,headers,int(data['size'])


async def measure(url,headers,size,progress=lambda s:None,levels=LEVELS,width=WIDTH):
    if max(levels)*width>size:
        raise ProbeError('测速文件太小。')
    route=Route(live=True)
    result=dict(size=size,proxy=proxy_mode(url),rounds=[],width=width)
    offset=0
    async with open_session(max(levels),False,route) as client:
        _,tag=await read_range(client,url,headers,size-1,size-1,size)
        for i,n in enumerate(levels):
            if offset+n*width>size:
                offset=0
            progress(f'深度测速 · 第 {i+1}/{len(levels)} 轮 · {n} 路并发')
            timings=[]
            counts=[]
            async def read(pos):
                t=time.monotonic()
                def first(chunk):
                    if not counts_for_request:
                        timings.append(1000*(time.monotonic()-t))
                    counts_for_request.append(chunk)
                counts_for_request=[]
                try:
                    await read_range(client,url,headers,pos,pos+width-1,size,tag,first)
                    return 'ok'
                except asyncio.TimeoutError:
                    return 'timeout'
                except (aiohttp.ClientError,InvalidDownload):
                    return 'error'
                finally:
                    counts.append(sum(counts_for_request))
            start=time.monotonic()
            outcomes=await asyncio.gather(*(read(offset+j*width) for j in range(n)))
            elapsed=time.monotonic()-start
            offset+=n*width
            good=outcomes.count('ok')
            result['rounds'].append(dict(n=n,seconds=round(elapsed,4),ok=good,
                timeouts=outcomes.count('timeout'),received=sum(counts),
                first_ms=round(statistics.median(timings),1) if timings else None,
                kib_s=round(good*width/1024/elapsed,2)))
            if good<n*.9:
                break
    return result


async def run(deep=False,chosen=None,progress=lambda s:None):
    progress('快速检测 · 夸克入口')
    result=await idle_probe()
    try:
        timing=await asyncio.to_thread(handshake,'https://drive.quark.cn/')
        result['handshake']={k:v for k,v in timing.items() if k.endswith('_ms')}
    except Exception:
        result['handshake']={}
    if deep:
        progress('正在获取测速文件信息…')
        try:
            info=await asyncio.to_thread(source,chosen)
            result['deep']=await asyncio.wait_for(measure(*info,progress),300)
        except ProbeError as exc:
            result['error']=str(exc)
        except Exception:
            result['error']='深度测速未完成，请检查登录、网络或重新选择文件。'
    return result

def recommend(rows):
    """Prefer the lowest available cap within 5% of the best repeatable speed."""
    scores={}
    for cap in (8,16,32,64,128,256):
        group=[r for r in rows if r['n']==cap]
        if len(group)>=2 and all(r['ok']/cap>=.98 for r in group):
            scores[cap]=min(r['kib_s'] for r in group)
    if not scores or not max(scores.values()):
        return None
    return min(k for k,v in scores.items() if v>=.95*max(scores.values()))


def report(data):
    def ms(value):
        return '—' if value is None else f'{value:.1f} ms'
    def proxy(mode):
        return {'proxy':'显式代理','none':'未匹配显式代理'}.get(mode,'未知')
    codes=data['codes']
    errors=data['errors']
    n=len(codes)+len(errors)
    lines=[f"夸克入口 · {proxy(data['proxy'])} · 收到响应 {len(codes)}/{n}",
           f"建连 {ms(data['connect'])}    响应 {ms(data['latency'])}    抖动 {ms(data.get('jitter'))}",
           f"超时 {errors.count('超时')/max(n,1):.1%}    补测 {data.get('retries',0)}/{n}    "+'、'.join(sorted(set(errors)))]
    hs=data.get('handshake',{})
    if hs:
        lines.append(f"DNS {ms(hs.get('dns_ms'))}    TCP {ms(hs.get('tcp_ms'))}    TLS {ms(hs.get('tls_ms'))}")
        if hs.get('tunnel_ms') is not None:
            lines.append(f"代理隧道建立 {ms(hs['tunnel_ms'])}（DNS、TCP 测至代理）")
    if codes:
        lines.append('响应状态  '+', '.join(map(str,codes)))
    if 404 in codes:
        lines.append('服务器可达，根路径没有页面（404）。')
    if errors or not codes:
        lines.append('入口存在失败请求，建议检查代理和网络连接。')
    elif any(c>=500 for c in codes):
        lines.append('入口响应了服务器错误，请稍后复测。')
    else:
        lines.append('入口均有响应，不能据此推算下载带宽。')
    if data.get('error'):
        lines.append(data['error'])
    if data.get('jitter') is not None and data['jitter']>100:
        lines.append('入口响应时间波动较大，样本少，建议复测。')
    if 'deep' in data:
        quick=lines
        lines=[]
        d=data['deep']
        rows=d['rounds']
        attempts=sum(r['n'] for r in rows)
        ok=sum(r['ok'] for r in rows)
        total=sum(r['received'] for r in rows)
        lines.extend([f"文件分片 · {proxy(d['proxy'])} · 读取 {total/2**20:.2f} MiB",
                      f"成功 {ok}/{attempts}    超时 {sum(r['timeouts'] for r in rows)} 次    不重试"])
        for r in rows:
            lines.append(f"{r['n']:>2} 路    {r['kib_s']:.1f} KiB/s    首字节 {ms(r['first_ms'])}")
        mean={k:statistics.mean(r['kib_s'] for r in rows if r['n']==k) for k in sorted({r['n'] for r in rows})}
        best=max(mean,key=mean.get)
        samples=lines
        lines=['测速结论']
        cap=recommend(rows)
        if cap:
            lines.append(f'推荐 {cap} 路 · 两轮平均 {mean[cap]/1024:.2f} MiB/s')
            lines.append('每轮成功率至少 98%，按较慢一轮比较，速度相差 5% 以内优先较低并发。')
        else:
            lines.append('稳定样本不足，暂不推荐并发值。')
        if attempts!=ok:
            lines.append('有分片请求失败，吞吐量受失败影响。建议检查线路后复测。')
        if ok and mean.get(1) and len(mean)>1:
            ratio=mean[best]/mean[1]
            lines.append(f'本次最快为 {best} 路，平均 {mean[best]:.1f} KiB/s，单路的 {ratio:.1f} 倍。')
            if ratio>=best*.65 and best>1 and ok==attempts:
                lines.append('吞吐量随并发明显增长，单路传输是主要限制。')
            elif best<max(mean) or ratio<2:
                lines.append('增加并发的收益有限，可能受共享带宽或排队影响。')
            else:
                lines.append('并发有收益，但单位连接的吞吐量有所下降。')
        high=max(mean)
        low=high//2
        if mean.get(low) and ok==attempts:
            factor=mean[high]/mean[low]
            lines.append(f"{low} → {high} 路，吞吐量变为 {factor:.2f} 倍，每路约 {mean[low]/low:.1f} → {mean[high]/high:.1f} KiB/s。")
            if 1.7<=factor<=2.3:
                lines.append('高并发下每路速率接近，符合单连接受限的特征。')
        lines.append('建议仅适用于本次线路和已测档位，未自动改动设置。')
        lines+=['']+samples+['']+quick
    return '\n'.join(lines)
