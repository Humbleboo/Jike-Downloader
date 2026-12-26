"""Render the real window with synthetic data only, without network access."""
import sys
from desktop import *
from pathlib import Path
app=QApplication([])
app.setStyle('Fusion')
app.setStyleSheet(STYLE)
from unittest.mock import patch
from tempfile import TemporaryDirectory
from PySide6.QtTest import QTest
temp=TemporaryDirectory()
options=QSettings(str(Path(temp.name)/'demo.ini'),QSettings.Format.IniFormat)
options.setValue('folder',temp.name)
options.setValue('appearance',1)
with patch('desktop.QSettings',return_value=options):
    w=Window()
w.motion=False
w.show_quota((347*2**30,2**40))
w.folder=Path('D:/Downloads')
items=[('海岸线 · 旅行影像 4K.mp4',2.88,.36),('设计素材合集.zip',1.24,.55),('钢琴曲选集.flac',.12,.88),('摄影笔记.pdf',.04,.17)]
rows=[dict(file_name=name,size=int(size*1024**3),saved=int(size*1024**3*pc)) for name,size,pc in items]
w.display(rows)
w.session.setText('●  已保存登录状态')
w.worker=Worker('download',w.rows[0],w.folder,256)
w.controls()
w.graph.show()
w.graph.samples=[1e5*i for i in [1,4,3,7,8,6,9,8,14,19,12,13,17,21,22,18,16,21,20,25,23,18,24,26,24,20,23,22,19,24,28,25,26,23,20,23,28,27,25]]
w.progress((rows[0]['saved'],rows[0]['size'],2450000,238,2,13*1024**2))
w.grab().save('preview-'+sys.argv[1]+'.png')
w.theme=2
w.apply_theme()
w.grab().save('transfer-dark-'+sys.argv[1]+'.png')
w.theme=1
w.apply_theme()
w.worker=None
w.display(rows)
w.graph.hide()
w.speed.clear()
def capture_menu(window,combo,name):
    QTest.mouseClick(combo,Qt.MouseButton.LeftButton)
    QTest.qWait(170)
    menu=app.activePopupWidget()
    assert menu is combo.popup_menu and menu is not None
    surface=window.grab()
    overlay=menu.grab()
    pos=window.mapFromGlobal(menu.mapToGlobal(QPoint()))
    painter=QPainter(surface)
    painter.drawPixmap(pos,overlay)
    painter.end()
    surface.save(name+'-'+sys.argv[1]+'.png')
    print(name,overlay.toImage().pixelColor(0,0).alpha(),pos,menu.size())
    QTest.keyClick(menu,Qt.Key.Key_Escape)
    QTest.qWait(60)

w.controls()
w.show()
QTest.qWait(180)
capture_menu(w,w.cap,'limits')
w.theme=2
w.apply_theme()
QTest.qWait(180)
capture_menu(w,w.cap,'limits-dark')
w.theme=1
w.apply_theme()
w.hide()
w.show_local()
w.display([])
w.location.setText('保存到  D:/Downloads')
w.grab().save('empty-'+sys.argv[1]+'.png')
w.theme=2
w.apply_theme()
w.grab().save('empty-dark-'+sys.argv[1]+'.png')
w.theme=1
w.apply_theme()
w.local=False
w.history=False
w.display([dict(file_name='工作文档',dir=True,fid='0'),dict(file_name='旅行照片',dir=True,fid='1')]+[dict(file_name=r['file_name'],size=r['size'],fid=str(i+2)) for i,r in enumerate(rows)])
w.grab().save('browse-'+sys.argv[1]+'.png')
w.multi.click()
for i in (2,3):
    w.table.selectionModel().select(w.table.model().index(i,0),QItemSelectionModel.SelectionFlag.Select|QItemSelectionModel.SelectionFlag.Rows)
w.grab().save('cloud-'+sys.argv[1]+'.png')

w.exit_multi()
w.motion=True
w.show()
w.set_view(1)
w.multi.click()
for i in (2,4):
    w.table.selectionModel().select(w.table.model().index(i,0),QItemSelectionModel.SelectionFlag.Select|QItemSelectionModel.SelectionFlag.Rows)
QTest.qWait(350)
w.grab().save('grid-'+sys.argv[1]+'.png')
w.resize(930,620)
w.theme=2
w.apply_theme()
QTest.qWait(250)
w.grab().save('dark-'+sys.argv[1]+'.png')
w.set_view(0)
QTest.qWait(250)
w.grab().save('night-'+sys.argv[1]+'.png')
def take():
    dlg=app.activeModalWidget()
    dlg.grab().save('settings-'+sys.argv[1]+'.png')
    capture_menu(dlg,dlg.findChild(LimitCombo),'theme')
    dlg.accept()
QTimer.singleShot(220,take)
w.preferences()
w.close()
temp.cleanup()
