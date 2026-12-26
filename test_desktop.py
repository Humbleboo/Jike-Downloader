import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop import QApplication, Window, STYLE, local_tasks
from transfer import PART


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle('Fusion')
        cls.app.setStyleSheet(STYLE)

    def test_resume_view(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            path = Path(tmp)
            data = dict(identity=['x',4*PART,'etag','',PART],done={'0':'hash'})
            (path/'1234567890-example.bin.resume.json').write_text(json.dumps(data))
            self.assertEqual(local_tasks(path)[0]['saved'],PART)
            w = Window()
            w.folder = path
            w.show_local()
            self.assertTrue(w.go.isEnabled())
            self.assertEqual(w.bar.value(),2500)
            w.search.setText('nothing')
            self.assertFalse(w.go.isEnabled())
            w.search.clear()
            w.local = False
            w.display([dict(file_name='资料',dir=True),dict(file_name='example.zip',size=1234)])
            w.table.selectRow(0)
            self.assertEqual(w.go.text(),'打开文件夹')
            w.table.selectRow(1)
            self.assertEqual(w.go.text(),'开始下载')
            w.close()

    def test_receiving_before_first_checkpoint(self):
        w=Window()
        w.local=True
        size=3000*1024**2
        w.display([dict(file_name='demo.bin',saved=0,size=size)])
        w.progress((0,size,524288,8,0,524288))
        self.assertGreater(w.bar.value(),0)
        self.assertNotEqual(w.table.item(0,2).text(),"0.0%")
        self.assertIn('512.0 KiB',w.info.text())
        w.close()

    def test_pause_feedback_during_download(self):
        from desktop import Worker
        w=Window()
        w.worker=Worker('download',{},w.folder,8)
        w.request_pause()
        w.progress((0,5000000,1024,5,0,1024))
        self.assertIn('保存',w.status.text())
        w.worker=None
        w.close()

    def test_empty_view_and_long_filename(self):
        w=Window()
        w.resize(930,620)
        w.display([])
        self.assertFalse(w.empty.isHidden())
        self.assertFalse(w.add.isHidden())
        self.assertTrue(w.card.isHidden())
        w.display([dict(file_name='长文件名'*80+'.zip',saved=0,size=6*PART)])
        self.assertLess(len(w.now.text()),len(w.rows[0]['file_name']))
        w.close()

    def test_keeps_selected_task_after_pause(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
            w=Window()
            w.folder=Path(tmp)
            for key in ['x','y']:
                state=dict(identity=[key,4*PART,None,'',PART],done={'0':'test'})
                (w.folder/(key*10+'-sample.bin.resume.json')).write_text(json.dumps(state))
            w.show_local('y')
            self.assertEqual(w.rows[w.table.currentRow()]['key'],'y')
            w.close()
