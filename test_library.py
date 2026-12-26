import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import QTimer
from desktop import Window,Worker,STYLE,APP
from cloud_library import mutate,identity,snapshot,remember,pages
import library_tasks as tasks


class LibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(STYLE)

    def setUp(self):
        d=tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)
        self.w=Window()
        self.w.folder=self.path
        self.w.local=False
        self.w.owner='test'
        self.files=[dict(fid=str(i),file_name='Demo'+str(i),size=101+i) for i in range(3)]
        self.w.display(self.files)
        self.addCleanup(self.w.close)

    def test_multi_search(self):
        self.assertEqual(APP,'即刻')
        self.w.toggle_all()
        self.assertEqual(len(self.w.selected()),3)
        self.w.search.setText('Demo1')
        self.assertEqual(self.w.selected(),[self.files[1]])
        self.w.toggle_all()
        self.assertEqual(self.w.selected(),[])

    def test_refresh_keeps_selection(self):
        self.w.toggle_all()
        self.w.replace_rows(self.files[::-1])
        self.assertEqual(len(self.w.selected()),3)

    def test_delete_cancel(self):
        self.w.toggle_all()
        def cancel():
            dlg=QApplication.activeModalWidget()
            dlg.reject()
        QTimer.singleShot(50,cancel)
        with patch.object(self.w,'load_folder') as send:
            self.w.remove_rows()
            send.assert_not_called()

    def test_cloud_commands_simulated(self):
        client=MagicMock()
        client.post.return_value.status_code=200
        client.post.return_value.json.return_value={'code':0,'status':200}
        mutate(client,'delete',self.files)
        self.assertEqual(client.post.call_args.kwargs['json']['filelist'],['0','1','2'])
        mutate(client,'mkdir',[],name='New',folder='2')
        self.assertEqual(client.post.call_args.kwargs['json']['pdir_fid'],'2')
        mutate(client,'rename',self.files[:1],'Doc')
        self.assertEqual(client.post.call_args.kwargs['json'],dict(fid='0',file_name='Doc'))

    def test_queue_isolated(self):
        tasks.enqueue(self.path,'A',self.files)
        tasks.enqueue(self.path,'B',self.files[:1])
        tasks.enqueue(self.path,'A',self.files)
        self.assertEqual(len(tasks.queued(self.path,'B')),1)
        a=tasks.queued(self.path,'A')
        self.assertEqual(len(a),3)
        self.assertNotIn(b'Demo',tasks.queue_path(self.path,'A').read_bytes())
        tasks.drop(self.path,'A',{a[1]['key']})
        self.assertEqual(len(tasks.queued(self.path,'A')),2)

    def test_download_queue(self):
        self.w.toggle_all()
        with patch('desktop.identity',return_value='test'), patch('desktop.STORE') as store, patch.object(self.w,'launch') as start:
            store.exists.return_value=True
            self.w.start()
            self.assertEqual(len(self.w.batch),2)
            self.assertEqual(start.call_args.args[1]['fid'],'0')
            self.w.next_file()
            self.assertEqual(start.call_args.args[1]['fid'],'1')

    def test_history(self):
        p=self.path/'abcdef1234-demo.txt'
        p.write_text('mock')
        stats=self.path/(p.name+'.stats.json')
        stats.write_text(json.dumps(dict(complete=True)))
        self.w.show_done()
        self.assertTrue(self.w.history)
        self.assertEqual(len(self.w.rows),1)
        with patch('library_tasks.recycle') as mock:
            tasks.remove_local(self.path,self.w.rows,True,False,None)
            mock.assert_called_once_with(stats)
        self.assertTrue(p.exists())

    def test_cache(self):
        with patch('cloud_library.STORE',self.path/'session.bin'),patch('cloud_library.identity',return_value='test'):
            remember('0','test',self.files)
            self.assertEqual(snapshot('0','test')['rows'],self.files)
            self.assertIsNone(snapshot('0','other'))

    def test_pages_no_duplicate(self):
        client=MagicMock()
        response=client.get.return_value
        response.status_code=200
        response.json.side_effect=[{'data':{'list':self.files},'metadata':{'_total':101}},
                                   {'data':{'list':self.files[:1]},'metadata':{'_total':101}}]
        self.assertEqual([i for page in pages(client,'0') for i in page],self.files)

    def test_download_can_view_history(self):
        self.w.worker=Worker('download',dict(key='z'),self.path,8)
        try:
            self.w.show_done()
            self.w.progress((0,5000,10,5,0,1024))
            self.assertTrue(self.w.history)
            self.assertTrue(self.w.saved.isEnabled())
            self.w.show_local()
        finally:
            self.w.worker=None

    def test_recycle_variants(self):
        sample=self.path/'sample.tmp'
        sample.write_text('test')
        with patch('library_tasks.QFile.moveToTrash',return_value=True):
            tasks.recycle(sample)
        with patch('library_tasks.QFile.moveToTrash',return_value=False):
            with self.assertRaises(OSError):
                tasks.recycle(sample)

    def test_selected_delete_confirmation(self):
        self.w.toggle_all()
        self.w.owner='test'
        def approve_fake():
            dlg=QApplication.activeModalWidget()
            for b in dlg.buttons():
                if dlg.buttonRole(b)==QMessageBox.ButtonRole.DestructiveRole:
                    b.click()
                    break
        with patch('desktop.identity',return_value='test'),patch.object(self.w,'load_folder') as mock:
            QTimer.singleShot(80,approve_fake)
            self.w.remove_rows()
            self.assertEqual(mock.call_args.args[1],('delete',self.files,None))

    def test_click_rows_without_modifiers(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt,QPoint
        w=self.w
        w.show()
        self.app.processEvents()
        w.multi.click()
        self.assertTrue(w.table.picking)
        self.assertTrue(w.all_btn.isVisible())
        def click(row,x):
            y=w.table.visualItemRect(w.table.item(row,0)).center().y()
            QTest.mouseClick(w.table.viewport(),Qt.MouseButton.LeftButton,pos=QPoint(x,y))
        click(0,18)
        click(1,109)
        self.assertEqual(w.selected(),self.files[:2])
        self.assertEqual(w.go.text(),'批量下载')
        click(0,18)
        self.assertEqual(w.selected(),self.files[1:2])
        w.all_btn.click()
        self.assertEqual(w.selected(),self.files)
        w.multi.click()
        self.assertFalse(w.table.picking)
        self.assertEqual(w.selected(),[])

    def test_multiselect_refresh_and_search(self):
        w=self.w
        w.multi.click()
        w.search.setText('Demo1')
        w.all_btn.click()
        self.assertEqual(w.selected(),self.files[1:2])
        w.replace_rows(self.files[::-1])
        self.assertTrue(w.table.picking)
        self.assertEqual(w.selected(),self.files[1:2])
        w.exit_multi()
        self.assertFalse(w.table.picking)
        self.assertFalse(w.remove.isEnabled())
