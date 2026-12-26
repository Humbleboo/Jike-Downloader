"""Qt background directory reader and native sign-in sheet."""
from threading import Event
from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QImage,QPixmap,QPainter
from PySide6.QtWidgets import QDialog,QLabel,QVBoxLayout,QPushButton,QHBoxLayout
from cloud_library import (STORE, identity, session, pages, remember, snapshot,
                           clear_index, write_private, qr_login, mutate, InvalidDownload)


class CloudJob(QThread):
    update=Signal(object)
    def __init__(self, folder, owner, action=None):
        super().__init__()
        self.folder,self.owner,self.action=folder,owner,action
        self.stop=Event()
        self.rows=[]
        self.error=''
        self.changed=False

    def run(self):
        try:
            if self.owner!=identity():
                raise InvalidDownload('登录状态已变化，请刷新。')
            with session() as c:
                if self.action:
                    op,selected,name=self.action
                    mutate(c,op,selected,name,self.folder)
                    self.changed=True
                    clear_index()
                for batch in pages(c,self.folder):
                    if self.stop.is_set():
                        return
                    self.rows.extend(batch)
                    if len(self.rows)==len(batch):
                        self.update.emit(self.rows.copy())
            remember(self.folder,self.owner,self.rows)
        except InvalidDownload as e:
            self.error=str(e)
        except Exception as e:
            self.error=f'同步失败（{type(e).__name__}），可点击刷新重试。'


class ScanJob(QThread):
    code=Signal(object)
    def __init__(self):
        super().__init__()
        self.stop=Event()
        self.payload=None
        self.error=''

    def run(self):
        try:
            self.payload=qr_login(self.stop,self.code.emit)
        except InvalidDownload as e:
            self.error=str(e)
        except Exception:
            self.error='获取登录状态失败，请重试或使用浏览器。'


class LoginSheet(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('即刻 · 账号')
        self.setFixedSize(390,466)

        self.job=None
        self.browser=False
        self.cancelled=False
        layout=QVBoxLayout(self)
        layout.setContentsMargins(26,22,26,23)
        title=QLabel('登录夸克网盘')
        title.setObjectName('title')
        self.qr=QLabel('正在获取二维码…')
        self.qr.setStyleSheet('background:white;color:#202126;border-radius:12px;')
        self.qr.setFixedSize(242,242)
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint=QLabel('打开夸克 App 扫码并确认登录')
        note=QLabel('新账号验证成功后才会替换当前账号')
        note.setObjectName('hint')
        for w in (title,self.qr,self.hint,note):
            layout.addWidget(w,0,Qt.AlignmentFlag.AlignCenter)
        bar=QHBoxLayout()
        for text,callback in [('浏览器登录',self.fallback),('刷新二维码',self.refresh)]:
            b=QPushButton(text)
            b.clicked.connect(callback)
            bar.addWidget(b)
        layout.addLayout(bar)
        self.refresh()

    def render(self,modules):
        if self.cancelled or self.job.stop.is_set():
            return
        n=len(modules)
        scale=242//(n+8)
        width=(n+8)*scale
        img=QImage(width,width,QImage.Format.Format_RGB32)
        img.fill(Qt.GlobalColor.white)
        p=QPainter(img)
        for y,row in enumerate(modules):
            for x,dark in enumerate(row):
                if dark:
                    p.fillRect((x+4)*scale,(y+4)*scale,scale,scale,Qt.GlobalColor.black)
        p.end()
        self.qr.setPixmap(QPixmap.fromImage(img))

    def refresh(self):
        if self.job:
            self.job.stop.set()
            self.qr.setText('正在刷新…')
            return
        self.hint.setText('打开夸克 App 扫码并确认登录')
        self.qr.setText('正在获取二维码…')
        self.job=ScanJob()
        self.job.code.connect(self.render)
        self.job.finished.connect(self.complete)
        self.job.start()

    def fallback(self):
        self.browser=True
        self.reject()

    def reject(self):
        if self.job:
            self.cancelled=True
            self.job.stop.set()
            self.qr.setText('正在关闭…')
            return
        super().reject()

    def complete(self):
        job=self.job
        self.job=None
        job.deleteLater()
        if self.cancelled:
            super().reject()
        elif job.stop.is_set():
            self.refresh()
        elif job.payload:
            try:
                write_private(STORE,job.payload)
                clear_index()
            except OSError:
                self.qr.setText('无法保存登录状态，请重试。')
                return
            self.accept()
        else:
            self.qr.setText(job.error or '请刷新二维码')
