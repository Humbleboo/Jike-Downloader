"""Non-modal, session-only diagnostics for the current or last download."""
import asyncio
from PySide6.QtCore import Qt,QObject,QRunnable,QThreadPool,Signal,QTime
from PySide6.QtWidgets import QDialog,QFrame,QGridLayout,QLabel,QVBoxLayout,QPushButton,QHBoxLayout
from quality import run,report,eligible,recommend
from PySide6.QtWidgets import QPlainTextEdit,QApplication
from threading import Event


class ProbeSignals(QObject):
    ready=Signal(object)
    progress=Signal(str)


class ProbeJob(QRunnable):
    def __init__(self,deep,chosen):
        super().__init__()
        self.deep=deep
        self.chosen=chosen
        self.stop=Event()
        self.signals=ProbeSignals()

    async def monitor(self):
        task=asyncio.create_task(run(self.deep,self.chosen,self.signals.progress.emit))
        while not task.done():
            if self.stop.is_set():
                task.cancel()
                await asyncio.gather(task,return_exceptions=True)
                return None
            await asyncio.sleep(.15)
        return task.result()

    def run(self):
        try:
            result=asyncio.run(self.monitor())
        except Exception:
            result=None
        self.signals.ready.emit(result)

PROXY={'proxy':'使用显式代理','none':'未匹配显式代理','disabled':'已禁用显式代理','unknown':'无法判断'}


def speed(rate):
    if rate is None:
        return '—'
    for unit in ('B/s','KiB/s','MiB/s','GiB/s'):
        if rate<1024 or unit=='GiB/s':
            return f'{rate:.1f} {unit}'
        rate/=1024


class NetworkPanel(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('即刻 · 网络诊断')
        self.setFixedWidth(456)
        layout=QVBoxLayout(self)
        layout.setContentsMargins(24,22,24,22)
        layout.setSpacing(12)
        def label(text,role=''):
            w=QLabel(text)
            w.setObjectName(role)
            w.setTextFormat(Qt.TextFormat.PlainText)
            return w
        layout.addWidget(label('网络诊断','title'))
        row=QHBoxLayout()
        self.check=QPushButton('快速检测')
        self.deep=QPushButton('深度测速')
        self.deep.setObjectName('primary')
        self.check.clicked.connect(lambda:self.run_probe(False))
        self.deep.clicked.connect(lambda:self.run_probe(True))
        row.addWidget(self.check)
        row.addWidget(self.deep)
        layout.addLayout(row)
        self.check_state=label('快速检测无需登录，不读取文件。','marked')
        layout.addWidget(self.check_state)
        self.help=label('深度测速优先使用网盘选中的大文件，否则自动选择。最高 256 路，读取约 122.3 MiB，不保存文件。','hint')
        self.help.setWordWrap(True)
        layout.addWidget(self.help)
        self.result=QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setStyleSheet('QPlainTextEdit{background:transparent;border:0;}')
        self.result.setFixedHeight(305)
        self.result.hide()
        layout.addWidget(self.result)
        self.copy=QPushButton('复制质量报告')
        self.copy.clicked.connect(lambda:QApplication.clipboard().setText(self.result.toPlainText()))
        self.copy.hide()
        layout.addWidget(self.copy)
        self.switch=QPushButton('查看上次下载统计')
        self.switch.clicked.connect(self.toggle_report)
        self.switch.hide()
        layout.addWidget(self.switch)
        self.details=QFrame()
        layout.addWidget(self.details)
        layout=QVBoxLayout(self.details)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(10)
        self.state=label('','marked')
        layout.addWidget(self.state)
        frame=QFrame()
        frame.setObjectName('card')
        grid=QGridLayout(frame)
        grid.setContentsMargins(16,15,16,15)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        self.values={}
        for i,(key,title) in enumerate([
            ('effective','平均有效速度'),('proxy','当前下载路径'),
            ('connect','建连耗时'),('first_byte','首字节耗时'),
            ('timeouts','超时率'),('retries','重试率'),
            ('attempts','已结束的分片请求'),('reused','连接复用次数'),
            ('limit','并发目标 / 上限'),('range_size','最近分片大小')]):
            row,col=divmod(i,2)
            grid.addWidget(label(title,'hint'),row*2,col)
            value=label('—','now')
            grid.addWidget(value,row*2+1,col)
            self.values[key]=value
        for col in (0,1):
            grid.setColumnStretch(col,1)
        layout.addWidget(frame)
        self.note=label('','status')
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        hint=label('耗时显示最近 512 次采样的中位数。超时率和重试率均按已结束的分片请求计算。显式代理状态无法判断 TUN 是否接管流量。','hint')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        close=QPushButton('关闭')
        close.clicked.connect(self.close)
        footer=QHBoxLayout()
        lanes=QPushButton('连接监控')
        lanes.clicked.connect(parent.lanes.present)
        footer.addWidget(lanes)
        footer.addWidget(close)
        self.layout().addLayout(footer)
        self.details.hide()
        self.idle_hint=label('入口延迟不能代表文件下载速度。显式代理状态无法判断 TUN 是否接管流量。下载开始后会自动显示传输指标。','hint')
        self.idle_hint.setWordWrap(True)
        self.layout().insertWidget(self.layout().count()-1,self.idle_hint)
        self.job=None
        self.state.clear()

    def toggle_report(self):
        show=self.result.isHidden()
        self.result.setVisible(show)
        self.copy.setVisible(show)
        self.idle_hint.setVisible(show)
        self.details.setVisible(not show)
        self.switch.setText('查看上次下载统计' if show else '返回质量报告')
        self.adjustSize()

    def run_probe(self,deep=False):
        if self.job:
            self.job.stop.set()
            self.deep.setEnabled(False)
            self.check_state.setText('正在停止…')
            return
        w=self.parent()
        chosen=None
        if deep and not w.local and w.selected():
            selection=w.selected()
            if len(selection)!=1 or not eligible(selection[0]):
                self.check_state.setText('请单选一个 ≥64 MiB 的文件或取消选择')
                return
            chosen=(w.owner,selection[0].copy())
        self.details.hide()
        self.idle_hint.show()
        self.switch.hide()
        self.copy.hide()
        self.result.hide()
        self.check.setEnabled(False)
        self.deep.setText('停止检测')
        self.check_state.setText('正在检测…')
        self.job=ProbeJob(deep,chosen)
        self.job.signals.ready.connect(self.show_probe)
        self.job.signals.progress.connect(self.check_state.setText)
        QThreadPool.globalInstance().start(self.job)

    def show_probe(self,data):
        stopped=self.job and self.job.stop.is_set()
        self.job=None
        busy=getattr(self.parent().worker,'op',None)=='download'
        self.check.setEnabled(not busy)
        self.deep.setEnabled(not busy)
        self.deep.setText('深度测速')
        stamp=QTime.currentTime().toString('HH:mm:ss')
        if data is None or stopped:
            self.check_state.setText(('已停止' if stopped else '检测失败，请检查代理和网络')+' · '+stamp)
            if self.state.text():
                self.show_download()
            return
        count=len(data['codes'])
        total=count+len(data['errors'])
        cap=recommend(data['deep']['rounds']) if 'deep' in data else None
        title=f'推荐 {cap} 路' if cap else '深度测速报告' if 'deep' in data else f'质量报告 · 收到响应 {count}/{total}'
        self.check_state.setText(f'{title} · {stamp}')
        self.result.setPlainText(report(data))
        self.result.show()
        self.copy.show()
        self.details.hide()
        self.switch.setVisible(bool(self.state.text()))
        self.switch.setText('查看上次下载统计')
        self.adjustSize()

    def show_download(self):
        if self.details.isHidden():
            self.idle_hint.hide()
            self.details.show()
            self.adjustSize()

    def begin(self,state='正在获取下载链接'):
        if self.job:
            self.job.stop.set()
        self.switch.hide()
        self.check.setEnabled(False)
        self.deep.setEnabled(False)
        self.result.hide()
        self.copy.hide()
        self.check_state.setText('下载中，自动采集实时数据')
        self.show_download()
        self.state.setText(state)
        for value in self.values.values():
            value.setText('—')
        self.note.setText('下载开始后自动采样，无需额外测速。')

    def present(self):
        self.show()
        self.raise_()
        self.activateWindow()

    def finish(self,status):
        if not self.job:
            self.check.setEnabled(True)
            self.deep.setEnabled(True)
            if self.result.isHidden():
                self.check_state.setText('可进行空闲检测')
        self.state.setText('最近一次下载 · '+status)
        self.note.setText('有效速度仅统计本次写入的完整分片，不含旧断点和重复流量。'
                          if self.values['attempts'].text() not in ('0','—') else '本次没有已结束的分片请求。')

    def sample(self,data):
        self.show_download()
        v=self.values
        if self.state.text()!='传输结束 · 正在校验文件':
            self.state.setText('正在采样 · 每秒更新')
        v['effective'].setText(speed(data['effective']))
        v['proxy'].setText(PROXY[data['proxy']])
        if 'limit' in data:
            mode='智能' if data['adaptive'] else '固定'
            v['limit'].setText(f"{mode} {data['limit']} / {data['cap']}")
            mode='动态' if data['dynamic'] else '固定'
            v['range_size'].setText(f"{mode} {data['range_size']/1024:g} KiB")
        for key in ('connect','first_byte'):
            v[key].setText('—' if data[key] is None else f"{data[key]:.1f} ms")
        n=data['attempts']
        for key in ('attempts','reused'):
            v[key].setText(str(data[key]))
        for key in ('timeouts','retries'):
            count=data[key]
            v[key].setText(f'{count/n:.1%}  ·  {count} 次' if n else '—')
        self.note.setText('有效速度仅统计本次已写入的完整分片，排除旧断点和重复流量。'
                          if data['saved'] else '等待完整分片写入。接收中的数据暂不计入有效速度。')
