from html import escape
from PySide6.QtWidgets import (QApplication,QDialog,QVBoxLayout,QHBoxLayout,QFrame,
    QButtonGroup,QPushButton,QLabel,QListView,QGraphicsOpacityEffect,QProgressBar,
    QCheckBox,QComboBox,QAbstractItemView,QSizePolicy)
from PySide6.QtCore import Qt,QSize,QPropertyAnimation,QEasingCurve,QTimer
from PySide6.QtGui import QKeySequence,QShortcut,QPainter,QPainterPath,QPixmap
from appearance import Switch,LimitCombo,STYLE,DARK,glyph,Tiles,TileCell
from media_ui import Media


class Workspace:
    def profile(self,side):
        self.theme=self.settings.value('appearance',0,type=int)
        self.motion=self.settings.value('motion',True,type=bool)
        self.thumbs=self.settings.value('thumbs',True,type=bool)
        self.grid=self.settings.value('grid',False,type=bool)
        self.system=QApplication.styleHints()
        self.system.colorSchemeChanged.connect(self.theme_changed)
        self.apply_theme()
        self.prefs=QPushButton('  偏好设置')
        self.prefs.setObjectName('prefs')
        self.prefs.setIcon(glyph('settings','#6989ad'))
        self.prefs.clicked.connect(self.preferences)
        side.addWidget(self.prefs)
        side.addSpacing(6)
        identity=QFrame()
        identity.setObjectName('identity')
        side.addWidget(identity)
        details=QVBoxLayout(identity)
        details.setContentsMargins(11,10,11,10)
        details.setSpacing(7)
        header=QHBoxLayout()
        self.avatar=avatar=QLabel()
        avatar.setFixedSize(40,40)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.setSpacing(10)
        avatar.setPixmap(glyph('user','white','#4486ef').pixmap(36,36))
        header.addWidget(avatar)
        lines=QVBoxLayout()
        lines.setSpacing(1)
        self.profile_title=QLabel('夸克账号')
        self.profile_title.setTextFormat(Qt.TextFormat.PlainText)
        self.profile_title.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.profile_title.setObjectName('profile')
        lines.addWidget(self.profile_title)
        self.session.setObjectName('hint')
        lines.addWidget(self.session)
        header.addLayout(lines,1)
        details.addLayout(header)
        self.quota_bar=QProgressBar()
        self.quota_bar.setFixedHeight(6)
        self.quota_bar.setTextVisible(False)
        self.quota_bar.hide()
        details.addWidget(self.quota_bar)
        self.quota_text=QLabel('登录后查看空间')
        self.quota_text.setObjectName('quota')
        details.addWidget(self.quota_text)

    def show_profile(self,owner,name='',image=None):
        name=' '.join(name.split())
        self.profile_title.setText(self.profile_title.fontMetrics().elidedText(
            name or '夸克账号',Qt.TextElideMode.ElideRight,116))
        self.profile_title.setToolTip('<span>'+escape(name)+'</span>' if name else '')
        if image is not None and not image.isNull():
            pix=QPixmap(120,120)
            pix.fill(Qt.GlobalColor.transparent)
            p=QPainter(pix)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            path=QPainterPath()
            path.addRoundedRect(0,0,120,120,34,34)
            p.setClipPath(path)
            img=image.scaled(120,120,Qt.AspectRatioMode.KeepAspectRatioByExpanding,Qt.TransformationMode.SmoothTransformation)
            p.drawImage((120-img.width())//2,(120-img.height())//2,img)
            p.end()
            pix.setDevicePixelRatio(3)
            self.avatar.setPixmap(pix)
            return
        colors=['#4486ef','#9a60d9','#149c89','#ca6078','#5472ca']
        color=colors[sum(map(ord,owner))%len(colors)] if owner else '#8896a8'
        self.avatar.setPixmap(glyph('user','white',color).pixmap(36,36))

    def show_quota(self,data):
        self.quota_bar.setVisible(bool(data))
        if not data:
            self.quota_text.setText('暂时无法读取空间')
            return
        used,total=data
        self.quota_bar.setValue(min(100,round(used*100/total)))
        def unit(v):
            return f'{v/2**40:.1f} TiB' if v>=2**40 else f'{v/2**30:.1f} GiB'
        self.quota_text.setText(f'{unit(used)} / {unit(total)}')
        self.quota_text.setToolTip(f'已使用 {used/total:.1%}')

    def theme_changed(self,*_):
        if not self.theme:
            self.apply_theme()

    def apply_theme(self):
        night=self.theme==2 or (not self.theme and self.system.colorScheme()==Qt.ColorScheme.Dark)
        app=QApplication.instance()
        if app.property('night')!=night:
            app.setProperty('night',night)
            app.setStyleSheet(STYLE+(DARK if night else ''))
            self.refresh_theme_icons()

    def preferences(self):
        sheet=QDialog(self)
        sheet.setWindowTitle('即刻 · 偏好设置')
        sheet.setFixedWidth(410)
        layout=QVBoxLayout(sheet)
        layout.setContentsMargins(24,24,24,24)
        layout.setSpacing(16)
        title=QLabel('偏好设置')
        title.setObjectName('title')
        layout.addWidget(title)
        layout.addWidget(QLabel('外观'))
        theme=LimitCombo()
        theme.addItems(['跟随系统','浅色','深色'])
        theme.setCurrentIndex(self.theme)
        def update_theme(index):
            self.theme=index
            self.apply_theme()
            self.settings.setValue('appearance',index)
        theme.currentIndexChanged.connect(update_theme)
        layout.addWidget(theme)
        motion=Switch('启用页面和选择动画')
        motion.setChecked(self.motion)
        def animate(on):
            self.motion=on
            self.settings.setValue('motion',on)
        motion.toggled.connect(animate)
        layout.addWidget(motion)
        thumbs=Switch('显示图片和视频缩略图')
        thumbs.setChecked(self.thumbs)
        def change(on):
            self.thumbs=on
            self.settings.setValue('thumbs',on)
            for i,icon in self.media.loaded.items():
                self.table.item(i,0).setIcon(icon)
            self.media.reset()
        thumbs.toggled.connect(change)
        layout.addWidget(thumbs)
        for key,text in [('smart','智能调节并发'),('dynamic','动态分片')]:
            toggle=Switch(text)
            toggle.setChecked(self.settings.value(key,True,type=bool))
            toggle.toggled.connect(lambda on,k=key:self.settings.setValue(k,on))
            layout.addWidget(toggle)
        tip=QLabel('下次下载或继续时生效，不超过下载面板的并发上限。')
        tip.setWordWrap(True)
        tip.setObjectName('hint')
        layout.addWidget(tip)
        layout.addWidget(QLabel('保存位置'))
        path=QPushButton()
        path.setEnabled(self.change.isEnabled())
        def show_path():
            path.setText(path.fontMetrics().elidedText(str(self.folder),Qt.TextElideMode.ElideMiddle,310))
            path.setToolTip(str(self.folder))
        show_path()
        path.clicked.connect(lambda:(self.change_folder(),show_path()))
        layout.addWidget(path)
        hint=QLabel('选中文件后按空格预览，再按空格关闭。')
        hint.setObjectName('hint')
        layout.addWidget(hint)
        close=QPushButton('完成')
        close.setObjectName('primary')
        close.clicked.connect(sheet.accept)
        layout.addWidget(close)
        sheet.exec()
        sheet.deleteLater()

    def switcher(self,top):
        box=QFrame()
        box.setObjectName('switch')
        row=QHBoxLayout(box)
        row.setContentsMargins(3,3,3,3)
        row.setSpacing(2)
        self.views=QButtonGroup(self)
        for i,(icon,tip) in enumerate([('list','列表视图'),('grid','网格视图')]):
            b=QPushButton()
            b.setCheckable(True)
            b.setIcon(glyph(icon,'#438be0'))
            b.setToolTip(tip)
            b.setAccessibleName(tip)
            b.setChecked(i==int(self.grid))
            row.addWidget(b)
            self.views.addButton(b,i)
        self.views.idClicked.connect(self.set_view)
        top.addWidget(box)

    def init_tiles(self,body):
        v=self.tiles=Tiles()
        v.setObjectName('tiles')
        v.setViewMode(QListView.ViewMode.IconMode)
        v.setMovement(QListView.Movement.Static)
        v.setResizeMode(QListView.ResizeMode.Adjust)
        v.setGridSize(QSize(148,144))
        v.setUniformItemSizes(True)
        v.setMouseTracking(True)
        v.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        v.setSelectionMode(self.table.selectionMode())
        v.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        v.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        v.setModel(self.table.model())
        v.setSelectionModel(self.table.selectionModel())
        v.setItemDelegate(TileCell(v))
        v.activated.connect(lambda *_:None if v.picking else self.start())
        v.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        v.customContextMenuRequested.connect(self.context_menu)
        body.addWidget(v,1)
        self.media=Media(self)
        self.animations={}
        for view in (v,self.table):
            QShortcut(QKeySequence('Space'),view,activated=self.media.preview,context=Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence('Delete'),v,activated=self.remove_rows,context=Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence('F2'),v,activated=lambda:self.edit_cloud('rename'),context=Qt.ShortcutContext.WidgetShortcut)

    def fade(self,widget):
        if not self.motion or not widget.isVisible() or widget in self.animations:
            return
        effect=QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(effect)
        anim=QPropertyAnimation(effect,b'opacity',widget)
        self.animations[widget]=anim
        anim.setDuration(165)
        anim.setStartValue(.56)
        anim.setEndValue(1.)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        def finish():
            self.animations.pop(widget,None)
            widget.setGraphicsEffect(None)
            anim.deleteLater()
        anim.finished.connect(finish)
        anim.start()

    def set_view(self,which):
        self.grid=bool(which)
        self.views.button(int(self.grid)).setChecked(True)
        self.settings.setValue('grid',self.grid)
        self.filter_rows(self.search.text())
        view=self.tiles if self.grid else self.table
        view.setFocus()
        if self.selected():
            view.scrollTo(self.table.selectionModel().selectedRows()[0])
        self.fade(view)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'media'):
            self.media.queue()

    def showEvent(self,event):
        super().showEvent(event)
        self.media.queue()
