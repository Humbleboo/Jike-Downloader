"""Light desktop presentation, using Qt vector icons at native resolution."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon,QPixmap,QPainter
from PySide6.QtSvg import QSvgRenderer

PATHS={
    'network':'<path d="M2 12h5l3-8 4 16 3-8h5"/>',
    'check':'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    'trash':'<path d="M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7"/>',
    'cloud':'<path d="M7 19h11a4.5 4.5 0 0 0 0-9 7 7 0 0 0-13.6.2A4.6 4.6 0 0 0 7 19Z"/>',
    'tray':'<path d="M12 3v11m-4-4 4 4 4-4M4 14v5c0 1 1 2 2 2h12c1 0 2-1 2-2v-5"/>',
    'user':'<circle cx="12" cy="12" r="9"/><circle cx="12" cy="9" r="3"/><path d="M5 18q7-8 14 0"/>',
    'logout':'<path d="M10 4H4v16h6M10 12h11m-4-4 4 4-4 4"/>',
    'refresh':'<path d="M19 9a8 8 0 1 0 .3 5M19 4v5h-5"/>',
    'search':'<circle cx="10" cy="10" r="6.8"/><path d="m15 15 6 6"/>',
    'folder':'<path d="M2 7V5a1 1 0 0 1 1-1h6l3 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2ZM2 10h20"/>',
    'back':'<path d="m15 5-7 7 7 7"/>',
    'pause':'<path d="M9 5v14M15 5v14" stroke-width="3"/>',
    'file':'<path d="M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 16h4"/>',
    'play':'<path d="M6 4v16l13-8z" fill="currentColor"/>',
    'film':'<rect x="2" y="5" width="20" height="14" rx="4"/><path d="M10 9v6l5-3Z"/>',
    'music':'<path d="M9 16V6l11-3v12M9 10l11-3"/><ellipse cx="6" cy="17" rx="3" ry="2.5"/><ellipse cx="17" cy="15" rx="3" ry="2.5"/>',
    'archive':'<path d="M4 9h16v11H4zM3 4h18v5H3zm7 9h4"/>',
}
def glyph(name,color='#60626a',tile=None):
    if tile and QApplication.instance().property('night'):
        color,tile={
            'folder':('#80c2ff','#263e58'),'film':('#b9a0ff','#393052'),
            'music':('#ff90b2','#4d2a3b'),'archive':('#ffc36b','#473821'),
            'pdf':('#ff948c','#4d2d30'),'photo':('#6fe2bd','#1e443c'),
            'file':('#9acbff','#263e58'),'tray':('#9acbff','#263e58')
        }.get(name,(color,tile))
    body=PATHS[name].replace('currentColor',color)
    if tile:
        body=f'<rect width="24" height="24" rx="6" fill="{tile}" stroke="none"/><g transform="translate(3.6 3.6) scale(.7)">{body}</g>'
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><g fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{body}</g></svg>'
    pix=QPixmap(144,144)
    pix.fill(Qt.GlobalColor.transparent)
    p=QPainter(pix)
    QSvgRenderer(svg.encode()).render(p)
    p.end()
    ico=QIcon(pix)
    ico.addPixmap(pix,QIcon.Mode.Disabled)
    ico.addPixmap(pix,QIcon.Mode.Selected)
    return ico


def file_icon(f,directory):
    ext=f['file_name'].lower().split('.')[-1]
    if directory:
        return glyph('folder','#007aff','#d9edff')
    if ext in ('jpg','jpeg','webp','png','bmp','gif','heic'):
        return glyph('photo','#159579','#d9f7ed')
    if ext=='pdf':
        return glyph('pdf','#e24849','#ffe9e7')
    if ext in ('mp3','flac','wav','m4a'):
        return glyph('music','#e94270','#ffe4eb')
    if ext in ('mp4','mov','mkv','avi'):
        return glyph('film','#7354d6','#eee9ff')
    if ext in ('zip','7z','rar','tar','gz'):
        return glyph('archive','#b87812','#fff1d7')
    return glyph('file','#1b76d3','#e0efff')


STYLE = """
QWidget {font-family:'Microsoft YaHei UI'; font-size:14px; color:#202126;}
QMainWindow,#shell {background:#fff;}
#nav {background:#f2f3f7;border-right:1px solid #e4e5e9;}
QLabel {background:transparent;}
#brand {font-family:'Segoe UI'; font-size:17px;font-weight:650;}
#title {font-size:23px;font-weight:700;}
#hint,#sub {font-size:12px;color:#727580;}
#nav #sub {font-size:12px;font-weight:600;padding-left:9px;}
QPushButton,QComboBox,QLineEdit {border:none;border-radius:8px;background:#f1f2f5;padding:7px 12px;}
QLineEdit {padding:7px 9px;selection-background-color:#007aff;}
QPushButton:hover,QComboBox:hover {background:#e4e6ec;}
QPushButton:pressed {background:#dcdee5;}
QPushButton:disabled,QComboBox:disabled {color:#9599a4;background:#f6f7f8;}
#nav QPushButton {background:transparent;text-align:left;padding:10px 12px;border-radius:9px;}
#nav QPushButton:hover {background:#e6e8ed;}
#nav QPushButton:checked {background:#dce9fd;color:#0068d9;font-weight:600;}
#nav QPushButton:disabled {color:#5c606a;}
#nav #account {font-size:13px;}
#primary,#pause {background:#007aff;color:white;font-weight:600;padding:9px 23px;border-radius:10px;}
#primary:hover,#pause:hover {background:#006ce2;}
#primary:disabled,#pause:disabled {background:#c7d3e6;color:white;}
#card {background:#f7f8fb;border:1px solid #e9eaef;border-radius:16px;}
#status {font-size:15px;font-weight:600;}
QProgressBar {border:none;border-radius:3px;background:#e0e4ec;}
QProgressBar::chunk {background:#007aff;border-radius:3px;}
QTableWidget {border:none;background:#fff;outline:0;selection-background-color:#e8f2ff;selection-color:#075fb8;}
QTableWidget::item {padding:6px 9px;border-bottom:1px solid #f1f1f4;}
QTableWidget::item:disabled {color:#393c43;}
QHeaderView::section {background:#fff;color:#82858f;border:none;border-bottom:1px solid #e9eaee;padding:9px;font-size:12px;}
QScrollBar:vertical {background:transparent;width:9px;}
QScrollBar::handle:vertical {background:#c1c3c8;border-radius:4px;min-height:25px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
QComboBox::drop-down {border:0;width:18px;}
QComboBox::down-arrow {width:0;height:0;border-left:4px solid transparent;border-right:4px solid transparent;border-top:5px solid #69717e;margin-right:6px;}
QComboBox {padding-right:24px;background:#e8ebf0;}
"""

from PySide6.QtCore import QRectF, QSize
from PySide6.QtGui import QPainterPath,QLinearGradient,QColor,QPen
from PySide6.QtWidgets import QWidget,QStyledItemDelegate


class Sparkline(QWidget):
    def __init__(self):
        super().__init__()
        self.samples=[]
        self.setFixedSize(146,40)
        self.setToolTip('最近 40 次采样的接收速度')

    def push(self,value):
        self.samples=(self.samples+[value])[-40:]
        self.update()

    def paintEvent(self,event):
        if len(self.samples)<2:
            return
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h=self.height()-5
        peak=max(1,max(self.samples))
        w=(self.width()-10)/max(10,len(self.samples)-1)
        path=QPainterPath()
        for i,v in enumerate(self.samples):
            x=i*w+5
            y=h-(h-5)*v/peak
            if i==0:
                path.moveTo(x,y)
            else:
                path.lineTo(x,y)
        line=QLinearGradient(5,0,x,0)
        line.setColorAt(0,QColor('#8781ff'))
        line.setColorAt(.6,tone('#007aff'))
        line.setColorAt(1,QColor('#13b7da'))
        p.setPen(QPen(line,1.8))
        p.drawPath(path)
        path.lineTo(x,h+2)
        path.lineTo(5,h+2)
        path.closeSubpath()
        g=QLinearGradient(0,0,0,h)
        g.setColorAt(0,QColor('#50007aff'))
        g.setColorAt(1,QColor('#03007aff'))
        p.fillPath(path,g)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#4413b7da'))
        p.drawEllipse(QRectF(x-5,y-5,10,10))
        p.setBrush(QColor('#13b7da'))
        p.drawEllipse(QRectF(x-2.6,y-2.6,5.2,5.2))
        p.end()


class ProgressCell(QStyledItemDelegate):
    def paint(self,p,option,index):
        text=index.data()
        if not text.endswith('%'):
            super().paint(p,option,index)
            return
        pc=float(text[:-1])/100
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect=option.rect
        selected=bool(option.state & QStyle.StateFlag.State_Selected)
        if selected:
            p.fillRect(rect,tone('#e8f2ff'))
        r=QRectF(rect.left()+10,rect.center().y()-2,rect.width()-88,5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(tone('#d6e3f4' if selected else '#e8e9ee'))
        p.drawRoundedRect(r,2.5,2.5)
        r.setWidth(r.width()*pc)
        p.setBrush(tone('#007aff' if selected else '#94a1b1'))
        p.drawRoundedRect(r,2.5,2.5)
        p.setPen(tone('#076ac5' if selected else '#676d78'))
        font=p.font()
        font.setPixelSize(12)
        p.setFont(font)
        p.drawText(rect.adjusted(0,0,-9,0),Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter,text)
        p.setPen(tone('#f1f1f4'))
        p.drawLine(rect.bottomLeft(),rect.bottomRight())
        p.restore()

STYLE += """
#speed {font-family:'Segoe UI';font-size:24px;font-weight:600;color:#007aff;}
#now {font-size:14px;font-weight:600;}
#status {font-size:12px;font-weight:500;color:#585d69;}
#nav #sub {padding-left:10px;}
#nav #online {color:#228556;font-size:12px;background:transparent;padding:6px 10px;}
#card {background:#f7f8fb;}
#pause {background:white;color:#007aff;border:1px solid #dae1eb;}
#pause:hover {background:#edf5ff;}
"""

STYLE += '''
#brand {font-family:'Microsoft YaHei UI';font-size:21px;font-weight:700;}
#remove {color:#c93331;background:#fff0ef;}
#remove:disabled {background:#f5f5f7;color:#9599a4;}
#remove:hover:enabled {background:#ffdbd9;}
QMenu {background:white;border:1px solid #d9dee6;border-radius:9px;padding:5px;}
QMenu::item {padding:6px 25px 6px 14px;border-radius:5px;}
QMenu::item:selected {background:#007aff;color:white;}
'''

from PySide6.QtWidgets import QStyle,QStyleOptionViewItem,QTableWidget,QComboBox


class FileTable(QTableWidget):
    """Multi-select uses Qt row selection as the sole source of check state."""
    picking=False

    def paintEvent(self,event):
        super().paintEvent(event)
        # Clip the selection across the whole row, including custom cells.
        view=self.viewport()
        painter=QPainter(view)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        y=event.rect().top()
        while y<=event.rect().bottom():
            row=self.rowAt(y)
            if row<0:
                break
            top=self.rowViewportPosition(row)
            height=self.rowHeight(row)
            y=top+height
            if self.selectionModel().isRowSelected(row):
                bounds=QRectF(0,top,view.width(),height)
                mask=QPainterPath()
                mask.addRect(bounds.adjusted(-1,0,1,0))
                mask.addRoundedRect(bounds.adjusted(1,1,-1,-1),10,10)
                painter.fillPath(mask,tone('#ffffff'))
        painter.end()

    def mouseDoubleClickEvent(self,event):
        if self.picking:
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self,event):
        if self.picking and event.button()==Qt.MouseButton.RightButton:
            event.accept()
            return
        super().mousePressEvent(event)


class FileCell(QStyledItemDelegate):
    def paint(self,p,option,index):
        if not self.parent().picking:
            return super().paint(p,option,index)
        checked=bool(option.state & QStyle.StateFlag.State_Selected)
        opt=QStyleOptionViewItem(option)
        opt.rect.adjust(32,0,0,0)
        super().paint(p,opt,index)
        p.save()
        rect=option.rect
        left=QRectF(rect.left(),rect.top(),32,rect.height())
        p.fillRect(left,tone('#e8f2ff' if checked else '#ffffff'))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x=rect.left()+18
        y=rect.center().y()
        p.setPen(QPen(QColor('#007aff' if checked else '#bdc4cf'),1.4))
        p.setBrush(tone('#007aff' if checked else '#ffffff'))
        p.drawEllipse(QRectF(x-9,y-9,18,18))
        if checked:
            path=QPainterPath()
            path.moveTo(x-4.5,y)
            path.lineTo(x-1,y+3.5)
            path.lineTo(x+5,y-3.5)
            p.setPen(QPen(QColor('white'),2,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)
        p.setPen(tone('#f1f1f4'))
        p.drawLine(rect.left(),rect.bottom(),rect.left()+32,rect.bottom())
        p.restore()


from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QMenu


class RoundMenu(QMenu):
    """Paint the popup window itself, retaining QMenu input and action handling."""
    margin=10

    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint,True)
        self.setWindowFlag(Qt.WindowType.NoDropShadowWindowHint,True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet('QMenu {background:transparent;border:none;padding:16px;}'
                           'QMenu::item {padding:7px 28px 7px 14px;}')
        self.selected_index=-1

    def mousePressEvent(self,event):
        anchor=self.parentWidget()
        if isinstance(anchor,QComboBox) and anchor.rect().contains(
                anchor.mapFromGlobal(event.globalPosition().toPoint())):
            self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
            self.close()
            return
        super().mousePressEvent(event)

    def paintEvent(self,event):
        night=QApplication.instance().property('night')
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        box=QRectF(self.rect()).adjusted(10,10,-10,-10)
        for d in range(8,0,-1):
            p.setBrush(QColor(5,15,34,(10-d)*(3 if night else 1)))
            p.drawRoundedRect(box.adjusted(-d,2-d,d,2+d),14+d,14+d)
        p.setBrush(QColor('#2e2e32' if night else '#ffffff'))
        p.setPen(QPen(QColor('#505056' if night else '#dce2eb'),1))
        p.drawRoundedRect(box,14,14)
        for i,a in enumerate(self.actions()):
            rect=self.actionGeometry(a).adjusted(0,1,0,-1)
            selected=i==self.selected_index
            hover=self.activeAction()==a
            if hover or selected:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(tone('#e8f2ff' if selected else '#f7f8fb'))
                p.drawRoundedRect(rect,8,8)
            color=tone('#076ac5' if selected else '#202126')
            if a.property('danger'):
                color=QColor('#ff928e' if night else '#ce3835')
            p.setPen(color)
            p.drawText(rect.adjusted(12,0,-22,0),Qt.AlignmentFlag.AlignVCenter,a.text().strip())
            if selected:
                x,y=rect.right()-16,rect.center().y()
                p.setPen(QPen(color,2,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
                p.drawLine(x-5,y,x-1,y+4)
                p.drawLine(x-1,y+4,x+6,y-4)
        p.end()


class LimitCombo(QComboBox):
    popup_menu=None

    def showPopup(self):
        if not self.count() or self.popup_menu:
            return
        menu=self.popup_menu=RoundMenu(self)
        menu.selected_index=self.currentIndex()
        for i in range(self.count()):
            menu.addAction(self.itemText(i)).setData(i)
        menu.triggered.connect(self.choose)
        menu.aboutToHide.connect(self.closed)
        menu.setMinimumWidth(max(114,self.width())+2*menu.margin)
        size=menu.sizeHint().expandedTo(menu.minimumSize())
        origin=self.mapToGlobal(QPoint())
        screen=self.screen().availableGeometry()
        x=origin.x()+self.width()-size.width()+menu.margin
        y=origin.y()+self.height()+5-menu.margin
        if y+size.height()>screen.bottom():
            y=origin.y()-size.height()-5+menu.margin
        x=max(screen.left(),min(x,screen.right()-size.width()+1))
        menu.popup(QPoint(x,max(screen.top(),y)))
        menu.setActiveAction(menu.actions()[self.currentIndex()])
        self.update()

    def choose(self,action):
        self.setCurrentIndex(action.data())
        self.activated.emit(self.currentIndex())
        self.textActivated.emit(self.currentText())

    def closed(self):
        if self.popup_menu is None:
            return
        self.popup_menu.deleteLater()
        self.popup_menu=None
        super().hidePopup()
        self.update()

    def hidePopup(self):
        if self.popup_menu:
            self.popup_menu.close()
        else:
            super().hidePopup()

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key.Key_Space,Qt.Key.Key_F4,Qt.Key.Key_Return,Qt.Key.Key_Enter) or (
                event.key()==Qt.Key.Key_Down and event.modifiers() & Qt.KeyboardModifier.AltModifier):
            self.showPopup()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self.showPopup()
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self,event):
        super().paintEvent(event)
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.popup_menu or self.hasFocus():
            p.setPen(QPen(tone('#007aff'),1.3))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),8,8)
        p.setPen(QPen(tone('#076ac5' if self.popup_menu else '#676d78'),1.5))
        x,y=self.width()-14,self.height()/2
        path=QPainterPath()
        for dy in (-1,1):
            path.moveTo(x-3,y+dy*2)
            path.lineTo(x,y+dy*5)
            path.lineTo(x+3,y+dy*2)
        p.drawPath(path)
        p.end()


PATHS.update({
    'multi':'<circle cx="7" cy="6" r="4"/><path d="m5.5 6 1.2 1.3L9 4.8M15 6h6M15 18h6"/><circle cx="7" cy="18" r="4"/>',
    'bolt':'<path d="M14 1 4 14h7l-1 9L20 9h-7Z" fill="currentColor" stroke-linejoin="round"/>',
    'edit':'<path d="m4 16 12-12 4 4L8 20l-5 1ZM14 6l4 4"/>',
    'pdf':'<path d="M6 3h8l5 5v13H6ZM14 3v6h5M9 13h7M9 16h4"/>',
})
STYLE += """
#nav {background:#f3f5f9;}
#nav #sub {color:#818997;font-size:12px;}
#nav QPushButton:checked {background:#dceafd;}
#multi {background:#e7f1ff;color:#0067d8;font-weight:600;}
#multi:hover {background:#d3e7ff;}
#multi:checked {background:#007aff;color:white;}
#multi:disabled {background:#f3f4f7;color:#999fa9;}
#marked {color:#0872df;font-size:13px;font-weight:600;}
#counter {color:#717986;font-size:12px;}
#foot {color:#0071d7;background:transparent;padding:6px 8px;}
#foot:hover {background:#eff5ff;}
QComboBox::down-arrow {image:none;border:0;width:0;height:0;}
QTableWidget::item {padding-left:10px;}
#selectionTitle {color:#0071d7;font-weight:600;}
"""


from PySide6.QtWidgets import QApplication,QFrame,QListView
from PySide6.QtGui import QRadialGradient
PATHS.update({
 'photo':'<rect x="2" y="4" width="20" height="16" rx="4"/><circle cx="8" cy="10" r="2"/><path d="m4 18 5-4 3 2 5-6 5 6"/>',
 'grid':'<path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"/>',
 'list':'<path d="M3 5h1m4 0h13M3 12h1m4 0h13M3 19h1m4 0h13"/>',
 'settings':'<circle cx="12" cy="12" r="3"/><path d="M10 2h4l1 3 3 1 3 4-2 2 2 3-3 4-3 0-1 3h-4l-1-3-3 0-3-4 2-3-2-2 3-4 3-1Z"/>',
})
STYLE+="""
QDialog,QComboBox QAbstractItemView {background:#ffffff;}
QListView#tiles {background:#ffffff;border:none;outline:none;}
#nav {background:transparent;}
#nav #profile {font-weight:600;font-size:15px;padding:2px 0;}
#nav #quota {font-size:12px;color:#67758a;}
#nav #account {padding:6px 8px;}
#nav #prefs {background:rgba(128,145,170,25);padding:7px 10px;}
#switch {background:#f1f2f5;border-radius:9px;}
#switch QPushButton {background:transparent;padding:6px 10px;}
#switch QPushButton:checked {background:white;border:1px solid #e4e5e9;}
#switch QPushButton:hover {background:#e7f1ff;}
QMenu {border-radius:12px;padding:7px;}
QToolTip {background:#f2f3f7;color:#202126;border:1px solid #e4e5e9;padding:5px;}
"""
STYLE+="""
#nav #prefs {background:transparent;padding:8px 12px;}
#nav #prefs:hover {background:#e2e9f3;}
#nav #account {padding:6px 12px;}
#counter {background:#f1f3f7;border-radius:10px;padding:2px 8px;color:#586476;}
QLineEdit {border:1px solid transparent;padding:6px 8px;}
QLineEdit:focus {border-color:#80baff;background:white;}
#card {background:#f8f9fc;border-color:#e5e9f0;}
"""
DARK="""
QWidget {color:#f3f3f5;}
QMainWindow,#shell,QTableWidget,QListView#tiles,QHeaderView::section,QDialog,QMenu,QComboBox QAbstractItemView,QToolTip {background:#19191b;}
QHeaderView::section,QTableWidget::item,QMenu,QToolTip,#nav {border-color:#303033;}
QTableWidget {selection-background-color:#293954;selection-color:#c3dcff;}
QTableWidget::item:disabled {color:#c7cddb;}
QPushButton,QLineEdit,QComboBox,#switch,#remove:disabled,#multi:disabled {background:#2b2b2e;}
QPushButton:hover,QComboBox:hover,#switch QPushButton:hover,#nav QPushButton:hover,#foot:hover {background:#38383c;}
QPushButton:disabled,QComboBox:disabled,#nav QPushButton:disabled {background:transparent;color:#838b9d;}
#switch QPushButton:checked {background:#47474c;border-color:#515156;}
#card {background:#232326;border-color:#38383c;}
#hint,#sub,#counter,#status,#nav #sub,#nav #quota,QHeaderView::section {color:#afafb7;}
#nav QPushButton:checked,#multi,#pause,#pause:hover {background:#293954;color:#a6cdff;border-color:#425572;}
#multi:hover {background:#354869;}
#multi:checked,#primary,QMenu::item:selected {background:#2774dd;color:white;}
#primary:hover {background:#3281ed;}
#marked,#foot,#speed {color:#80baff;}
#remove {background:#42292d;color:#ff9793;}
#remove:hover:enabled {background:#583035;}
QProgressBar {background:#414145;}
QProgressBar::chunk {background:#65a8ff;}
QScrollBar::handle:vertical {background:#525256;}
#nav #prefs:hover {background:#343437;}
#counter {background:#303033;color:#c6c6ce;}
QLineEdit:focus {background:#242427;border-color:#629ce6;}
#primary:disabled,#pause:disabled {background:#323236;color:#929298;}
#selectionTitle {color:#9bc8ff;}
QToolTip {color:#f0f0f2;}
"""
def tone(c):
    if QApplication.instance().property('night'):
        c={'#007aff':'#65a8ff','#ffffff':'#19191b','#e8f2ff':'#293954','#f1f1f4':'#303033',
           '#076ac5':'#b6d7ff','#676d78':'#b4b4bb','#e8e9ee':'#39393e',
           '#d6e3f4':'#4a5c76','#f7f8fb':'#353539','#202126':'#f3f3f5'}.get(c,c)
    return QColor(c)


class GlassRail(QFrame):
    def paintEvent(self,event):
        p=QPainter(self)
        night=QApplication.instance().property('night')
        if night:
            p.fillRect(self.rect(),QColor('#212123'))
            p.end()
            return
        p.fillRect(self.rect(),QColor('#eff3fa'))
        for x,y,color in [(0,.08,'#354f95ff'),(1,.45,'#21b597ff'),(.15,.95,'#2664d7ea')]:
            g=QRadialGradient(self.width()*x,self.height()*y,320)
            g.setColorAt(0,QColor(color))
            g.setColorAt(1,Qt.GlobalColor.transparent)
            p.fillRect(self.rect(),g)
        p.fillRect(self.rect(),QColor('#83ffffff'))
        p.end()
        super().paintEvent(event)


class Tiles(QListView):
    picking=False
    mouseDoubleClickEvent=lambda self,e: e.accept() if self.picking else QListView.mouseDoubleClickEvent(self,e)
    def mousePressEvent(self,e):
        if self.picking and e.button()==Qt.MouseButton.RightButton:
            e.accept()
            return
        super().mousePressEvent(e)


class TileCell(QStyledItemDelegate):
    def sizeHint(self,opt,idx):
        return self.parent().gridSize()

    def paint(self,p,opt,idx):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        selected=bool(opt.state & QStyle.StateFlag.State_Selected)
        r=opt.rect.adjusted(5,4,-5,-4)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(tone('#e8f2ff' if selected else '#f7f8fb' if opt.state & QStyle.StateFlag.State_MouseOver else '#ffffff'))
        p.drawRoundedRect(r,13,13)
        icon=idx.data(Qt.ItemDataRole.DecorationRole)
        if icon:
            icon.paint(p,r.adjusted(8,10,-8,-49))
        if self.parent().picking:
            x,y=r.left()+16,r.top()+16
            p.setPen(QPen(QColor('#007aff' if selected else '#a4afbf'),1.4))
            p.setBrush(QColor('#007aff') if selected else tone('#ffffff'))
            p.drawEllipse(QRectF(x-9,y-9,18,18))
            if selected:
                p.setPen(QPen(QColor('white'),2))
                p.drawLine(x-4,y,x-1,y+3)
                p.drawLine(x-1,y+3,x+5,y-3)
        p.setPen(tone('#076ac5' if selected else '#202126'))
        text=p.fontMetrics().elidedText(idx.data(),Qt.TextElideMode.ElideMiddle,r.width()-8)
        p.drawText(r.adjusted(0,r.height()-46,0,-23),Qt.AlignmentFlag.AlignCenter,text)
        font=p.font()
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(tone('#676d78'))
        size=idx.siblingAtColumn(1).data()
        detail=idx.siblingAtColumn(2).data()
        p.drawText(r.adjusted(0,r.height()-25,0,-4),Qt.AlignmentFlag.AlignCenter,
                   p.fontMetrics().elidedText(detail,Qt.TextElideMode.ElideRight,r.width()-4) if size=='—' or '校验' in detail or '通过' in detail else size+('  ·  '+detail if detail.endswith('%') else ''))
        p.restore()


from PySide6.QtWidgets import QCheckBox
class Switch(QCheckBox):
    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text())+62,30)

    def hitButton(self,pos):
        return self.rect().contains(pos)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(tone('#202126'))
        p.drawText(self.rect(),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter,self.text())
        x,y=self.width()-43,(self.height()-24)/2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#007aff' if self.isChecked() else '#939dac'))
        p.drawRoundedRect(QRectF(x,y,42,24),12,12)
        p.setBrush(QColor('white'))
        p.drawEllipse(QRectF(x+(21 if self.isChecked() else 3),y+3,18,18))
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor('#83b6f9'),1))
            p.drawRoundedRect(QRectF(x-1,y-1,44,26),13,13)
        p.end()

# The same folded paper plane appears on the app icon and the empty page.
_PLANE = """<path fill="#2162d7" d="M31 55L37 83L53 65L86 9Z"/>
<path fill="#95d9ff" d="M37 83L41 58L86 9L53 65Z"/>
<path fill="url(#wing)" d="M5 43Q1 41 6 39L83 8Q89 6 86 13L68 82Q67 87 63 84L41 58L78 16L31 55Z"/>
"""
_WING = """<linearGradient id="wing" x1="0" y1="0" x2="0.8" y2="1">
<stop stop-color="#ffffff"/><stop offset="1" stop-color="#d6f4ff"/></linearGradient>"""


def plane_icon():
    svg=f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
    <defs>{_WING}<linearGradient id="sky" x2="0.8" y2="1">
    <stop stop-color="#43ceff"/><stop offset="0.55" stop-color="#1683ff"/>
    <stop offset="1" stop-color="#4657ed"/></linearGradient></defs>
    <rect x="1" y="1" width="98" height="98" rx="26" fill="url(#sky)"/>
    <path d="M16 68l10-8M23 79l12-10" stroke="#a5f6ff" stroke-width="5" stroke-linecap="round"/>
    <g transform="translate(15 14) scale(.78)">{_PLANE}</g></svg>"""
    pix=QPixmap(192,192)
    pix.fill(Qt.GlobalColor.transparent)
    p=QPainter(pix)
    QSvgRenderer(svg.encode()).render(p)
    p.end()
    return QIcon(pix)


class Flight(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(238,124)
        self.art={}
        for dark in (False,True):
            cloud,sky,haze=('#2b405a','#263961','#1c2332') if dark else ('#dbeeff','#d5eaff','#f6faff')
            svg=f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 238 124">
            <defs><linearGradient id="wing" x2="0.7" y2="1">
            <stop stop-color="#72eaff"/><stop offset=".45" stop-color="#38a4ff"/>
            <stop offset="1" stop-color="#3857ed"/></linearGradient>
            <linearGradient id="dawn" x2="0" y2="1">
            <stop stop-color="{sky}"/><stop offset="1" stop-color="{haze}"/></linearGradient></defs>
            <circle cx="121" cy="61" r="58" fill="url(#dawn)"/>
            <path fill="{cloud}" d="M32 53a9 9 0 0 1 8-10a14 14 0 0 1 27 1q11 0 11 9Z
            M155 94q1-12 14-12a17 17 0 0 1 33-1q13 0 14 13Z"/>
            <path d="M15 81C45 115 91 104 85 85C79 67 51 95 77 98Q93 101 114 78"
            stroke="#649ff6" stroke-width="1.8" stroke-linecap="round" stroke-dasharray="2 3" fill="none"/>
            <path fill="#62bcff" d="M87 15l2 6 6 2-6 2-2 6-2-6-6-2 6-2Z
            M194 39l1.5 5 5 1.5-5 1.5-1.5 5-1.5-5-5-1.5 5-1.5Z"/>
            <circle cx="183" cy="21" r="2.7" fill="#ffbf53"/>
            <circle cx="44" cy="73" r="2" fill="#8c99ff"/>
            <g transform="translate(87 12) scale(.96)">{_PLANE}</g></svg>"""
            self.art[dark]=QSvgRenderer(svg.encode(),self)

    def paintEvent(self,event):
        p=QPainter(self)
        self.art[bool(QApplication.instance().property('night'))].render(p)
        p.end()


STYLE+="""
#nav #identity {background:rgba(255,255,255,162);border:1px solid #dfe8f4;border-radius:14px;}
#identity #hint[savedLogin="true"] {color:#217951;}
#emptyTitle {font-size:18px;font-weight:600;}
#transferProgress::chunk {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #485eec,stop:0.58 #1684ff,stop:1 #17b5ec);}
"""
DARK+="""
#nav #identity {background:#2c2c30;border-color:#3b3b40;}
#identity #hint[savedLogin="true"] {color:#56cf9d;}
#transferProgress::chunk {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #787aff,stop:0.58 #529aff,stop:1 #4adeee);}
"""
