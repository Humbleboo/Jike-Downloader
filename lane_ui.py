"""Live view of the scheduler's request slots."""
from collections import Counter
from PySide6.QtCore import Qt,QRectF
from PySide6.QtGui import QColor,QPainter
from PySide6.QtWidgets import (QDialog,QHBoxLayout,QLabel,QPushButton,QVBoxLayout,
                               QWidget,QToolTip,QApplication)
from network_ui import speed

COLORS={'ok':'#24bd87','waiting':'#509afa','slow':'#eea229','stalled':'#f05c62'}
NAMES={'ok':'正常','waiting':'等待','slow':'慢速','stalled':'停滞'}


def label(text,role=''):
    w=QLabel(text)
    w.setObjectName(role)
    w.setTextFormat(Qt.TextFormat.PlainText)
    return w


class LaneGrid(QWidget):
    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setFixedSize(384,384)
        self.rows={}
        self.cap=256
        self.hover=-1
        self.setAccessibleName('分片请求状态，鼠标悬停查看详情')

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        gray='#383e48' if QApplication.instance().property('night') else '#e7ebf2'
        for i in range(self.cap):
            row=self.rows.get(i)
            p.setPen(QColor('#007aff') if i==self.hover else Qt.PenStyle.NoPen)
            p.setBrush(QColor(COLORS[row['state']] if row else gray))
            p.drawRoundedRect(QRectF(i%16*24+2,i//16*24+2,19,19),5,5)
        p.end()

    def populate(self,rows,cap):
        self.rows={r['slot']:r for r in rows}
        self.cap=cap
        self.setFixedHeight(24*((cap+15)//16))
        self.update()
        if self.hover>=0:
            self.detail()

    def detail(self):
        i=self.hover
        row=self.rows.get(i)
        desc=f'第 {i+1} 路 · 空闲'
        if row:
            desc=(f"第 {i+1} 路 · {NAMES[row['state']]} · {speed(row['rate'])}\n"
                  f"起始字节 {row['start']:,}    已收 {row['received']/1024:.1f} / {row['size']/1024:g} KiB\n"
                  f"无新数据 {row['idle']:.1f} 秒    重试 {row['retry']} 次")
        QToolTip.showText(self.cursor().pos(),desc,self)

    def mouseMoveEvent(self,event):
        point=event.position()
        slot=int(point.y()//24)*16+int(point.x()//24)
        self.hover=slot if slot<self.cap else -1
        if self.hover>=0:
            self.detail()
        else:
            QToolTip.hideText()
        self.update()

    def leaveEvent(self,event):
        self.hover=-1
        QToolTip.hideText()
        self.update()


class LanePanel(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('即刻 · 连接监控')
        self.setFixedWidth(436)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(24,18,24,18)
        layout.setSpacing(10)
        top=QHBoxLayout()
        top.addWidget(label('连接监控','title'))
        top.addStretch()
        self.status=label('','marked')
        top.addWidget(self.status)
        layout.addLayout(top)
        self.summary=label('','status')
        layout.addWidget(self.summary)
        self.grid=LaneGrid()
        layout.addWidget(self.grid,0,Qt.AlignmentFlag.AlignHCenter)
        legend=QHBoxLayout()
        self.counts={}
        for key,name in NAMES.items():
            dot=label('●')
            dot.setStyleSheet('color:'+COLORS[key])
            legend.addWidget(dot)
            self.counts[key]=label(name+' 0','hint')
            legend.addWidget(self.counts[key],1)
        layout.addLayout(legend)
        self.recovery=label('','now')
        layout.addWidget(self.recovery)
        hint=label('每格代表一路分片请求，灰色为空闲。悬停查看速度和进度。关闭窗口后后台监控继续运行。','hint')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        close=QPushButton('关闭')
        close.clicked.connect(self.close)
        layout.addWidget(close)
        self.begin(256)
        self.status.setText('等待下载')

    def present(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def begin(self,cap):
        self.status.setText('准备连接')
        self.peak=0
        self.summary.setText(f'并发上限 {cap} 路')
        self.grid.populate([],cap)
        for key,name in NAMES.items():
            self.counts[key].setText(name+' 0')
        self.recovery.setText('停滞重调度 0 次    ·    总重试 0 次')
        self.adjustSize()

    def sample(self,data):
        if 'lanes' not in data:
            return
        rows=data['lanes']
        self.peak=max(self.peak,len(rows))
        self.grid.populate(rows,data['cap'])
        counts=Counter(r['state'] for r in rows)
        self.status.setText('尾段监控' if data['tail'] else '实时监控')
        self.summary.setText(f"活动 {len(rows)} 路    ·    目标 {data['limit']} 路    ·    上限 {data['cap']} 路")
        for key,name in NAMES.items():
            self.counts[key].setText(f'{name} {counts[key]}')
        self.recovery.setText(f"停滞重调度 {data['rescues']} 次    ·    总重试 {data['retries']} 次")

    def finish(self,status):
        self.status.setText(status)
        self.summary.setText(f'最近一次下载 · 采样峰值 {self.peak} 路')
