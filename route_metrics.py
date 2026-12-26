"""Anonymous timings for the actual aiohttp transfer path."""
import asyncio
import hashlib
import statistics
import time
from collections import Counter, deque
import aiohttp
from aiohttp.helpers import get_env_proxy_for_url
from yarl import URL


def proxy_mode(url, direct=False):
    if direct:
        return 'disabled'
    try:
        get_env_proxy_for_url(URL(url, encoded=True))
    except LookupError:
        return 'none'
    except Exception:
        return 'unknown'
    return 'proxy'


class Route:
    def __init__(self, live=False):
        self.trace = t = aiohttp.TraceConfig()
        self.times = {name: deque(maxlen=512) if live else [] for name in ('dns', 'connect', 'first_byte')}
        self.peers = Counter()
        self.reused = 0
        self.finished = self.timeouts = self.retries = 0
        self.proxy = 'unknown'

        def watch(name, begin, end):
            async def started(session, ctx, params):
                setattr(ctx, name, time.monotonic())

            async def finished(session, ctx, params):
                self.times[name].append(time.monotonic() - getattr(ctx, name))
            begin.append(started)
            end.append(finished)

        watch('dns', t.on_dns_resolvehost_start, t.on_dns_resolvehost_end)
        watch('connect', t.on_connection_create_start, t.on_connection_create_end)
        t.on_connection_reuseconn.append(self.reuse)
        if not live:
            t.on_request_end.append(self.endpoint)

    def snapshot(self, seconds=0, saved=0):
        return dict(proxy=self.proxy, effective=saved/seconds if seconds>0 else None,
                    saved=saved, attempts=self.finished, timeouts=self.timeouts,
                    retries=self.retries, reused=self.reused,
                    **{k:round(statistics.median(v)*1000,1) if v else None
                       for k,v in self.times.items()})

    async def reuse(self, session, ctx, params):
        self.reused += 1

    async def endpoint(self, session, ctx, params):
        conn = params.response.connection
        if conn and conn.transport:
            peer = conn.transport.get_extra_info('peername')
            if peer:
                self.peers[hashlib.sha256(peer[0].encode()).hexdigest()[:10]] += 1

    def report(self):
        return dict(peers=dict(self.peers), reused=self.reused, **{
            name: dict(count=len(values), median_ms=round(statistics.median(values)*1000, 2),
                       max_ms=round(max(values)*1000, 2))
            for name, values in self.times.items() if values
        })


async def idle_probe():
    """Measure response headers on three fresh connections, without file or account access."""
    url=URL('https://drive.quark.cn/')
    try:
        proxy,auth=get_env_proxy_for_url(url)
    except LookupError:
        proxy=auth=None
    route=Route(live=True)
    route.proxy='proxy' if proxy else 'none'
    elapsed=[]
    codes=[]
    errors=[]
    async with aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(force_close=True,use_dns_cache=False),
            timeout=aiohttp.ClientTimeout(total=4),trace_configs=[route.trace],
            cookie_jar=aiohttp.DummyCookieJar(),trust_env=False) as session:
        for i in range(4):
            if i==3 and not errors:
                break
            start=time.monotonic()
            try:
                async with session.head(url,proxy=proxy,proxy_auth=auth,allow_redirects=False) as response:
                    elapsed.append((time.monotonic()-start)*1000)
                    codes.append(response.status)
            except asyncio.TimeoutError:
                errors.append('超时')
            except (aiohttp.ClientProxyConnectionError,aiohttp.ClientHttpProxyError):
                errors.append('代理连接失败')
            except aiohttp.ClientSSLError:
                errors.append('TLS 握手失败')
            except aiohttp.ClientConnectorDNSError:
                errors.append('域名解析失败')
            except (aiohttp.ClientError,OSError):
                errors.append('连接失败')
    sample=route.snapshot()
    changes=[abs(a-b) for a,b in zip(elapsed,elapsed[1:])]
    return dict(proxy=route.proxy,connect=sample['connect'],codes=codes,errors=errors,
                dns=sample['dns'],retries=int(len(codes)+len(errors)>3),
                jitter=round(statistics.mean(changes),1) if changes else None,
                latency=round(statistics.median(elapsed),1) if elapsed else None)


def handshake(url, direct=False):
    """Separate DNS/TCP/CONNECT/TLS timings. No download URL or cookies sent."""
    import http.client
    import ipaddress
    import socket
    import ssl
    from aiohttp.helpers import get_env_proxy_for_url
    from yarl import URL

    origin = URL(url, encoded=True)
    proxy = None
    if not direct:
        try:
            proxy, auth = get_env_proxy_for_url(origin)
        except LookupError:
            pass
        else:
            if auth or proxy.scheme != 'http':
                return {'skipped': 'unsupported proxy'}
    dest = proxy or origin
    info = dict(via_proxy=bool(proxy))
    try:
        context = ssl.create_default_context()
        context.set_alpn_protocols(['http/1.1'])
        before = time.monotonic()
        addresses = socket.getaddrinfo(dest.raw_host,dest.port,type=socket.SOCK_STREAM)
        info['dns_ms'] = round((time.monotonic()-before)*1000,2)
        info['addresses'] = len({a[4][0] for a in addresses})
        family,kind,proto,_,address = addresses[0]
        ip = ipaddress.ip_address(address[0])
        info.update(loopback=ip.is_loopback,global_address=ip.is_global,
                    peer=hashlib.sha256(address[0].encode()).hexdigest()[:10])
        with socket.socket(family,kind,proto) as conn:
            conn.settimeout(8)
            before = time.monotonic()
            conn.connect(address)
            info['tcp_ms'] = round((time.monotonic()-before)*1000,2)
            if proxy:
                proxy_conn = http.client.HTTPConnection(dest.raw_host,dest.port,timeout=8)
                proxy_conn.set_tunnel(origin.raw_host,origin.port)
                proxy_conn.sock = conn
                before = time.monotonic()
                proxy_conn._tunnel()
                info['tunnel_ms'] = round((time.monotonic()-before)*1000,2)
            before = time.monotonic()
            with context.wrap_socket(conn,server_hostname=origin.raw_host) as tls:
                info['tls_ms'] = round((time.monotonic()-before)*1000,2)
                info['tls'] = tls.version()
    except (OSError,http.client.HTTPException,ValueError) as exc:
        info['error'] = type(exc).__name__
    return info
