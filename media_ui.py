"""Bounded, read-only media previews. Never resolve a download link for a preview."""
from pathlib import Path
import requests
from urllib.parse import urlsplit,urljoin
from PySide6.QtCore import (QObject,QRunnable,QThreadPool,Signal,Qt,QSize,QBuffer,
                             QIODevice,QUrl,QTimer)
from PySide6.QtGui import QImageReader,QImage,QPixmap,QIcon,QShortcut,QKeySequence
from PySide6.QtWidgets import QDialog,QLabel,QVBoxLayout,QPushButton
from cloud_library import BASE,PARAMS,session,check,identity

VIDEO={'.mov','.avi','.mp4','.mkv','.webm','.m4v'}
IMAGE={'.jpg','.jpeg','.png','.bmp','.gif','.webp','.heic','.avif'}

def kind(row):
    return Path(row['file_name']).suffix.lower()

def cloud_image(url,hops=2):
    u=urlsplit(url)
    if u.scheme!='https' or not (u.hostname=='drive.quark.cn' or
            (u.hostname or '').endswith('.drive.quark.cn')) or u.username or u.port not in (None,443):
        return
    with session() as c, c.get(url,stream=True,timeout=(3,5),allow_redirects=False) as r:
        if r.is_redirect and hops:
            dest=urljoin(url,r.headers['Location'])
            if (urlsplit(dest).hostname or '').startswith(('thumb-','img-view-')):
                return cloud_image(dest,hops-1)
            return
        if r.status_code!=200 or r.headers.get('Content-Type','').startswith('video/'):
            return
        data=bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data)>8*1024*1024:
                return
        return bytes(data)

def frame(row,large):
    ext=kind(row)
    target=row.get('target')
    box=QSize(1440,960) if large else QSize(256,168)
    if target:
        if not Path(target).is_file():
            return
        if ext in VIDEO:
            import cv2
            capture=cv2.VideoCapture(str(target),cv2.CAP_FFMPEG)
            try:
                ok,pixels=capture.read()
                if not ok:
                    return
                h,w=pixels.shape[:2]
                image=QImage(pixels.data,w,h,pixels.strides[0],QImage.Format.Format_BGR888)
                return image.scaled(box,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation).copy()
            finally:
                capture.release()
        reader=QImageReader(str(target))
    else:
        fields=['big_thumbnail','thumbnail']
        if ext in IMAGE:
            fields.insert(0 if large else 2,'preview_url')
        for key in fields:
            if row.get(key):
                raw=cloud_image(row[key])
                if raw:
                    probe=QBuffer()
                    probe.setData(raw)
                    probe.open(QIODevice.OpenModeFlag.ReadOnly)
                    if QImageReader(probe).canRead():
                        break
        else:
            return
        buf=QBuffer()
        buf.setData(raw)
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        reader=QImageReader(buf)
    reader.setAutoTransform(True)
    size=reader.size()
    if not size.isValid() or size.width()*size.height()>80000000:
        return
    if size.width()>box.width() or size.height()>box.height():
        reader.setScaledSize(size.scaled(box,Qt.AspectRatioMode.KeepAspectRatio))
    image=reader.read()
    if not image.isNull():
        return image

def avatar_image(uri):
    u=urlsplit(uri)
    if u.scheme not in ('http','https','') or u.hostname!='image.quark.cn' or u.username or u.port:
        return None
    url=u._replace(scheme='https').geturl()
    with requests.get(url,stream=True,timeout=(4,6),allow_redirects=False) as response:
        if response.status_code!=200:
            return None
        raw=bytearray()
        for chunk in response.iter_content(32768):
            raw.extend(chunk)
            if len(raw)>2*1024*1024:
                return None
    buf=QBuffer()
    buf.setData(bytes(raw))
    buf.open(QIODevice.OpenModeFlag.ReadOnly)
    reader=QImageReader(buf)
    size=reader.size()
    if not size.isValid() or size.width()*size.height()>16000000:
        return None
    reader.setScaledSize(size.scaled(128,128,Qt.AspectRatioMode.KeepAspectRatio))
    image=reader.read()
    return None if image.isNull() else image


def account_profile(owner):
    with session() as client:
        if not owner or identity()!=owner:
            return None
        result=client.get('https://pan.quark.cn/account/info',params={'fr':'pc','platform':'pc'},
                          timeout=(4,7),allow_redirects=False)
        result.raise_for_status()
        data=result.json().get('data') or {}
    name=str(data.get('nickname') or '').strip()
    try:
        image=avatar_image(data.get('avatarUri') or data.get('avatar') or '')
    except (ValueError,requests.RequestException):
        image=None
    return (name,image) if identity()==owner else None


def quota(owner):
    with session() as c:
        if not owner or identity()!=owner:
            return
        data=check(c.get(BASE.removesuffix('file/')+'member',params=PARAMS,
                         timeout=(4,7),allow_redirects=False))['data']
        used,total=int(data['use_capacity']),int(data['total_capacity'])
        if used>=0 and total>0:
            return used,total

class Bus(QObject):
    ready=Signal(object,object)

class Job(QRunnable):
    def __init__(self,bus,key,fn,*args):
        super().__init__()
        self.bus,self.key,self.fn,self.args=bus,key,fn,args

    def run(self):
        try:
            result=self.fn(*self.args)
        except Exception:
            result=None
        self.bus.ready.emit(self.key,result)

class Media(QObject):
    def __init__(self,w):
        super().__init__(w)
        self.w=w
        self.pool=QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.bus=Bus(self)
        self.bus.ready.connect(self.done)
        self.generation=0
        self.sheet=None
        self.owner=None
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.visible)
        self.pending=set()
        self.loaded={}
        self.token=0
        for view in (w.table,w.tiles):
            view.verticalScrollBar().valueChanged.connect(self.queue)

    def account(self,owner,force=False):
        if owner==self.owner and not force:
            return
        if self.owner!=owner:
            self.w.show_profile(owner)
        self.owner=owner
        self.w.quota_bar.hide()
        self.w.quota_text.setText('正在读取空间…' if owner else '登录后查看空间')
        if owner:
            self.pool.start(Job(self.bus,('profile',owner),account_profile,owner),2)
            self.pool.start(Job(self.bus,('quota',owner),quota,owner),2)

    def reset(self):
        self.generation+=1
        self.pending.clear()
        self.loaded.clear()
        self.queue()

    def queue(self,*_):
        self.timer.start(75)

    def visible(self):
        w=self.w
        view=w.tiles if w.grid else w.table
        if not view.isVisible() or (w.local and not w.history) or not w.thumbs:
            return
        first=view.indexAt(view.viewport().rect().topLeft()).row()
        if first<0:
            first=0
        for i in range(first,len(w.rows)):
            if w.table.isRowHidden(i):
                continue
            if view.visualRect(view.model().index(i,0)).top()>view.viewport().height()+40:
                break
            row=w.rows[i]
            if i in self.pending or i in self.loaded or kind(row) not in IMAGE|VIDEO or row.get('dir'):
                continue
            if len(self.pending)>=6:
                break
            self.pending.add(i)
            self.pool.start(Job(self.bus,('thumb',self.generation,i),frame,row,False))

    def done(self,key,result):
        w=self.w
        if key[0]=='profile':
            if self.owner==key[1] and result:
                w.show_profile(self.owner,*result)
        elif key[0]=='quota':
            if self.owner==key[1]:
                w.show_quota(result)
        elif key[0]=='large':
            if self.sheet and self.token==key[1]:
                if result:
                    self.sheet.picture.setPixmap(QPixmap.fromImage(result).scaled(
                        670,390,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
                else:
                    self.sheet.picture.setText('暂无可用预览，可下载后在「已下载」中查看')
        elif key[1]==self.generation:
            i=key[2]
            self.pending.discard(i)
            item=w.table.item(i,0)
            self.loaded[i]=item.icon()
            if result:
                pix=QPixmap.fromImage(result)
                ico=QIcon(pix)
                ico.addPixmap(pix,QIcon.Mode.Selected)
                item.setIcon(ico)
            if len(self.loaded)>160:
                old=next(iter(self.loaded))
                w.table.item(old,0).setIcon(self.loaded.pop(old))
            self.queue()

    def preview(self):
        w=self.w
        rows=w.selected()
        if len(rows)!=1 or self.sheet:
            return
        row=rows[0]
        i=next(idx.row() for idx in w.table.selectionModel().selectedRows() if not w.table.isRowHidden(idx.row()))
        dialog=QDialog(w)
        self.sheet=dialog
        self.token+=1
        dialog.setWindowTitle('即刻 · 快速预览')
        dialog.setFixedSize(718,515)
        layout=QVBoxLayout(dialog)
        layout.setContentsMargins(20,14,20,16)
        name=QLabel()
        name.setTextFormat(Qt.TextFormat.PlainText)
        name.setText(name.fontMetrics().elidedText(row['file_name'],Qt.TextElideMode.ElideMiddle,650))
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(name)
        tip=QLabel(w.table.item(i,1).text()+'    ·    空格关闭')
        tip.setObjectName('hint')
        tip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        dialog.picture=QLabel('加载预览中…')
        dialog.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(dialog.picture,1)
        player=None
        if w.history and kind(row) in VIDEO and row.get('target') and Path(row['target']).is_file():
            from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
            from PySide6.QtMultimediaWidgets import QVideoWidget
            video=QVideoWidget(dialog)
            layout.addWidget(video,1)
            dialog.picture.hide()
            audio=QAudioOutput(dialog)
            player=QMediaPlayer(dialog)
            player.setAudioOutput(audio)
            player.setVideoOutput(video)
            play=QPushButton('暂停')
            play.clicked.connect(lambda:player.pause() if player.isPlaying() else player.play())
            player.playingChanged.connect(lambda on:play.setText('暂停' if on else '播放'))
            layout.addWidget(play)
            player.errorOccurred.connect(lambda *_:tip.setText('无法播放此视频，请检查文件或编码格式'))
            player.setSource(QUrl.fromLocalFile(str(Path(row['target']).resolve())))
            player.play()
        elif kind(row) in IMAGE|VIDEO and not row.get('dir') and (w.history or not w.local):
            if kind(row) in VIDEO:
                tip.setText('云端视频封面    ·    下载后可播放    ·    空格关闭')
            self.pool.start(Job(self.bus,('large',self.token),frame,row,True),3)
        else:
            dialog.picture.setPixmap(w.table.item(i,0).icon().pixmap(80,80))
        layout.addWidget(tip)
        QShortcut(QKeySequence('Space'),dialog,activated=dialog.accept)
        dialog.exec()
        if player:
            player.stop()
            player.setSource(QUrl())
            player.setVideoOutput(None)
        self.sheet=None
        dialog.deleteLater()
