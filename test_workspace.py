import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from PySide6.QtCore import Qt,QSettings,QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from desktop import Window
from media_ui import frame,cloud_image


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        d=tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)
        opts=QSettings(str(self.path/'test.ini'),QSettings.Format.IniFormat)
        opts.setValue('folder',d.name)
        with patch('desktop.QSettings',return_value=opts):
            self.w=Window()
        self.w.local=False
        self.w.display([dict(fid=str(i),file_name='Item'+str(i),size=i) for i in range(10)])
        self.w.resize(930,620)
        self.w.show()
        self.addCleanup(self.w.close)
        self.w.set_view(1)
        QTest.qWait(200)

    def click(self,i):
        v=self.w.tiles
        QTest.mouseClick(v.viewport(),Qt.MouseButton.LeftButton,pos=v.visualRect(v.model().index(i,0)).center())

    def test_views(self):
        w=self.w
        self.assertGreater(w.tiles.visualRect(w.tiles.model().index(1,0)).height(),120)
        self.click(1)
        self.assertEqual(w.selected(),w.rows[1:2])
        w.multi.click()
        self.click(1)
        self.click(3)
        self.assertEqual(w.selected(),[w.rows[1],w.rows[3]])
        w.set_view(0)
        self.assertEqual(len(w.selected()),2)
        w.search.setText('Item3')
        w.set_view(1)
        self.assertEqual(w.selected(),w.rows[3:4])
        w.toggle_all()
        self.assertFalse(w.selected())
        w.toggle_all()
        self.assertEqual(w.selected(),w.rows[3:4])
        w.exit_multi()
        self.assertFalse(w.selected())

    def test_preview(self):
        w=self.w
        target=self.path/'test.png'
        img=QImage(512,256,QImage.Format.Format_RGB32)
        img.fill(Qt.GlobalColor.red)
        img.save(str(target))
        row=dict(file_name=target.name,target=target,finished=1,size=400)
        self.assertEqual(frame(row,False).width(),256)
        w.local=w.history=True
        w.display([row])
        for _ in range(20):
            if w.media.loaded:break
            QTest.qWait(50)
        self.assertIn(0,w.media.loaded,(w.media.pending,w.media.pool.activeThreadCount(),w.tiles.isVisible(),w.tiles.visualRect(w.tiles.model().index(0,0)),w.thumbs))
        self.click(0)
        seen=[]
        def close():
            if w.media.sheet:
                seen.append(bool(w.media.sheet.picture.pixmap()))
                w.media.sheet.reject()
        QTimer.singleShot(350,close)
        QTest.keyClick(w.tiles,Qt.Key.Key_Space)
        self.assertEqual(seen,[True])

    def test_theme_and_quota(self):
        w=self.w
        w.theme=2
        w.apply_theme()
        self.assertTrue(self.app.property('night'))
        w.show_quota((50,200))
        self.assertEqual(w.quota_bar.value(),25)
        w.theme=1
        w.apply_theme()
        self.assertFalse(self.app.property('night'))
        with patch('media_ui.session') as api:
            self.assertIsNone(cloud_image('https://drive.quark.cn.example.org/path'))
            api.assert_not_called()


    def test_local_movie(self):
        import cv2
        import numpy as np
        target=self.path/'sample.avi'
        movie=cv2.VideoWriter(str(target),cv2.VideoWriter_fourcc(*'MJPG'),10,(160,90))
        self.assertTrue(movie.isOpened())
        for n in range(20):
            movie.write(np.full((90,160,3),100+n,dtype=np.uint8))
        movie.release()
        row=dict(file_name=target.name,target=target,finished=1,size=target.stat().st_size)
        self.assertFalse(frame(row,False).isNull())
        w=self.w
        w.local=w.history=True
        w.display([row])
        QTest.qWait(220)
        self.click(0)
        positions=[]
        def close():
            from PySide6.QtMultimedia import QMediaPlayer
            dlg=w.media.sheet
            if dlg:
                positions.append(dlg.findChild(QMediaPlayer).position())
                QTest.keyClick(dlg,Qt.Key.Key_Space)
                if dlg.isVisible():
                    dlg.reject()
        QTimer.singleShot(1100,close)
        w.media.preview()
        self.assertGreater(positions[0],0)
        QTest.qWait(180)
        target.rename(target.with_suffix('.closed'))
