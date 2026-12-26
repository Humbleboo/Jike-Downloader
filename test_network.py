import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from desktop import Window,Worker
from transfer import PART,transfer
from route_metrics import proxy_mode


class DiagnosticsTests(unittest.TestCase):
    def test_idle_check_without_download(self):
        app=QApplication.instance() or QApplication([])
        w=Window()
        self.addCleanup(w.close)
        panel=w.network_panel
        panel.present()
        self.assertTrue(panel.details.isHidden())
        result=dict(proxy='proxy',connect=13,latency=35,codes=[404,404],errors=['超时'])
        with patch('network_ui.run',return_value=result) as probe:
            panel.check.click()
            for _ in range(60):
                if panel.check.isEnabled():
                    break
                QTest.qWait(20)
            probe.assert_awaited_once()
        self.assertIn('2/3',panel.check_state.text())
        self.assertIn('服务器可达',panel.result.toPlainText())
        self.assertIn('超时',panel.result.toPlainText())
        self.assertIsNone(w.worker)
        panel.begin()
        self.assertTrue(panel.details.isVisible())
        panel.finish('已暂停')
        panel.show_probe(None)
        self.assertIn('已暂停',panel.state.text())
        self.assertTrue(panel.check.isEnabled())

    def test_proxy(self):
        with patch('route_metrics.get_env_proxy_for_url') as get:
            self.assertEqual(proxy_mode('https://example.org',True),'disabled')
            get.assert_not_called()
            self.assertEqual(proxy_mode('https://example.org'),'proxy')
            get.side_effect=LookupError()
            self.assertEqual(proxy_mode('https://example.org'),'none')

    def test_metrics(self):
        samples=[]
        def read(session,url,headers,start,end,size,tag=None,progress=None,probe=None):
            if progress:
                progress(32)
                if not failed:
                    failed.append(1)
                    raise asyncio.TimeoutError()
            return bytes(end-start+1),'etag'
        failed=[]
        with tempfile.TemporaryDirectory() as folder,patch('transfer.read_range',side_effect=read):
            path=Path(folder)/'test'
            transfer('',{},path,2*PART,'test',cap=1,pause_mb=.5,direct=True,on_network=samples.append)
            last=samples[-1]
            self.assertEqual((last['attempts'],last['timeouts'],last['retries']),(2,1,1))
            self.assertEqual(last['saved'],PART)
            self.assertEqual(last['proxy'],'disabled')
            transfer('',{},path,2*PART,'test',cap=1,direct=True,on_network=samples.append)
            self.assertEqual(samples[-1]['saved'],PART)
            self.assertGreater(samples[-1]['effective'],0)

    def test_display(self):
        app=QApplication.instance() or QApplication([])
        w=Window()
        w.resize(930,620)
        w.show()
        panel=w.network_panel
        w.network_button.click()
        self.assertTrue(panel.isVisible())
        job=Worker('download',{},w.folder,8)
        job.network.connect(panel.sample)
        job.network.emit(dict(proxy='proxy',attempts=50,timeouts=1,retries=2,connect=160.2,
                              first_byte=280.4,saved=22020096,effective=2202009,reused=36))
        QTest.qWait(120)
        self.assertIn('2.0%',panel.values['timeouts'].text())
        self.assertEqual(panel.values['effective'].text(),'2.1 MiB/s')
        self.assertLessEqual(w.height(),620)
        panel.finish('已暂停')
        self.assertIn('已暂停',panel.state.text())
        panel.begin()
        self.assertEqual(panel.values['effective'].text(),'—')
        w.close()

    def test_deep_probe(self):
        from quality import measure,report,LEVELS,WIDTH
        calls=[]
        async def read(client,url,headers,start,end,size,tag=None,progress=None):
            if progress:
                calls.append((start,end))
                progress(end-start+1)
            return b'', 'v1'
        with patch('quality.read_range',side_effect=read):
            d=asyncio.run(measure('https://example.org',{},2**30))
        self.assertEqual(len(calls),sum(LEVELS))
        self.assertEqual(calls[-1][1]+1,sum(LEVELS)*WIDTH)
        self.assertEqual(sum(r['received'] for r in d['rounds']),sum(LEVELS)*WIDTH)
        self.assertNotIn('example.org',str(d))
        text=report(dict(proxy='none',codes=[404]*3,errors=[],connect=10,latency=15,deep=d))
        self.assertIn('978/978',text)
        self.assertIn('测速结论',text)

    def test_deep_stops_after_errors(self):
        from quality import measure
        async def fail(client,url,headers,start,end,size,tag=None,progress=None):
            if progress:
                raise asyncio.TimeoutError()
            return b'', 'v1'
        with patch('quality.read_range',side_effect=fail):
            d=asyncio.run(measure('https://example.org',{},2**30))
        self.assertEqual(len(d['rounds']),1)
        self.assertEqual(d['rounds'][0]['timeouts'],1)


    def test_cap_recommendation(self):
        from quality import recommend
        rows=[dict(n=n,ok=n,kib_s=rate) for n,rate in [(128,100),(128,101),(256,104),(256,108)]]
        self.assertEqual(recommend(rows),128)
        rows[2]['kib_s']=210
        self.assertEqual(recommend(rows),256)
        rows[2]['ok']=240
        self.assertEqual(recommend(rows),128)
        self.assertIsNone(recommend(rows[:1]))

    def test_account_profile(self):
        from PySide6.QtGui import QImage
        app=QApplication.instance() or QApplication([])
        w=Window()
        self.addCleanup(w.close)
        img=QImage(80,80,QImage.Format.Format_RGB32)
        img.fill(0xff124aba)
        w.media.owner='current'
        w.media.done(('profile','current'),('昵称测试'*20,img))
        self.assertIn('…',w.profile_title.text())
        pix=w.avatar.pixmap()
        self.assertAlmostEqual(pix.deviceIndependentSize().width(),40,delta=1)
        self.assertEqual(pix.toImage().pixelColor(pix.rect().center()).name(),'#124aba')
        w.media.done(('profile','old'),('stale',img))
        self.assertNotEqual(w.profile_title.text(),'stale')
        w.media.account(None)
        self.assertEqual(w.profile_title.text(),'夸克账号')
        self.assertFalse(w.profile_title.toolTip())
