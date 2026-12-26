import asyncio
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from lane_monitor import LaneMonitor
from transfer import transfer,PART


class LaneTests(unittest.TestCase):
    def test_stalled_tail_recovers_without_ui(self):
        raw=bytes(range(256))*4096
        attempts=[]
        async def fetch(client,url,headers,start,end,size,tag=None,progress=None,probe=None):
            if progress:
                attempts.append(start)
                if start==PART and attempts.count(PART)==1:
                    progress(64)
                    await asyncio.sleep(4)
                progress(end-start+1)
            return raw[start:end+1],'etag'
        with tempfile.TemporaryDirectory() as tmp,patch('transfer.read_range',side_effect=fetch),patch.object(LaneMonitor,'tail_timeout',.2):
            target=Path(tmp)/'file.bin'
            self.assertTrue(transfer('',{},target,len(raw),'key',hashlib.md5(raw).hexdigest(),cap=2,diagnostics=False))
            self.assertEqual(target.read_bytes(),raw)
            stats=json.loads(Path(str(target)+'.stats.json').read_text())
            self.assertEqual(stats['stall_resets'],1)
            self.assertEqual(stats['retries'],1)
            self.assertEqual(attempts.count(0),1)
            self.assertEqual(attempts.count(PART),2)

    def test_monitor_is_selective(self):
        m=LaneMonitor(4)
        tasks=[Mock() for _ in range(4)]
        for t in tasks:
            t.done.return_value=False
        lanes=[m.assign(i*PART,(i+1)*PART,0) for i in range(4)]
        active=dict(zip(tasks,lanes))
        now=lanes[-1].birth+22
        m.inspect(active,False,now)
        self.assertEqual(m.rescues,0)
        for lane in lanes[1:]:
            lane.count=4096
            lane.last=now+1
        m.inspect(active,False,now+1)
        tasks[0].cancel.assert_called_once()
        for t in tasks[1:]:
            t.cancel.assert_not_called()
        self.assertEqual(m.rescues,1)
        lanes[0].attempt=1
        m.inspect(active,True,now+5)
        self.assertEqual(m.rescues,1)
        self.assertEqual(m.snapshot(now+5)['lanes'][0]['state'],'stalled')

    def test_slow_progress_does_not_reset(self):
        m=LaneMonitor(4)
        lanes=[m.assign(i*PART,(i+1)*PART,0) for i in range(4)]
        active={Mock():l for l in lanes}
        now=lanes[-1].birth
        for t in active:
            t.done.return_value=False
        for tick in range(1,20):
            for i,l in enumerate(lanes):
                l.count+=1 if i==0 else 2048
                l.last=now+tick
            m.inspect(active,True,now+tick)
        self.assertEqual(m.snapshot(now+19)['lanes'][0]['state'],'slow')
        self.assertEqual(m.rescues,0)

    def test_view(self):
        from desktop import QApplication,Window
        from PySide6.QtTest import QTest
        app=QApplication.instance() or QApplication([])
        w=Window()
        self.addCleanup(w.close)
        p=w.lanes
        p.present()
        p.begin(8)
        data=dict(lanes=[dict(slot=0,state='ok',rate=1234,received=4096,size=PART,
                             idle=.5,retry=0,start=0)],limit=4,cap=8,tail=False,retries=0,rescues=0)
        p.sample(data)
        QTest.qWait(80)
        self.assertIn('正常 1',p.counts['ok'].text())
        from PySide6.QtWidgets import QToolTip
        p.grid.hover=0
        p.grid.detail()
        self.assertIn('4.0 / 512 KiB',QToolTip.text())
        p.grid.hover=-1
        QToolTip.hideText()
        p.close()
        p.sample(dict(data,lanes=[],rescues=1,retries=1))
        self.assertFalse(p.isVisible())
        p.present()
        self.assertIn('重调度 1',p.recovery.text())
        p.finish('已暂停')
        self.assertIn('峰值 1',p.summary.text())

    def test_http_stall_default_threshold(self):
        from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
        from threading import Thread,Event
        raw=bytes(range(251))*3000
        seen=[]
        samples=[]
        stop=Event()
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*_):
                pass
            def do_GET(self):
                first,last=map(int,self.headers['Range'][6:].split('-'))
                seen.append(first)
                self.send_response(206)
                self.send_header('Content-Length',str(last-first+1))
                self.send_header('Content-Range',f'bytes {first}-{last}/{len(raw)}')
                self.send_header('ETag','"demo"')
                self.end_headers()
                if first==PART and seen.count(PART)==1:
                    self.wfile.write(raw[first:first+1024])
                    self.wfile.flush()
                    stop.wait(10)
                    return
                self.wfile.write(raw[first:last+1])
        with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server,tempfile.TemporaryDirectory() as folder:
            Thread(target=server.serve_forever,daemon=True).start()
            target=Path(folder)/'test.bin'
            try:
                transfer(f'http://127.0.0.1:{server.server_port}',{},target,len(raw),'local',
                         cap=2,direct=True,on_network=samples.append,diagnostics=False)
            finally:
                stop.set()
                server.shutdown()
            self.assertEqual(target.read_bytes(),raw)
            self.assertTrue(any(s.get('tail') and any(l['state']=='stalled' for l in s['lanes']) for s in samples))
            self.assertEqual(samples[-1]['rescues'],1)
            self.assertEqual(samples[-1]['lanes'],[])
            self.assertEqual(seen.count(PART),2)
