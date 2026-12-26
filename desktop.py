"""Windows desktop MVP. Disk and browser work stay off the UI thread."""
import json
import msvcrt
import os
import re
import sys
from pathlib import Path
from threading import Event

from PySide6.QtCore import Qt, QThread, Signal, QSettings, QUrl, QTimer
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPixmap, QPainter, QPen, QFont
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QPushButton,
    QLabel, QTableWidget, QTableWidgetItem, QHeaderView, QLineEdit, QComboBox,
    QFileDialog, QProgressBar, QAbstractItemView, QMessageBox, QFrame,
)
from drive import STORE, login, sync_playwright, resolve, file_key, find_large
from quark_api import files
from transfer import InvalidDownload, transfer

A = Qt.AlignmentFlag
ROLE = Qt.ItemDataRole.UserRole
APP = '即刻'
from cloud_widgets import CloudJob, LoginSheet
from network_ui import NetworkPanel
from lane_ui import LanePanel
from cloud_library import identity, snapshot, clear_index


def default_folder():
    base = Path(__file__).resolve().parent
    if getattr(sys,'frozen',False):
        return Path.home()/'Downloads'/APP
    return base/'downloads'


def human(value):
    for unit in ('B','KiB','MiB','GiB','TiB'):
        if value < 1024:
            break
        value /= 1024
    return f'{value:.1f} {unit}'


def is_dir(f):
    return f.get('dir') or f.get('file_type')=='folder'


def local_tasks(folder):
    rows=[]
    for path in folder.glob('*.resume.json'):
        try:
            state=json.loads(path.read_text(encoding='utf8'))
            key,size,_,_,part=state['identity']
            saved=sum(min(part,size-int(i)) for i in state['done'])
            target=path.with_name(path.name.removesuffix('.resume.json'))
            rows.append(dict(file_name=target.name[11:],size=size,saved=saved,key=key,target=target,warning=read_warning(target) if saved==size else None))
        except (ValueError,TypeError,OSError,KeyError):
            continue
    return rows


def prepare(ctx, headers, root, item, folder):
    if 'key' in item and 'fid' not in item:
        f=find_large(ctx,headers,root,item['key'])
    else:
        f=item
    key=file_key(f)
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',f['file_name']).rstrip('. ')
    target=item.get('target',folder/(key[:10]+'-'+name[:140]))
    if target.exists():
        raise InvalidDownload('此文件已下载，请打开保存目录查看。')
    size=int(f['size'])
    if not size:
        raise InvalidDownload('暂不支持空文件。')
    url,h,info=resolve(ctx,headers,f['fid'])
    md5=info.get('md5') or f.get('md5') or ''
    return url,h,target,size,key,md5 if re.fullmatch('[a-fA-F0-9]{32}',md5) else ''


class Worker(QThread):
    result=Signal(object)
    error=Signal(str)
    progress=Signal(object)
    network=Signal(object)
    message=Signal(str)

    def __init__(self, op, item, folder, cap, smart=True, dynamic=True):
        super().__init__()
        self.op,self.item,self.folder,self.cap=op,item,folder,cap
        self.smart,self.dynamic=smart,dynamic
        self.stop=Event()

    def run(self):
        try:
            self.folder.mkdir(parents=True,exist_ok=True)
            with (self.folder/'.lock').open('a+b') as lock:
                lock.seek(0)
                try:
                    msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
                except OSError:
                    raise InvalidDownload('此目录已有下载任务运行。') from None
                self.execute()
        except InvalidDownload as exc:
            self.error.emit(str(exc))
        except Exception as exc:
            self.error.emit(f'操作中断（{type(exc).__name__}）。请检查网络或重新登录，已有断点会保留。')

    def execute(self):
        if self.op in ('retain','restart'):
            target=self.item['target']
            report=read_warning(target)
            if not report or report!=self.item['warning']:
                raise InvalidDownload('校验记录已变化，请刷新。')
            action=retain if self.op=='retain' else archive_for_retry
            self.result.emit(action(target,report))
            return
        with sync_playwright() as pw:
            ctx,h,items=login(pw,self.op=='login',self.stop)
            if self.op!='download':
                if self.item:
                    items=list(files(ctx,h,self.item))
                ctx.browser.close()
                self.result.emit(items)
                return
            task=prepare(ctx,h,items,self.item,self.folder)
            ctx.browser.close()
        if self.stop.is_set():
            self.result.emit(False)
            return
        self.message.emit('正在验证文件与断点…')
        (self.folder/'PAUSE').unlink(missing_ok=True)
        ok=transfer(*task,cap=self.cap,fixed_cap=not self.smart,dynamic=self.dynamic,
                    diagnostics=False,on_network=self.network.emit,
                    on_progress=lambda *args:self.progress.emit(args),cancel=self.stop)
        self.result.emit(ok)


def icon(folder=False,brand=False):
    pix=QPixmap(48,48)
    pix.fill(Qt.GlobalColor.transparent)
    p=QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    if folder:
        p.setBrush(QColor('#eda536'))
        p.drawRoundedRect(3,7,19,14,4,4)
        p.drawRoundedRect(3,12,42,29,5,5)
        p.setBrush(QColor('#ffca5b'))
        p.drawRoundedRect(3,17,42,24,4,4)
    else:
        p.setBrush(QColor('#285dd9' if brand else '#e0eaff'))
        p.drawRoundedRect(1,1,46,46,12,12)
        p.setPen(QPen(QColor('#ffffff' if brand else '#3566d5'),4))
        p.drawLine(24,10,24,30)
        p.drawLine(15,21,24,30)
        p.drawLine(24,30,33,21)
        p.drawLine(12,37,36,37)
    p.end()
    return QIcon(pix)


from appearance import STYLE, glyph, file_icon, Sparkline, ProgressCell, FileCell, FileTable, LimitCombo
from PySide6.QtCore import QSize,QPoint
from PySide6.QtWidgets import QSizePolicy, QInputDialog, QCheckBox, QMenu
from PySide6.QtCore import QItemSelectionModel
from PySide6.QtGui import QShortcut, QKeySequence
import library_tasks as tasks
from integrity import read_warning,retain,archive_for_retry,SAVED
from datetime import datetime


def label(text,role=''):
    w=QLabel(text)
    w.setObjectName(role)
    w.setTextFormat(Qt.TextFormat.PlainText)
    return w


def button(text,slot,role=''):
    w=QPushButton(text)
    w.setObjectName(role)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.clicked.connect(slot)
    return w


from workspace_ui import Workspace
from appearance import GlassRail,RoundMenu,Flight,plane_icon

class Window(Workspace,QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings=QSettings('HighSpeedDown','Desktop')
        self.folder=Path(self.settings.value('folder',str(default_folder())))
        self.worker=None
        self.loader=None
        self.deferred=None
        self.index={}
        self.owner=None
        self.stack=[]
        self.rows=[]
        self.local=True
        self.history=False
        self.problem=None
        self.batch=[]
        self.closing=False
        self.setWindowTitle('即刻  ·  夸克网盘')
        self.setWindowIcon(plane_icon())
        self.resize(1060,742)
        self.setMinimumSize(930,620)
        shell=QWidget()
        shell.setObjectName('shell')
        self.setCentralWidget(shell)
        split=QHBoxLayout(shell)
        split.setContentsMargins(0,0,0,0)
        split.setSpacing(0)
        nav=GlassRail()
        nav.setObjectName('nav')
        nav.setFixedWidth(224)
        split.addWidget(nav)
        side=QVBoxLayout(nav)
        side.setContentsMargins(16,26,16,20)
        logo=QHBoxLayout()
        mark=label('')
        mark.setPixmap(self.windowIcon().pixmap(32,32))
        mark.setFixedWidth(34)
        logo.addWidget(mark)
        logo.addWidget(label(APP,'brand'),1)
        side.addLayout(logo)
        side.addSpacing(32)
        side.addWidget(label('云端','sub'))
        self.cloud=button('夸克网盘',self.show_cloud)
        self.saved=button('  正在下载',self.show_local)
        self.done=button('  已下载',self.show_done)
        self.done.setIcon(glyph('check','#007aff'))
        self.cloud.setText('  夸克网盘')
        self.cloud.setIcon(glyph('cloud','#007aff'))
        self.saved.setIcon(glyph('tray','#007aff'))
        for w in (self.cloud,self.saved,self.done):
            if w is self.saved:
                side.addSpacing(16)
                side.addWidget(label('传输','sub'))
            w.setIconSize(QSize(20,20))
            w.setCheckable(True)
            side.addWidget(w)
        side.addStretch()
        self.lanes=LanePanel(self)
        self.network_panel=NetworkPanel(self)
        self.network_button=button('  网络诊断',self.network_panel.present,'prefs')
        self.network_button.setIcon(glyph('network','#6989ad'))
        side.addWidget(self.network_button)
        self.session=label('','online')
        self.profile(side)
        self.signin=button('登录 / 切换账号',self.account)
        self.logout=button('清除本机登录',self.sign_out)
        for w, sym in [(self.signin,'user'),(self.logout,'logout')]:
            w.setIcon(glyph(sym,'#788ca6'))
            w.setText('  '+w.text())
            w.setObjectName('account')
        side.addWidget(self.signin)
        side.addWidget(self.logout)
        body=QVBoxLayout()
        body.setContentsMargins(28,24,28,22)
        body.setSpacing(14)
        split.addLayout(body,1)
        top=QHBoxLayout()
        self.title=label('','title')
        top.addWidget(self.title)
        self.count=label('','counter')
        self.count.setFixedHeight(22)
        top.addWidget(self.count)
        top.addStretch()
        self.search=QLineEdit()
        self.search.setPlaceholderText('搜索当前列表')
        self.search.setClearButtonEnabled(True)
        self.search.addAction(glyph('search','#858891'),QLineEdit.ActionPosition.LeadingPosition)
        self.search.setFixedWidth(215)
        self.search.textChanged.connect(self.filter_rows)
        top.addWidget(self.search)
        self.switcher(top)
        self.reload=button('刷新',self.refresh)
        self.reload.setToolTip('刷新')
        self.reload.setText('')
        self.reload.setIcon(glyph('refresh','#788ca6'))
        top.addWidget(self.reload)
        body.addLayout(top)
        route=QHBoxLayout()
        self.back=button('',lambda:self.browse(self.stack[:-1]))
        self.back.setIcon(glyph('back','#788ca6'))
        self.back.setToolTip('上一级')
        route.addWidget(self.back)
        self.path=label('','hint')
        self.path.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        route.addWidget(self.path,1)
        actions=route
        self.multi=button(' 多选',self.set_multi,'multi')
        self.multi.setCheckable(True)
        self.multi.setIcon(glyph('multi','#007aff'))
        self.multi.setToolTip('勾选多个项目，按 Esc 退出')
        self.all_btn=button('全选',self.toggle_all)
        self.mkdir=button(' 新建文件夹',lambda:self.edit_cloud('mkdir'))
        self.mkdir.setIcon(glyph('folder','#788ca6'))
        self.rename=button(' 重命名',lambda:self.edit_cloud('rename'))
        self.rename.setIcon(glyph('edit','#788ca6'))
        self.remove=button('删除',self.remove_rows,'remove')
        self.remove.setIcon(glyph('trash','#db3a37'))
        self.marked=label('','marked')
        for w in (self.marked,self.mkdir,self.rename,self.remove,self.all_btn,self.multi):
            actions.addWidget(w)
        body.addLayout(actions)
        self.table=FileTable(0,3)
        self.table.setItemDelegateForColumn(0,FileCell(self.table))
        QShortcut(QKeySequence('Esc'),self,activated=self.exit_multi)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setIconSize(QSize(28,28))
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setDefaultAlignment(A.AlignLeft|A.AlignVCenter)
        self.table.setColumnWidth(1,125)
        self.table.setColumnWidth(2,179)
        self.table.setItemDelegateForColumn(2,ProgressCell(self.table))
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.context_menu)
        QShortcut(QKeySequence('Delete'),self.table,activated=self.remove_rows,context=Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence('F2'),self.table,activated=lambda:self.edit_cloud('rename'),context=Qt.ShortcutContext.WidgetShortcut)
        self.running_row=-1
        self.table.itemSelectionChanged.connect(self.controls)
        self.table.itemSelectionChanged.connect(lambda:self.fade(self.marked if self.table.picking else self.card))
        self.table.itemActivated.connect(lambda *_:None if self.table.picking else self.start())
        body.addWidget(self.table,1)
        self.init_tiles(body)
        self.empty=QFrame()
        empty=QVBoxLayout(self.empty)
        empty.addStretch()
        empty.addWidget(Flight(),0,A.AlignHCenter)
        self.empty_title=label('','emptyTitle')
        empty.addWidget(self.empty_title,0,A.AlignHCenter)
        self.empty_info=label('','hint')
        empty.addWidget(self.empty_info,0,A.AlignHCenter)
        empty.addSpacing(10)
        self.add=button('从夸克网盘选择文件',self.show_cloud,'primary')
        empty.addWidget(self.add,0,A.AlignHCenter)
        empty.addStretch()
        body.addWidget(self.empty,1)
        card=QFrame()
        card.setObjectName('card')
        self.card=card
        panel=QVBoxLayout(card)
        panel.setContentsMargins(18,15,18,16)
        panel.setSpacing(10)
        self.status=label('','status')
        self.status.setWordWrap(True)
        headline=QHBoxLayout()
        titleblock=QVBoxLayout()
        self.now=label('','now')
        self.now.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        titleblock.addWidget(self.now)
        titleblock.addWidget(self.status)
        headline.addLayout(titleblock,1)
        self.graph=Sparkline()
        self.speed=label('','speed')
        headline.addWidget(self.graph)
        headline.addSpacing(10)
        headline.addWidget(self.speed)
        self.headline=QWidget()
        self.headline.setLayout(headline)
        headline.setContentsMargins(0,0,0,0)
        panel.addWidget(self.headline)
        self.bar=QProgressBar()
        self.bar.setObjectName('transferProgress')
        self.bar.setTextVisible(False)
        self.bar.setRange(0,10000)
        self.bar.setFixedHeight(6)
        panel.addWidget(self.bar)
        self.info=label('','hint')
        panel.addWidget(self.info)
        tools=QHBoxLayout()
        self.summary=label('','now')
        self.summary.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        tools.addWidget(self.summary,1)
        tools.addWidget(label('并发上限','hint'))
        self.cap=LimitCombo()
        self.cap.addItems(['8','16','32','64','128','256'])
        self.cap.setToolTip('同时下载的连接数上限。若经常超时，可降低到 64 或 128。')
        self.cap.setCurrentText(str(self.settings.value('cap','256')))
        self.cap.currentTextChanged.connect(lambda v:self.settings.setValue('cap',v))
        tools.addWidget(self.cap)
        tools.addStretch(0)
        self.monitor_btn=button('连接监控',self.lanes.present,'foot')
        tools.addWidget(self.monitor_btn)
        self.pause=button(' 暂停',self.request_pause,'pause')
        self.pause.setIcon(glyph('pause','#007aff'))
        self.go=button('继续下载',self.start,'primary')
        tools.addWidget(self.pause)
        tools.addWidget(self.go)
        panel.addLayout(tools)
        body.addWidget(card)
        dest=QHBoxLayout()
        self.location=label('','hint')
        folder_icon=label('')
        folder_icon.setPixmap(glyph('folder','#818997').pixmap(17,17))
        dest.addWidget(folder_icon)
        dest.addWidget(self.location,1)
        self.change=button('更改',self.change_folder,'foot')
        dest.addWidget(self.change)
        dest.addWidget(button('打开目录',self.open_folder,'foot'))
        body.addLayout(dest)
        self.show_local()

    def warmup(self):
        if not STORE.exists() or self.loader or self.worker or self.closing:
            return
        try:
            self.owner=identity()
            self.media.account(self.owner)
            self.load_folder('0')
        except Exception:
            self.session.setText('请重新登录')

    def account(self):
        if self.worker or self.mutating():
            return
        sheet=LoginSheet(self)
        ok=sheet.exec()
        if ok or sheet.browser:
            self.index.clear()
            self.owner=None
            self.media.account(None)
            self.deferred=None
            if self.loader:
                self.loader.stop.set()
            self.show_local()
            if ok:
                self.browse([])
            else:
                self.launch('login',None)
        sheet.deleteLater()

    def mutating(self):
        return bool(self.loader and self.loader.action)

    def current_dir(self):
        return str(self.stack[-1]['fid']) if self.stack else '0'

    def load_folder(self,folder,action=None):
        if self.loader:
            if not self.loader.stop.is_set() and self.loader.folder==folder and not action:
                return
            self.loader.stop.set()
            self.deferred=(folder,action)
            return
        self.loader=CloudJob(folder,self.owner,action)
        self.loader.update.connect(self.first_page)
        self.loader.finished.connect(self.loaded)
        self.controls()
        self.loader.start()

    def first_page(self,rows):
        job=self.loader
        if job and not job.stop.is_set() and not self.local and not self.rows and job.folder==self.current_dir():
            self.display(rows)
            self.count.setText('正在同步…')

    def loaded(self):
        job=self.loader
        self.loader=None
        job.deleteLater()
        if self.closing:
            if not self.worker:
                self.close()
            return
        if not job.stop.is_set() and job.owner==self.owner:
            if job.changed:
                self.index.clear()
            if not job.error:
                self.index[job.folder]=job.rows
            if not self.local and self.current_dir()==job.folder and not self.worker:
                if job.error:
                    self.empty_title.setText('目录同步失败')
                    self.empty_info.setText('请点击刷新，或重新登录夸克网盘。')
                    self.status.setText(job.error)
                    self.problem=job.error
                    self.count.setText('未同步')
                else:
                    if self.rows!=job.rows:
                        self.replace_rows(job.rows)
                    self.count.setText(f'{len(job.rows)} 项')
                    if not job.rows:
                        self.empty_title.setText('这个文件夹是空的')
                        self.empty_info.setText('返回上一级选择其他文件。')
                    if job.changed:
                        self.status.setText('已提交操作，目录已刷新')
        if self.deferred:
            args=self.deferred
            self.deferred=None
            self.load_folder(*args)
        self.controls()

    def replace_rows(self,rows):
        text=self.search.text()
        chosen={self.rows[x.row()].get('fid') for x in self.table.selectionModel().selectedRows()}
        view=self.tiles if self.grid else self.table
        scroll=view.verticalScrollBar().value()
        self.display(rows,keep_multi=True)
        self.search.setText(text)
        self.table.blockSignals(True)
        for i,r in enumerate(rows):
            if r.get('fid') in chosen and not self.table.isRowHidden(i):
                self.table.selectionModel().select(self.table.model().index(i,0),QItemSelectionModel.SelectionFlag.Select|QItemSelectionModel.SelectionFlag.Rows)
        self.table.blockSignals(False)
        self.controls()
        view.verticalScrollBar().setValue(scroll)

    def selected(self):
        return [self.rows[i] for i in sorted(x.row() for x in self.table.selectionModel().selectedRows())
                if i<len(self.rows) and not self.table.isRowHidden(i)]

    def set_multi(self,enabled):
        self.multi.setChecked(enabled)
        self.multi.setText('取消多选' if enabled else ' 多选')
        self.multi.setIcon(QIcon() if enabled else glyph('multi','#007aff'))
        self.table.picking=self.tiles.picking=enabled
        mode=QAbstractItemView.SelectionMode
        self.table.setSelectionMode(mode.MultiSelection if enabled else mode.ExtendedSelection)
        self.tiles.setSelectionMode(self.table.selectionMode())
        self.tiles.viewport().update()
        self.table.clearSelection()
        self.table.viewport().update()
        self.table.horizontalHeaderItem(0).setText('        文件名称' if enabled else '文件名称')
        self.controls()

    def exit_multi(self):
        if self.table.picking:
            self.set_multi(False)

    def toggle_all(self):
        if self.all_btn.text()=='取消全选':
            self.table.clearSelection()
        else:
            self.table.selectAll()
        self.controls()

    def context_menu(self,point):
        if self.worker or self.mutating():
            return
        view=self.tiles if self.grid else self.table
        idx=view.indexAt(point)
        if not idx.isValid():
            return
        if not self.table.selectionModel().isRowSelected(idx.row()):
            if self.table.picking:
                return
            self.table.selectRow(idx.row())
        menu=RoundMenu(self)
        if len(self.selected())==1:
            menu.addAction('快速预览    Space',self.media.preview)
        if self.local and len(self.selected())==1 and self.selected()[0].get('warning'):
            menu.addAction('处理校验异常',self.start)
        elif self.history:
            menu.addAction('打开目录',self.open_folder)
        elif self.go.isEnabled():
            menu.addAction(self.go.text(),self.start)
        if not self.local and self.rename.isEnabled():
            menu.addAction('重命名',lambda:self.edit_cloud('rename'))
        if self.remove.isEnabled():
            menu.addAction(self.remove.text(),self.remove_rows).setProperty('danger',True)
        menu.exec(view.viewport().mapToGlobal(point)-QPoint(menu.margin,menu.margin))
        menu.deleteLater()

    def edit_cloud(self,op):
        if self.local or self.loader or self.worker or self.problem:
            return
        selected=self.selected()
        if op=='rename' and len(selected)!=1:
            return
        initial=selected[0]['file_name'] if op=='rename' else ''
        name,ok=QInputDialog.getText(self,'重命名' if initial else '新建文件夹','名称',text=initial)
        name=name.strip()
        if not ok or name==initial:
            return
        if name in ('','.','..') or re.search(r'[\/:*?"<>|]',name):
            QMessageBox.warning(self,APP,'请输入有效的名称。')
            return
        self.load_folder(self.current_dir(),(op,selected,name))

    def remove_rows(self):
        if self.worker or self.mutating() or not self.remove.isEnabled():
            return
        rows=self.selected()
        if not rows:
            return
        scope='移除下载记录' if self.history else '删除下载任务' if self.local else '删除网盘内容'
        note=('默认仅移除记录，保留本机文件。' if self.history else
              '本机未完成的分片和断点将移入系统回收站，网盘文件不受影响。' if self.local else
              '将从当前夸克网盘删除所选项目。所选文件夹内的内容也会被删除。')
        box=QMessageBox(self)
        box.setWindowTitle(scope)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f'{scope} · 共 {len(rows)} 项')
        box.setInformativeText(note+'\n\n'+'\n'.join(x['file_name'][:70] for x in rows[:4])+('\n…' if len(rows)>4 else ''))
        box.setDetailedText('\n'.join(x['file_name'] for x in rows))
        check=QCheckBox('同时将本机文件移入系统回收站')
        if self.history:
            box.setCheckBox(check)
        confirm=box.addButton(scope,QMessageBox.ButtonRole.DestructiveRole)
        cancel=box.addButton('取消',QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        if box.clickedButton()!=confirm:
            return
        if self.local:
            try:
                tasks.remove_local(self.folder,rows,self.history,check.isChecked(),identity())
            except Exception:
                QMessageBox.warning(self,APP,'部分记录无法移除，请检查文件占用或系统回收站。')
            self.refresh()
        elif self.owner==identity():
            self.load_folder(self.current_dir(),('delete',rows,None))

    def controls(self):
        busy=self.worker is not None or self.mutating()
        for w in (self.reload,self.cloud,self.saved,self.done,self.signin,self.logout,self.change,self.cap,self.search):
            w.setEnabled(not busy)
        self.add.setEnabled(not busy)
        downloading=self.worker is not None and self.worker.op=='download'
        if downloading:
            self.done.setEnabled(True)
            self.saved.setEnabled(True)
        self.card.setVisible(busy or bool(self.rows) or bool(self.problem))

        if downloading and not self.history and self.running_row>=0 and self.table.currentRow()!=self.running_row:
            self.table.blockSignals(True)
            self.table.selectRow(self.running_row)
            self.table.blockSignals(False)
        saved_login=STORE.exists()
        if self.session.property('savedLogin')!=saved_login:
            self.session.setProperty('savedLogin',saved_login)
            self.session.style().unpolish(self.session)
            self.session.style().polish(self.session)
        self.back.setEnabled(not busy and bool(self.stack))
        self.back.setVisible(not self.local and bool(self.stack))
        self.pause.setVisible(self.worker is not None and self.worker.op=='download')
        self.monitor_btn.setVisible(downloading)
        self.go.setVisible(not (self.worker is not None and self.worker.op=='download'))
        self.pause.setEnabled(self.worker is not None and not self.worker.stop.is_set())
        self.cloud.setChecked(not self.local)
        self.saved.setChecked(self.local and not self.history)
        self.done.setChecked(self.history)
        self.session.setText('●  已保存登录' if saved_login else '○  尚未登录')
        row=self.table.currentRow()
        item=self.rows[row] if 0<=row<len(self.rows) and not self.table.isRowHidden(row) else None
        selected=self.selected()
        count=len(selected)
        item=selected[0] if count else None
        picking=self.table.picking
        compact=not busy and not self.problem and not self.history and (count>1 or not self.local)
        self.summary.setVisible(compact)
        self.headline.setVisible(not compact)
        self.info.setVisible(not compact)
        self.bar.setVisible(not compact and (downloading or self.local))
        if compact:
            dirs=sum(bool(is_dir(f)) for f in selected)
            total=human(sum(int(f.get('size') or 0) for f in selected if not is_dir(f)))
            self.summary.setText('请进入文件夹选择文件' if dirs else f'{count} 个文件   ·   {total}')
        self.multi.setEnabled(not busy and (picking or bool(self.rows)))
        self.multi.setVisible(not downloading)
        self.all_btn.setVisible(picking)
        self.marked.setVisible((picking or count>1) and not busy)
        self.marked.setText(f'已选 {count} 项')
        self.mkdir.setVisible(not self.local and not picking)
        self.rename.setVisible(not self.local and count==1 and not picking)
        self.remove.setVisible(count>0 and not busy)
        if not busy and not self.problem:
            self.card.setVisible(bool(item) and not self.history and (count>1 or not is_dir(item)))
        self.mkdir.setEnabled(not busy and not self.loader and not self.problem)
        self.rename.setEnabled(not busy and count==1 and not self.loader and not self.problem)
        self.remove.setText(' 移除记录' if self.history else ' 删除任务' if self.local else ' 删除')
        self.remove.setEnabled(not busy and count>0 and (self.local or (not self.loader and not self.problem)))
        self.all_btn.setEnabled(not busy and bool(self.rows))
        self.all_btn.setText('取消全选' if count and count==sum(not self.table.isRowHidden(i) for i in range(len(self.rows))) else '全选')
        self.go.setEnabled(bool(item) and not busy)
        if not busy and not self.problem and not self.local and count:
            self.bar.setValue(0)
        if self.history:
            self.card.setVisible(bool(self.problem) or downloading)
            return
        if not count and not busy and not self.problem and self.rows:
            self.now.setText('选择一个文件')
            self.info.setText('使用 Ctrl 或 Shift 多选')
            self.status.setText('双击文件夹进入，双击文件开始下载')
            self.bar.setValue(0)
        if count>1 and not busy:
            dirs=any(is_dir(x) for x in selected)
            self.go.setEnabled(not dirs)
            self.go.setText('批量下载' if not self.local else '批量继续')
            self.now.setText(f'已选择 {count} 项')
            self.status.setText('请进入文件夹选择文件' if dirs else '按列表顺序逐个下载')
            self.info.setText('文件合计  '+human(sum(int(x.get('size') or 0) for x in selected)))
            self.bar.setValue(0)
            return
        self.go.setText('打开文件夹' if item and is_dir(item) else '继续下载' if self.local else '开始下载')
        if item and not busy:
            self.now.setText(self.now.fontMetrics().elidedText(item['file_name'],Qt.TextElideMode.ElideMiddle,max(245,self.width()-730)))
            self.now.setToolTip(item['file_name'])
            if not self.local and not getattr(self,'problem',None):
                self.status.setText('双击进入文件夹' if is_dir(item) else human(int(item.get('size') or 0)))
        if item and not busy and self.local:
            self.bar.setValue(int(10000*item['saved']/max(1,item['size'])))
            self.status.setText('已暂停' if not getattr(self,'problem',None) else self.problem)
            self.info.setText('已保存 '+human(item['saved'])+'  /  '+human(item['size'])+'    ·    继续时将校验已有分片')
            if item.get('warning'):
                self.go.setText('处理异常')
                self.status.setText('校验异常 · 未通过服务端校验')
                self.info.setText(item['warning']['archive']+'    ·    已保留原始文件和断点')
            if not item['saved'] and not self.problem:
                self.status.setText('等待下载')

    def refresh_theme_icons(self):
        accent='#79b8ff' if QApplication.instance().property('night') else '#007aff'
        for button,name in ((self.cloud,'cloud'),(self.saved,'tray'),(self.done,'check')):
            button.setIcon(glyph(name,accent))
        cache={}
        for i,f in enumerate(self.rows):
            directory=bool(is_dir(f))
            key=(directory,f['file_name'].rpartition('.')[-1].lower() if '.' in f['file_name'] else '')
            if key not in cache:
                cache[key]=file_icon(f,directory)
            # Failed previews also cache the original icon. Only keep real thumbnails.
            original=self.media.loaded.get(i)
            item=self.table.item(i,0)
            if original is None or item.icon().cacheKey()==original.cacheKey():
                item.setIcon(cache[key])
            if original is not None:
                self.media.loaded[i]=cache[key]

    def display(self,rows,keep_multi=False):
        if not keep_multi:
            self.exit_multi()
        self.problem=None
        self.running_row=-1
        self.speed.clear()
        self.graph.samples.clear()
        self.graph.hide()
        self.now.setText('选择一个下载任务' if self.local else '我的网盘')
        self.media.reset()
        self.rows=rows
        self.title.setText('已下载' if self.history else '正在下载' if self.local else '夸克网盘')
        breadcrumb=' / '.join(['我的文件']+[f['file_name'] for f in self.stack])
        self.path.setText('本机文件' if self.history else '下载队列' if self.local else breadcrumb[-48:])
        self.path.setToolTip(breadcrumb)
        self.location.setText('保存到  '+str(self.folder)[-46:])
        self.location.setToolTip(str(self.folder))
        self.status.setText('选择文件以开始下载' if rows else '没有未完成的任务，点击左侧「夸克网盘」选择文件' if self.local else '当前目录为空')
        self.info.setText('每 512 KiB 保存断点')
        self.bar.setValue(0)
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self.table.setHorizontalHeaderLabels(['        文件名称' if self.table.picking else '文件名称','大小','完成时间 / 校验' if self.history else '下载进度' if self.local else '类型'])
        self.table.setRowCount(len(rows))
        for i,f in enumerate(rows):
            directory=bool(is_dir(f))
            size=int(f.get('size') or 0)
            detail=datetime.fromtimestamp(f['finished']).strftime('%m-%d  %H:%M') if self.history else f"{f['saved']/max(1,size):.1%}" if self.local else '文件夹' if directory else '文件'
            if f.get('warning'):
                detail='校验异常'
            elif self.history and f.get('verification_note'):
                detail=f['verification_note']
            if not self.local and not directory:
                ext=f['file_name'].rpartition('.')[-1].upper()
                if '.' in f['file_name'] and ext.isalnum() and len(ext)<=7:
                    detail=ext+' 文件'
            for j,text in enumerate((f['file_name'],'—' if directory else human(size),detail)):
                cell=QTableWidgetItem(text)
                if j==2 and (f.get('warning') or f.get('verification_note')):
                    cell.setToolTip(detail)
                    cell.setForeground(QColor('#d88418'))
                if j==0:
                    cell.setToolTip(text+(' · '+detail if f.get('verification_note') else ''))
                self.table.setItem(i,j,cell)
        self.refresh_theme_icons()
        self.table.blockSignals(False)
        self.search.clear()
        self.filter_rows('')
        if self.local and rows and not self.history and not self.table.picking:
            self.table.selectRow(0)
        self.controls()
        if not keep_multi:
            self.fade((self.tiles if self.grid else self.table) if rows else self.empty)

    def filter_rows(self,text):
        count=0
        for i,f in enumerate(self.rows):
            match=text.casefold() in f['file_name'].casefold()
            self.table.setRowHidden(i,not match)
            self.tiles.setRowHidden(i,not match)
            count+=int(match)
        self.table.setVisible(bool(count) and not self.grid)
        self.tiles.setVisible(bool(count) and self.grid)
        self.media.queue()
        self.empty.setVisible(not count)
        self.add.setVisible(self.local and not text)
        self.empty_title.setText('没有匹配的文件' if text else '还没有已下载的文件' if self.history else '暂无下载任务' if self.local else '这个文件夹是空的')
        self.empty_info.setText('试试更短的关键词' if text else '完成的文件将出现在这里。' if self.history else '选择一个文件开始下载，暂停后可以在这里继续。' if self.local else '返回上一级选择其他文件。')
        self.count.setText(f'{count} 项')
        self.controls()

    def show_done(self):
        self.history=True
        self.local=True
        self.stack=[]
        if self.worker and self.worker.op=='download':
            self.switch_while_downloading(tasks.completed(self.folder))
        else:
            self.display(tasks.completed(self.folder))

    def switch_while_downloading(self,rows):
        labels=[self.now,self.status,self.info,self.speed]
        saved=[w.text() for w in labels]
        history=self.graph.samples.copy()
        value=self.bar.value()
        self.display(rows)
        for w,text in zip(labels,saved):
            w.setText(text)
        self.graph.samples=history
        self.graph.show()
        self.bar.setValue(value)
        if not self.history:
            key=self.worker.item['key']
            self.running_row=next((i for i,r in enumerate(rows) if r['key']==key),-1)
            if self.running_row>=0:
                self.table.selectRow(self.running_row)
        self.controls()

    def show_local(self, preferred=None):
        self.history=False
        self.local=True
        self.stack=[]
        try:
            owner=identity()
        except Exception:
            owner=None
        rows=tasks.combine(self.folder,owner,local_tasks(self.folder))
        if self.worker and self.worker.op=='download':
            self.switch_while_downloading(rows)
            return
        self.display(rows)
        if preferred:
            for i,item in enumerate(self.rows):
                if item['key']==preferred:
                    self.table.selectRow(i)
                    break

    def show_cloud(self):
        self.browse([])

    def refresh(self):
        if self.history:
            self.show_done()
        elif self.local:
            self.show_local()
        else:
            self.browse(self.stack,force=True)

    def browse(self,stack,force=False):
        if not STORE.exists():
            self.account()
            return
        try:
            owner=identity()
        except Exception:
            self.account()
            return
        if self.owner!=owner:
            self.index.clear()
            self.owner=owner
        self.media.account(owner,force)
        self.history=False
        self.local=False
        self.stack=stack
        folder=self.current_dir()
        cached=self.index.get(folder)
        if cached is None:
            data=snapshot(folder,owner)
            if data is not None:
                cached=data['rows']
        if force and cached is not None:
            self.replace_rows(cached)
        else:
            self.display(cached or [],keep_multi=force)
        if cached is None:
            self.empty_title.setText('正在读取目录…')
            self.empty_info.setText('文件列表将自动显示')
        self.count.setText('后台同步中…')
        self.load_folder(folder)

    def launch(self,op,item):
        if self.worker:
            return
        self.status.setText('正在定位断点文件…' if op=='download' and 'fid' not in item else '正在获取下载链接…' if op=='download' else '正在读取网盘，请在弹出的 Edge 窗口完成登录…' if op=='login' or not STORE.exists() else '正在读取网盘…')
        self.info.setText('登录信息由 Windows 当前用户加密保存')
        if not self.local:
            self.bar.setValue(0)
        self.outcome=None
        self.problem=None
        self.running_row=self.table.currentRow()
        if op in ('retain','restart'):
            self.status.setText('正在核对并保存副本…' if op=='retain' else '正在备份原始文件和断点…')
            self.info.setText('完成前请勿移动文件')
        self.worker=Worker(op,item,self.folder,int(self.cap.currentText()),
                           self.settings.value('smart',True,type=bool),
                           self.settings.value('dynamic',True,type=bool))
        self.graph.samples.clear()
        self.speed.clear()
        self.graph.setVisible(op=='download')
        if op=='download':
            self.lanes.begin(self.worker.cap)
            self.worker.network.connect(self.lanes.sample)
            self.network_panel.begin()
            self.worker.network.connect(self.network_panel.sample)
            self.table.horizontalHeaderItem(2).setText('下载进度')
        self.worker.progress.connect(self.progress)
        self.worker.message.connect(self.phase)
        self.worker.result.connect(self.receive)
        self.worker.error.connect(self.fail)
        self.worker.finished.connect(self.finished)
        self.controls()
        self.worker.start()

    def phase(self,text):
        if self.worker and not self.worker.stop.is_set():
            self.status.setText(text)

    def receive(self,value):
        self.outcome=value

    def fail(self,value):
        self.problem=value

    def finished(self):
        op=self.worker.op
        if op=='download':
            status='下载中断' if self.problem else '下载完成' if self.outcome else '已暂停'
            self.network_panel.finish(status)
            self.lanes.finish(status)
        item=self.worker.item
        self.worker.deleteLater()
        self.worker=None
        if self.closing:
            self.close()
            return
        if op in ('retain','restart'):
            error=self.problem
            self.show_local(item['key'])
            if error or not self.outcome:
                QMessageBox.warning(self,APP,error or '操作未完成')
            elif op=='retain':
                QMessageBox.information(self,'已保留副本',f'副本已核对，原始断点保留。\n{self.outcome}')
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.outcome.parent)))
            else:
                self.batch=[item['key']]
                self.next_file()
            return
        if op=='download':
            key=item.get('key') or file_key(item)
            error=self.problem
            if self.outcome and not error:
                try:
                    tasks.drop(self.folder,identity(),{key})
                except Exception:
                    error='下载完成，但队列更新失败，请刷新。'
            self.show_local(key)
            flagged=next((r for r in self.rows if r['key']==key and r.get('warning')),None)
            if flagged:
                self.batch.clear()
                self.controls()
                self.warning_dialog(flagged)
                return
            self.problem=error
            if self.closing:
                return
            if self.outcome and not error and self.batch:
                self.next_file()
                return
            self.batch.clear()
            if not error and self.outcome:
                self.empty_title.setText('下载完成')
                self.empty_info.setText('文件校验通过，点击右下角「打开目录」查看。')
                self.count.setText('已完成 1 项')
        elif not self.problem:
            clear_index()
            self.index.clear()
            self.owner=identity()
            self.media.account(self.owner)
            self.stack=[]
            self.history=False
            self.local=False
            self.display(self.outcome)
            self.index['0']=self.outcome
        self.controls()
        if self.problem:
            self.status.setText(self.problem)
            self.info.setText('可点击刷新重试，或重新登录。已保存的分片会保留。')
        elif op=='download':
            if self.outcome and self.rows:
                self.count.setText(f'已完成 1 项    ·    剩余 {len(self.rows)} 项')
            elif not self.outcome and self.rows:
                self.status.setText('已暂停，继续时将校验断点')

    def progress(self,event):
        done,size,rate,active,retries,buffered=event
        if self.worker and self.worker.stop.is_set():
            return
        if done==size:
            self.network_panel.state.setText('传输结束 · 正在校验文件')
        live=min(size,done+buffered)
        pc=live/size
        self.speed.setText(human(rate)+'/s')
        self.graph.push(rate)
        row=self.running_row if self.running_row>=0 else self.table.currentRow()
        if row>=0 and not self.history:
            self.table.item(row,2).setText(f'{pc:.2%}')
        self.bar.setValue(max(1 if live else 0,int(10000*pc)))
        self.status.setText('正在校验完整文件…' if done==size else f'正在下载   {pc:.2%}   ·   共 {human(size)}' if rate else f'等待数据   ·   {active} 路连接' if active else '正在建立连接…')
        self.info.setText(f'已保存 {human(done)}    ·    接收中 {human(buffered)}    ·    {active} 路连接    ·    重试 {retries} 次')

    def start(self):
        if not self.go.isEnabled():
            return
        chosen=self.selected()
        if not chosen:
            return
        if self.history:
            self.open_folder()
            return
        f=chosen[0]
        if self.local and f.get('warning'):
            self.warning_dialog(f)
            return
        if is_dir(f):
            self.browse(self.stack+[f])
        else:
            if not STORE.exists():
                self.account()
                return
            if not self.local:
                try:
                    if self.owner!=identity():
                        raise InvalidDownload('账号信息已变化')
                    self.folder.mkdir(exist_ok=True,parents=True)
                    tasks.enqueue(self.folder,self.owner,chosen)
                except Exception:
                    self.status.setText('无法保存队列，请检查保存目录或刷新账号。')
                    return
            self.batch=[i.get('key') or file_key(i) for i in chosen]
            self.next_file()

    def warning_dialog(self,item):
        self.batch.clear()
        data=item['warning']
        box=QMessageBox(self)
        box.setWindowTitle('即刻 · 校验异常')
        box.setIcon(QMessageBox.Icon.Warning)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(item['file_name']+'\n可用的服务端校验值均未匹配。')
        box.setInformativeText(data['archive']+'\n副本会保存到「'+SAVED+'」，原始断点不变。校验异常不代表文件安全。')
        extra='\n夸克 CRC64  '+str(data.get('storage_crc64') or '未提供')+'\n本地 CRC64  '+str(data.get('local_crc64') or '未计算')
        box.setDetailedText('夸克 MD5  '+(data['expected'] or '未提供')+'\n本地 MD5  '+data['actual']+'\nSHA-256  '+data['sha256']+extra)
        keep=box.addButton('保留副本',QMessageBox.ButtonRole.AcceptRole)
        retry=box.addButton('重新下载',QMessageBox.ButtonRole.DestructiveRole)
        skip=box.addButton('稍后处理',QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(keep)
        box.setEscapeButton(skip)
        box.exec()
        if box.clickedButton()==keep:
            self.launch('retain',item)
        elif box.clickedButton()==retry:
            if QMessageBox.question(self,APP,'备份现有文件和断点后从头下载？将重新消耗流量。',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes:
                self.launch('restart',item)

    def next_file(self):
        key=self.batch.pop(0)
        self.show_local(key)
        task=next((r for r in self.rows if r['key']==key),None)
        if not task:
            self.batch.clear()
            self.status.setText('未找到任务，请重新选择文件')
            return
        if task.get('warning'):
            self.warning_dialog(task)
            return
        self.launch('download',task)
        if self.batch:
            self.count.setText(f'排队中 {len(self.batch)} 项')

    def request_pause(self):
        if self.worker:
            self.worker.stop.set()
            self.status.setText('正在保存断点…' if self.worker.op=='download' else '正在关闭…')
            self.controls()

    def closeEvent(self,event):
        if self.worker or self.loader:
            if self.loader and not self.mutating():
                self.loader.stop.set()
            self.closing=True
            self.request_pause()
            event.ignore()
        else:
            event.accept()

    def sign_out(self):
        if QMessageBox.question(self,'清除登录','清除本机保存的登录状态？下次使用需要重新登录。')!=QMessageBox.StandardButton.Yes:
            return
        if self.loader:
            self.loader.stop.set()
        self.deferred=None
        self.owner=None
        self.media.account(None)
        self.index.clear()
        clear_index()
        STORE.unlink(missing_ok=True)
        self.show_local()

    def change_folder(self):
        selected=QFileDialog.getExistingDirectory(self,'选择下载目录',str(self.folder))
        if selected:
            self.folder=Path(selected)
            self.settings.setValue('folder',selected)
            if self.local:
                self.refresh()
            else:
                self.location.setText('保存到  '+str(self.folder)[-46:])
                self.location.setToolTip(str(self.folder))

    def open_folder(self):
        self.folder.mkdir(parents=True,exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.folder)))


if __name__=='__main__':
    app=QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    win=Window()
    win.show()
    QTimer.singleShot(80,win.warmup)
    sys.exit(app.exec())
