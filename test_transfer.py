import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import asyncio
from transfer import PART, transfer, tune, InvalidDownload


class TransferTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name)/'sample.bin'
        self.raw = bytes(range(251))*12537
        self.calls=[]
        self.md5=hashlib.md5(self.raw).hexdigest()

    def fetch(self, session, url, headers, start, end, size, tag=None, progress=None, probe=None):
        if progress is None:
            return self.raw[:1], self.tag
        self.calls.append(start)
        data=self.raw[start:end+1]
        progress(len(data))
        return data, self.tag

    def download(self, pause=0, tag='fixed', md5=None):
        self.tag = tag
        with patch('transfer.read_range',side_effect=self.fetch):
            return transfer('',{},self.target,len(self.raw),'key',md5 or self.md5,1,pause)

    def test_repair_and_resume(self):
        self.assertFalse(self.download(1))
        with self.target.with_suffix('.bin.part').open('r+b') as f:
            f.write(b'bad')
        self.calls.clear()
        self.assertTrue(self.download())
        self.assertIn(0,self.calls)
        self.assertNotIn(PART,self.calls)
        self.assertEqual(self.target.read_bytes(),self.raw)
        with self.assertRaises(InvalidDownload):
            self.download()

    def test_version(self):
        self.download(1)
        with self.assertRaises(InvalidDownload):
            self.download(tag='changed')

    def test_wrong_digest(self):
        with self.assertRaises(InvalidDownload):
            self.download(md5='a'*32)
        self.assertFalse(self.target.exists())

    def test_retry(self):
        original=self.fetch
        tried=[]
        def once(*args,**kwargs):
            if len(args)>6 and not tried:
                tried.append(True)
                raise asyncio.TimeoutError()
            return original(*args,**kwargs)
        self.fetch=once
        self.assertTrue(self.download())
        self.assertEqual(json.loads(self.target.with_suffix('.bin.stats.json').read_text())['retries'],1)

    def test_tune(self):
        self.assertEqual(tune(8,3,2,False,12),10)
        self.assertEqual(tune(8,1,2,False,12),4)
        self.assertEqual(tune(8,3,2,True,12),4)
        self.assertEqual(tune(12,3,2,False,12),12)

    def test_real_http_resume(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import threading
        payload = bytes(range(251)) * 200543
        checksum = hashlib.md5(payload).hexdigest()

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self,*args):
                pass

            def do_GET(self):
                first,last = map(int,self.headers['Range'][6:].split('-'))
                self.send_response(206)
                self.send_header('Content-Range',f'bytes {first}-{last}/{len(payload)}')
                self.send_header('Content-Length',str(last-first+1))
                self.send_header('ETag','"stable"')
                self.end_headers()
                try:
                    self.wfile.write(payload[first:last+1])
                except ConnectionError:
                    pass

        class Server(ThreadingHTTPServer):
            request_queue_size = 32

        with Server(('127.0.0.1',0),Handler) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                url=f'http://127.0.0.1:{server.server_port}'
                args=(url,{},self.target,len(payload),'key',checksum,8)
                self.assertFalse(transfer(*args,pause_mb=8))
                samples=[]
                self.assertTrue(transfer(*args,on_network=samples.append,diagnostics=False))
                self.assertIsNotNone(samples[-1]['connect'])
                self.assertIsNotNone(samples[-1]['first_byte'])
                self.assertGreater(samples[-1]['reused'],0)
                self.assertEqual(self.target.read_bytes(),payload)
                stats=json.loads(self.target.with_suffix('.bin.stats.json').read_text())
                self.assertTrue(stats['md5_verified'])
                self.assertGreaterEqual(stats['resumed'],8*1024**2)
            finally:
                server.shutdown()

    def test_dynamic_resume_and_final_partial(self):
        self.tag = 'fixed'
        with patch('transfer.read_range',side_effect=self.fetch):
            args=('',{},self.target,len(self.raw),'key',self.md5,4)
            self.assertFalse(transfer(*args,pause_mb=1,dynamic=True,fixed_cap=True))
            self.assertTrue(transfer(*args,dynamic=True))
            self.assertEqual(self.target.read_bytes(),self.raw)

    def test_tail_and_retry(self):
        from transfer import Scheduler, UNIT
        q=Scheduler(list(range(0,64*PART,PART)),64*PART,True)
        q.observe(PART,.1)
        self.assertEqual(q.width,4)
        a,b=q.take(8)
        self.assertEqual(b-a,PART)
        q.retry(a,b)
        self.assertEqual(q.width,2)
        q.observe(UNIT,30)
        tail=Scheduler([0,PART],2*PART,True)
        self.assertEqual(tail.take(8),(0,UNIT))
        fixed=Scheduler([0,PART],2*PART,False)
        self.assertEqual(fixed.take(8),(0,PART))

    def test_dynamic_out_of_order(self):
        from io import BytesIO
        from transfer import Scheduler, UNIT
        raw=self.raw[:PART+37]
        q=Scheduler([0,PART],len(raw),True)
        out=BytesIO()
        done={}
        for start in (UNIT,3*UNIT,PART,0,2*UNIT):
            q.commit(out,done,start,raw[start:start+UNIT])
        self.assertEqual(out.getvalue(),raw)
        self.assertEqual(done['0'],hashlib.sha256(raw[:PART]).hexdigest())
        self.assertEqual(done[str(PART)],hashlib.sha256(raw[PART:]).hexdigest())

    def test_adaptive_limit(self):
        from transfer import AdaptiveLimit
        a=AdaptiveLimit(256)
        limits=[a.update(4,rate,0,10) for rate in (32,64,128,256,256)]
        self.assertEqual(limits,[64,128,256,256,256])
        self.assertEqual(a.update(4,256,0,10),256)
        self.assertLess(a.update(4,180,20,100),256)
        self.assertLess(a.update(4,180,0,100),256)
        for cap in (1,8,16,64):
            a=AdaptiveLimit(cap)
            for rate in (10,10,1,1,2,4):
                self.assertTrue(1<=a.update(4,rate,0,20)<=cap)

    def test_plateau_holds_lower_limit(self):
        from transfer import AdaptiveLimit
        a=AdaptiveLimit(128)
        self.assertEqual(a.update(4,1000,0,32),64)
        self.assertEqual(a.update(4,1010,0,64),32)
        for _ in range(4):
            self.assertEqual(a.update(4,1000,0,32),32)

    def test_dynamic_to_fixed_resume(self):
        self.tag='fixed'
        records=[]
        args=('',{},self.target,len(self.raw),'key',self.md5,8)
        with patch('transfer.read_range',side_effect=self.fetch):
            self.assertFalse(transfer(*args,dynamic=True,pause_mb=1,on_network=records.append))
            self.assertTrue(records[-1]['adaptive'])
            self.assertLessEqual(records[-1]['limit'],8)
            self.assertTrue(transfer(*args,fixed_cap=True))
        self.assertEqual(self.target.read_bytes(),self.raw)
