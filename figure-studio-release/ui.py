import json
import os
import subprocess
import sys
from pathlib import Path
from importlib.util import find_spec
from PySide6.QtCore import Qt,QTimer,QSize
from PySide6.QtGui import QColor,QPixmap,QImage,QPainter,QFont,QFontDatabase
from PySide6.QtWidgets import *
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.backends.backend_agg import FigureCanvasAgg
from workflow import *
from catalog import GROUPS
from library_ui import LibraryUI,light_theme,run_job
from library import DEFAULT_BASE,DEFAULT_MODEL,session_key,origin,materialize
from activity import Cancelled,meter,progress,receipt_details

ALIGN=Qt.AlignmentFlag
CHECK=Qt.CheckState
STYLE="""
QWidget {font-family:"Microsoft YaHei","Microsoft YaHei UI","Segoe UI";font-size:13px;color:#273738;}
QMainWindow,QWidget#page {background:#f5f6f3;}
QFrame#rail {background:#173d3d;} QLabel#brand {color:white;font-size:21px;font-weight:700;}
QPushButton#nav {color:#e3efed;background:transparent;border:none;text-align:left;padding:10px 14px;}
QPushButton#nav:checked {background:#33605b;color:white;} QPushButton#nav:hover {background:#295551;}
QLabel#heading {font-size:25px;font-weight:700;color:#153e3b;} QLabel#section {font-size:15px;font-weight:700;}
QLabel#muted {color:#536866;} QFrame#card,QGroupBox {background:white;border:1px solid #d8e1dd;border-radius:8px;}
QGroupBox {margin-top:9px;padding:12px 5px 5px;} QGroupBox::title {subcontrol-origin:margin;left:12px;}
QPushButton {background:white;border:1px solid #bfcfc9;border-radius:5px;padding:6px 12px;}
QPushButton:hover {border-color:#3c8777;background:#edf5f1;} QPushButton#primary {background:#186b60;color:white;border:1px solid #186b60;font-weight:600;}
QPushButton:disabled {color:#97a3a0;background:#e8eeea;}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QPlainTextEdit,QListWidget,QTableWidget {background:white;border:1px solid #c8d5cf;border-radius:4px;padding:4px;}
QScrollArea {border:none;background:transparent;} QTabWidget::pane {border:1px solid #d8e1dd;background:white;}
QTabBar::tab {padding:7px 14px;background:#edf2ef;color:#273738;} QTabBar::tab:selected {background:#dcebe6;color:#16544e;}
QDialog,QMenu,QAbstractItemView,QHeaderView::section {background:#ffffff;color:#193432;}
QAbstractItemView::item:selected,QMenu::item:selected {background:#185f56;color:#fff;}
QLabel,QCheckBox,QGroupBox {color:#213936;}
QLabel#brand {color:white;}
QToolTip {background:#fffbea;color:#172e30;border:1px solid #b8c5bc;}
QSplitter::handle {background:#eef3f4;width:8px;}
QMainWindow,QWidget#page {background:#f1f5f7;}
QFrame#rail {background:#132f45;}
QPushButton#nav:checked {background:#245372;color:white;font-weight:600;}
QPushButton#nav:hover {background:#21465d;} QPushButton#nav:disabled {color:#8ba1b1;}
QLabel#heading {font-size:21px;color:#132f45;}
QTabBar::tab {background:#e6edf1;padding:8px 13px;}
QTabBar::tab:selected {color:#106258;background:white;border-top:2px solid #13887c;font-weight:600;}
QPushButton#primary:hover {background:#105449;} QPushButton#primary:disabled {background:#dae2e5;color:#768689;border-color:#cbd7da;}
QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QDoubleSpinBox:focus {border-color:#148374;}
QHeaderView::section {background:#e5eff5;padding:5px;border:0;border-bottom:1px solid #cad8de;}
QTableWidget {alternate-background-color:#f3f7fa;gridline-color:#e3ebef;}
 QStatusBar {background:#edf2ef;}
"""
def label(text,style=None,wrap=True):
    w=QLabel(text); w.setTextFormat(Qt.TextFormat.PlainText); w.setWordWrap(wrap)
    if style: w.setObjectName(style)
    return w

def button(text,fn,primary=False):
    w=QPushButton(text); w.clicked.connect(lambda _checked=False:fn())
    if primary: w.setObjectName("primary")
    return w

def page():
    w=QWidget(); w.setObjectName("page"); box=QVBoxLayout(w); box.setContentsMargins(18,14,18,12); box.setSpacing(9)
    return w,box

def combo(values):
    w=QComboBox(); w.addItems(values); return w

def scroll(w):
    a=QScrollArea(); a.setWidgetResizable(True); a.setWidget(w); return a

def clear_layout(layout):
    while layout.count():
        item=layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout(): clear_layout(item.layout())

def preview_image(k,width,height):
    pix=QPixmap(str(THUMBS/(k+".png"))); w=QLabel(); w.setAlignment(ALIGN.AlignCenter)
    if not pix.isNull(): w.setPixmap(pix.scaled(width,height,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
    return w

class FigurePreview(QWidget):
    """Scale the rendered page uniformly; changing window size never changes the plot."""
    def __init__(self,fig):
        super().__init__()
        if isinstance(fig,QImage):
            self.image=fig
            self.setMinimumSize(150,120)
            return
        canvas=FigureCanvasAgg(fig); canvas.draw()
        width,height=canvas.get_width_height()
        self.image=QImage(canvas.buffer_rgba(),width,height,width*4,QImage.Format.Format_RGBA8888).copy()
        self.setMinimumSize(150,120)
    def paintEvent(self,event):
        painter=QPainter(self); painter.fillRect(self.rect(),QColor("#f2f4f1"))
        size=self.image.size().scaled(self.size(),Qt.AspectRatioMode.KeepAspectRatio)
        box=self.rect(); box.setSize(size); box.moveCenter(self.rect().center())
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(box,self.image)

class Gallery(QListWidget):
    def resizeEvent(self,event):
        super().resizeEvent(event)
        width=self.viewport().width()-10
        n=max(1,width//231); cell=max(205,(width-2*self.spacing()*n)//n)
        for i in range(self.count()): self.item(i).setSizeHint(QSize(cell,223))

from workbench import Editor
class Studio(Editor,LibraryUI,QMainWindow):
    def __init__(self):
        super().__init__()
        light_theme(QApplication.instance())
        for filename in ("msyh.ttc","msyhbd.ttc"):
            font_path=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/filename
            if font_path.exists(): QFontDatabase.addApplicationFont(str(font_path))
        QApplication.instance().setFont(QFont("Microsoft YaHei",10))
        self.setWindowTitle("科研绘图助手"); self.setMinimumSize(940,630)
        screen=self.screen().availableGeometry()
        self.resize(min(1350,screen.width()-32),min(845,screen.height()-64))
        self.df=None; self.path=""; self.sheet=0; self.types={}; self.spec=None; self.derived=None
        self.figure=None; self.source=""; self.candidates=[]; self.sample=True; self.ready=False
        self.api_path=ORIGINAL/"settings.json"; self.prefs={"base":DEFAULT_BASE,"model":DEFAULT_MODEL}
        if self.api_path.is_file():
            try:
                saved=json.loads(self.api_path.read_text("utf8"))
                if saved.get("base") and saved.get("model"): self.prefs={k:saved[k] for k in ("base","model")}
            except (ValueError,OSError): pass
        self.api_key=session_key(self.prefs["base"]); self.init_library()
        main=QWidget(); self.setCentralWidget(main); row=QVBoxLayout(main); row.setContentsMargins(0,0,0,0); row.setSpacing(0)
        rail=QFrame(); rail.setObjectName("rail"); rail.setFixedHeight(56); side=QHBoxLayout(rail); side.setContentsMargins(16,7,16,7)
        side.addWidget(label("科研绘图助手","brand",False)); side.addSpacing(22); self.stack=QStackedWidget(); self.nav=[]
        for i,name in enumerate(("模板图库","AI 选图","绘图编辑")):
            b=button(name,lambda i=i:self.goto(i)); b.setCheckable(True); b.setObjectName("nav"); self.nav.append(b); side.addWidget(b)
        side.addStretch()
        for name,fn in [("打开方案",self.open_plan),("批量导出",self.batch_export),("模型接口",self.api_settings),("绘图环境",self.dependencies)]:
            b=button(name,fn); b.setObjectName("nav"); side.addWidget(b)
        row.addWidget(rail); row.addWidget(self.stack,1)
        self.timer=QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(320); self.timer.timeout.connect(self.schedule)
        self.gallery_page(); self.ai_page(); self.editor_page(); self.nav[2].setEnabled(False); self.goto(0)
        self.receipts=[]; self.meter_label=button("用量与扣款",lambda:self.show_text("本次会话 · API 用量与扣款",receipt_details(self.receipts)))
        self.meter_label.setToolTip("本次启动累计。已回报 token 来自模型接口；账户净扣来自 DeepSeek 请求前后的余额差，可能包含其他程序的收支。")
        self.statusBar().addPermanentWidget(self.meter_label)
        self.statusBar().showMessage("本地绘图环境已就绪")
    def goto(self,i):
        self.stack.setCurrentIndex(i)
        for j,b in enumerate(self.nav): b.setChecked(i==j)
    def record_usage(self,rows):
        self.receipts.extend(rows); self.meter_label.setText(meter(self.receipts))
    def error(self,msg):
        if isinstance(msg,Cancelled): self.statusBar().showMessage(str(msg)); return
        QMessageBox.warning(self,"科研绘图助手",str(msg))
    def gallery_page(self):
        w,v=page(); self.stack.addWidget(w); v.addWidget(label("科研图表库","heading"))
        bar=QHBoxLayout(); self.search=QLineEdit(); self.search.setClearButtonEnabled(True); self.search.setPlaceholderText("搜索图名或研究问题"); self.family=combo(["全部类别"]+GROUPS)
        self.amount=label("","muted"); bar.addWidget(self.search,2); bar.addWidget(self.family); bar.addWidget(self.amount); v.addLayout(bar)
        self.data_info=label("当前使用示例数据","muted"); b=QHBoxLayout(); b.addWidget(self.data_info,1)
        b.addWidget(button("导入数据",self.import_file,True)); b.addWidget(button("AI 推荐",lambda:self.goto(1))); v.addLayout(b)
        b.insertWidget(2,button("管理数据表",self.manage_sources))
        self.cards=Gallery(); self.cards.setViewMode(QListView.ViewMode.IconMode); self.cards.setResizeMode(QListView.ResizeMode.Adjust)
        self.cards.setMovement(QListView.Movement.Static); self.cards.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.cards.setSpacing(7); self.cards.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        v.addWidget(self.cards,1); self.search.textChanged.connect(self.fill_gallery); self.family.currentTextChanged.connect(self.fill_gallery); self.fill_gallery()
    def fill_gallery(self):
        aliases={"time":"折线图 趋势图","multi_time":"多组折线图 分组折线图","bar":"柱状图 条形图","categorical":"误差棒 均值","box_pts":"箱线图 散点","reg":"拟合 回归 1:1 验证","corr":"相关性 热力图"}
        self.cards.clear(); text=self.search.text().strip().lower(); group=self.family.currentText()
        for k,s in CAT.items():
            if group!="全部类别" and group!=s["family"] or text not in (s["name"]+s["question"]+k+aliases.get(k,"")).lower(): continue
            item=QListWidgetItem(); item.setSizeHint(QSize(225,223)); self.cards.addItem(item)
            card=QFrame(); card.setObjectName("card"); v=QVBoxLayout(card); v.setContentsMargins(10,5,10,8); v.setSpacing(2)
            v.addWidget(preview_image(k,197,97)); v.addWidget(label(s["family"]+" · 示例数据","muted"))
            v.addWidget(label(s["name"],"section")); v.addWidget(label(s["question"])); v.addStretch()
            actions=QHBoxLayout()
            actions.addWidget(button("查看模板",lambda k=k:self.detail(k)))
            actions.addWidget(button("本地绘图",lambda k=k:self.local_chart(k)))
            v.addLayout(actions)
            card.mouseReleaseEvent=lambda event,k=k:self.detail(k) if event.button()==Qt.MouseButton.LeftButton else None
            self.cards.setItemWidget(item,card)
        self.amount.setText(f"{self.cards.count()} / {len(CAT)} 张" if self.cards.count() else "无匹配，试试清空搜索或选择全部类别")
    def detail(self,k):
        spec=CAT[k]; dlg=QDialog(self); dlg.setWindowTitle(spec["name"]); dlg.resize(600,460); v=QVBoxLayout(dlg)
        v.addWidget(label(spec["name"],"heading")); v.addWidget(label(spec["question"]))
        fig,_=render(demo_data(k),spec,demo_fields(spec),default_settings(spec))
        v.addWidget(FigureCanvasQTAgg(fig),1)
        v.addWidget(label("示例数据   ·   所需字段："+"、".join(ROLES[r] for r in spec["roles"]),"muted"))
        row=QHBoxLayout(); v.addLayout(row)
        def edit(sample): dlg.accept(); self.open_editor(k,sample)
        row.addWidget(button("用示例编辑",lambda:edit(True)))
        def actual():
            dlg.accept()
            self.route(k)
        row.addWidget(button("AI 匹配字段",actual))
        def offline():
            dlg.accept()
            self.local_chart(k)
        row.addWidget(button("本地绘图",offline,True)); dlg.exec()
    def import_file(self):
        paths=self.pick_sources()
        if not paths: return False
        try:
            return self.add_data(paths)
        except Exception as exc: self.error(exc); return False
    def schema_dialog(self,df,types):
        d=QDialog(self); d.setWindowTitle("核对本地数据结构"); d.resize(500,460); v=QVBoxLayout(d)
        v.addWidget(label(f"{len(df)} 行 · {len(types)} 列 · {df.duplicated().sum()} 条重复记录 · {df.isna().sum().sum()} 个缺失单元格"))
        table=QTableWidget(len(types),3); table.setHorizontalHeaderLabels(["列名","字段类型","缺失数"]); table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers); v.addWidget(table); rows={}
        for i,(name,typ) in enumerate(types.items()):
            t=combo(["类别","数值","日期"]); t.setCurrentText(typ); rows[name]=t; table.setItem(i,0,QTableWidgetItem(name))
            table.setCellWidget(i,1,t); table.setItem(i,2,QTableWidgetItem(str(df[name].isna().sum())))
        b=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel); b.accepted.connect(d.accept); b.rejected.connect(d.reject); v.addWidget(b)
        return {n:t.currentText() for n,t in rows.items()} if d.exec() else None
    def change_source(self):
        k=self.spec["id"]
        if not self.tables:
            self.local_chart(k);return
        choices=["导入新表…"]+[f"{i+1}. {t.label}" for i,t in enumerate(self.tables.values())]
        choice,ok=QInputDialog.getItem(self,"换数据","选择来源",choices,0,False)
        if not ok:return
        if choice==choices[0]:
            previous=set(self.tables)
            if not self.import_file():return
            added=list(self.tables.keys()-previous)
            if len(added)!=1:
                self.local_chart(k);return
            t=self.tables[added[0]]
        else:t=list(self.tables.values())[choices.index(choice)-1]
        try:
            frame=self.read_one(t)
            self.reviewed=None
            self.select_active([t.key],frame)
            self.open_editor(k,False)
        except Exception as exc:self.error(exc)

    def edit_types(self):
        types=self.schema_dialog(self.df,self.types)
        if types is None or self.types==types:return
        try:options=self.options()
        except ValueError as exc:self.error(exc);return
        self.types=types
        for key in self.active_ids:
            self.tables[key].types=dict(types)
            self.tables[key].topic=""
        self.reviewed=None
        self.reset_candidates()
        self.open_editor(self.spec["id"],False,self.fields(),self.derived,options)

    def ai_page(self):
        w,v=page(); self.stack.addWidget(w); v.setSpacing(6)
        bar=QHBoxLayout(); bar.addWidget(label("研究问题","heading",False)); self.ai_data=label("尚未导入数据","muted"); bar.addWidget(self.ai_data,1); bar.addWidget(button("导入数据",self.import_file)); bar.addWidget(button("管理数据表",self.manage_sources)); v.addLayout(bar)
        self.cloud_ok=QCheckBox("本次会话允许模型接口在导入、推荐与导出核查时接收表名、字段和需求，可能产生费用")
        v.addWidget(self.cloud_ok)
        self.goal=QPlainTextEdit(); self.goal.setPlaceholderText("例如：我想知道模拟和实测相差多少，哪个生育阶段偏差最大？"); self.goal.setMaximumHeight(54); v.addWidget(self.goal)
        row=QHBoxLayout(); row.addWidget(label("AI 按需求和字段结构选表；原始记录和文件路径保留在本机。","muted"),1)
        row.addWidget(button("推荐图表",lambda:self.model_request("recommend"),True)); v.addLayout(row)
        line=QHBoxLayout(); self.reply_info=label("","section",False); line.addWidget(self.reply_info,1)
        self.notes_button=button("查看整理结果",lambda:self.show_text("资料整理结果",self.result_notes))
        line.addWidget(self.notes_button); self.notes_button.hide(); v.addLayout(line)
        pane=QWidget(); self.candidate_box=QHBoxLayout(pane); self.candidate_box.setContentsMargins(0,0,0,0)
        self.candidate_box.setAlignment(ALIGN.AlignLeft); v.addWidget(scroll(pane),1)
    def show_text(self,title,text):
        dialog=QDialog(self); dialog.setWindowTitle(title); dialog.resize(680,460)
        layout=QVBoxLayout(dialog); content=QPlainTextEdit(); content.setReadOnly(True); content.setPlainText(text)
        layout.addWidget(content,1); layout.addWidget(button("关闭",dialog.accept)); dialog.exec()
    def candidate_detail(self,p):
        fields="\n".join(ROLES[r]+"："+str(name) for r,name in p["fields"].items())
        return "\n\n".join(x for x in (p["question"],p["reason"],self.source_caption(p.get("sources",[])),
                                       fields,self.formula(p["derived"]) if p["derived"] else "") if x)
    def reset_candidates(self):
        self.candidates=[]; self.result_notes=""; clear_layout(self.candidate_box); self.reply_info.clear(); self.notes_button.hide()
    def api_settings(self):
        d=QDialog(self); d.setWindowTitle("模型接口"); f=QFormLayout(d); d.setMinimumWidth(490)
        url=QLineEdit(self.prefs["base"]); url.setPlaceholderText("https://服务地址/v1"); model=QLineEdit(self.prefs["model"])
        key=QLineEdit(self.api_key); key.setEchoMode(QLineEdit.EchoMode.Password)
        original=origin(self.prefs["base"])
        def change_provider(address):
            if origin(address)!=original and key.text()==self.api_key: key.clear()
        url.textChanged.connect(change_provider)
        f.addRow("兼容 API 基础地址",url); f.addRow("模型名称",model); f.addRow("API Key（仅本次会话）",key)
        b=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel); b.accepted.connect(d.accept); b.rejected.connect(d.reject); f.addRow(b)
        if d.exec():
            if not url.text().strip() or not model.text().strip():
                self.error("请填写服务地址与模型名称。"); return False
            self.cloud_ok.setChecked(False)
            self.prefs={"base":url.text().strip(),"model":model.text().strip()}
            self.api_key=key.text().strip() or session_key(self.prefs["base"])
            try:self.api_path.write_text(json.dumps(self.prefs,ensure_ascii=False),encoding="utf8")
            except OSError:self.statusBar().showMessage("接口设置仅本次会话有效，原设置目录不可写。")
            return True
        return False
    def send_body(self,body):
        return ask(self.prefs["base"],self.api_key,body)
    def model_request(self,mode):
        if mode=="recommend" and self.tables:
            self.route(); return
        if mode=="recommend" and self.df is None:
            self.route(); return
        if self.df is None or (mode=="draft" and self.sample): self.error("请先选择自己的本地数据，再调用模型。"); return
        if mode=="recommend" and not self.goal.toPlainText().strip(): self.goal.setFocus(); self.error("请先描述研究问题。"); return
        if not all(self.prefs.values()) and not self.api_settings(): return
        if not all(self.prefs.values()): self.error("请填写服务地址和模型名。"); return
        spec=self.spec if mode=="draft" else None
        try:
            body=request_body(mode,self.prefs["model"],self.goal.toPlainText().strip(),self.types,spec,
                              self.options() if spec else None,self.fields() if spec else None,self.derived if spec else None)
        except ValueError as exc: self.error(exc); return
        d=QDialog(self); d.resize(660,520); d.setWindowTitle("核对即将发送的请求"); v=QVBoxLayout(d)
        v.addWidget(label("发送至 "+self.prefs["base"]+" · "+self.prefs["model"],"section"))
        v.addWidget(label("描述会原样发送。若含有隐私内容，返回上一步修改。"))
        box=QPlainTextEdit(json.dumps(body,indent=2,ensure_ascii=False)); box.setReadOnly(True); v.addWidget(box)
        row=QHBoxLayout(); row.addWidget(button("返回",d.reject)); row.addWidget(button("确认发送",d.accept,True)); v.addLayout(row)
        if not d.exec(): return
        def draft():
            progress("请求模型生成绘图方案",0,1,self.prefs["model"])
            answer=self.send_body(body)
            progress("读取模型回复",1,1)
            return answer
        try:
            answer=run_job(self,"生成绘图方案",draft)
            result=parse_response(answer,mode,self.types,spec)
            if mode=="recommend": self.show_candidates(*result)
            else:
                candidate,style=result
                self.review_mapping(candidate["id"],candidate["fields"],candidate["derived"])
                self.open_editor(candidate["id"],False,candidate["fields"],candidate["derived"],{**self.options(),**style})
        except Exception as exc: self.error(exc)
    def show_candidates(self,items,notes):
        self.reset_candidates(); self.candidates=items
        self.reply_info.setText(f"{len(items)} 种候选画法")
        sections=["\n".join(notes)] if notes else []
        for p in items:
            s=CAT[p["id"]]; card=QFrame(); card.setObjectName("card"); card.setMinimumWidth(224); card.setMaximumWidth(560); v=QVBoxLayout(card)
            v.setContentsMargins(8,7,8,7); v.setSpacing(4)
            heading=QHBoxLayout(); heading.addWidget(label(s["name"],"section"),1)
            details=button("详情",lambda p=p:self.show_text(CAT[p["id"]]["name"],self.candidate_detail(p)))
            details.setToolTip("查看推荐理由、完整字段及计算公式"); heading.addWidget(details); v.addLayout(heading)
            img=preview_image(p["id"],212,175); img.setMinimumHeight(155); v.addWidget(img,3)
            caption=label("示例数据","muted"); v.addWidget(caption)
            sections.append(s["name"]+"\n"+self.candidate_detail(p))
            summary=QPlainTextEdit(); summary.setReadOnly(True); summary.setPlainText(p["question"]+"\n"+p["reason"])
            summary.setMinimumHeight(42); summary.setMaximumHeight(60); v.addWidget(summary,1)
            prev=QPushButton("用我的数据预览")
            def actual(_=False,p=p,v=v,img=img,caption=caption,prev=prev):
                try:
                    if p.get("sources"):
                        if not self.resolve_source(p):return
                    def draw():
                        data=materialize(self.tables,p)[0] if p.get("sources") else self.df
                        spec=CAT[p["id"]]; progress("绘制本地预览",0,1,spec["name"])
                        result=render(data,spec,p["fields"],default_settings(spec),p["derived"])
                        progress("绘制本地预览",1,1,spec["name"]); return result
                    fig,n=run_job(self,"绘制本地预览",draw)
                    canvas=FigurePreview(fig); canvas.setMinimumHeight(155)
                    index=v.indexOf(img); v.removeWidget(img); img.hide(); img.deleteLater(); v.insertWidget(index,canvas,3)
                    caption.setText(f"我的数据 · {n} 条有效观测")
                    prev.setEnabled(False)
                except Exception as exc: self.error(exc)
            prev.clicked.connect(actual)
            def enter(p=p):
                try:
                    if p.get("sources"): self.use_candidate(p)
                    else: self.open_editor(p["id"],False,p["fields"],p["derived"])
                except Exception as exc: self.error(exc)
            actions=QHBoxLayout(); actions.setSpacing(3); actions.addWidget(prev); actions.addWidget(button("进入编辑器",enter,True)); v.addLayout(actions)
            self.candidate_box.addWidget(card,1)
        self.result_notes="\n\n".join(sections); self.notes_button.setVisible(bool(sections))
    @staticmethod
    def formula(d): return f"{d['name']} ＝ {d['left']} − {d['right']}（正值表示前者更大）"

    def editor_page(self):
        w,v=page(); self.stack.addWidget(w)
        row=QHBoxLayout()
        self.editor_title=label("绘图编辑","heading",False)
        row.addWidget(self.editor_title)
        self.current_data=label("","muted")
        row.addWidget(self.current_data,1)
        self.undo_btn=button("撤销",lambda:self.step(-1))
        self.redo_btn=button("重做",lambda:self.step(1))
        self.undo_btn.setToolTip("Ctrl+Z")
        self.redo_btn.setToolTip("Ctrl+Y")
        for b in [self.undo_btn,self.redo_btn,button("重置参数",lambda:self.style_action("重置")),
                  button("换数据",self.change_source),
                  button("AI 初稿",lambda:self.model_request("draft"))]:row.addWidget(b)
        v.addLayout(row)
        split=QSplitter(Qt.Orientation.Horizontal); v.addWidget(split,1)
        self.viewer=QTabWidget(); preview=QWidget(); self.preview_box=QVBoxLayout(preview); self.preview_box.setContentsMargins(3,3,3,3)
        self.viewer.addTab(preview,"预览"); src=QWidget(); vb=QVBoxLayout(src)
        self.code=QPlainTextEdit(); self.code.setReadOnly(True); self.code.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.code.setFont(QFont("Consolas",9)); vb.addWidget(self.code)
        self.copy_source=button("复制完整源码",lambda:QApplication.clipboard().setText(self.source))
        vb.addWidget(self.copy_source)
        self.table=QTableWidget()
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.viewer.addTab(self.table,"原始数据")
        self.viewer.addTab(src,"复绘源码"); split.addWidget(self.viewer)
        self.tabs=QTabWidget(); self.forms=[]
        for name in ("字段","样式","坐标","版面"):
            pane=QWidget(); form=QFormLayout(pane)
            form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            form.setContentsMargins(13,14,13,14)
            form.setVerticalSpacing(10)
            self.forms.append(form)
            self.tabs.addTab(scroll(pane),name)
        self.tabs.setMinimumWidth(310)
        split.addWidget(self.tabs); split.setStretchFactor(0,3); split.setSizes([900,352])
        split.setChildrenCollapsible(False)
        self.stats=label("","muted"); v.addWidget(self.stats)
        row=QHBoxLayout(); v.addLayout(row)
        self.paste_btn=button("粘贴样式",lambda:self.style_action("粘贴"))
        self.paste_btn.setEnabled(False)
        row.addWidget(button("复制样式",lambda:self.style_action("复制")))
        row.addWidget(self.paste_btn)
        row.addStretch()
        self.plan_btn=button("保存方案",self.save_plan)
        self.save_py=button("导出 .py",lambda:self.save(True))
        self.save_img=button("导出图片及源码",lambda:self.save(False),True)
        for b,key in [(self.plan_btn,"Ctrl+S"),(self.save_py,"导出独立复绘脚本"),(self.save_img,"Ctrl+E · PNG / PDF / SVG")]:
            b.setToolTip(key); row.addWidget(b)
        self.setup_editor(w)
    def open_editor(self,k,sample,fields=None,derived=None,opts=None):
        self.ready=False; self.timer.stop(); self.invalidate(); self.history=[]; self.index=-1; self.tabs.setCurrentIndex(0); self.spec=CAT[k]; self.sample=sample; self.derived=derived
        self.active_df=demo_data(k) if sample else self.df
        if self.active_df is None: self.error("请先导入数据。"); return
        self.active_types=inferred(self.active_df) if sample else dict(self.types)
        self.nav[2].setEnabled(True); self.goto(2)
        caption="示例数据" if sample else self.source_caption(self.active_ids) or self.data_info.text()
        self.current_data.setToolTip(caption)
        self.current_data.setText(self.current_data.fontMetrics().elidedText(caption,Qt.TextElideMode.ElideMiddle,240))
        self.editor_title.setText(self.spec["name"]); self.viewer.setCurrentIndex(0)
        self.show_table()
        self.build_form(fields or (demo_fields(self.spec) if sample else mapping(self.spec,self.active_types)),{**default_settings(self.spec),**(opts or {})})
        self.ready=True; self.redraw(initial=True)
    def build_form(self,fields,o):
        for form in self.forms:
            while form.rowCount():
                row=form.takeRow(0)
                for item in (row.labelItem,row.fieldItem):
                    if item and item.widget():
                        old=item.widget()
                        old.blockSignals(True)
                        old.hide()
                        old.deleteLater()
        self.form=self.forms[0]
        self.field_widgets={}; self.opt_widgets={}; types=dict(self.active_types)
        self.form.addRow(label("字段映射","section"))
        if self.derived:
            types[self.derived["name"]]="数值"; self.form.addRow(label(self.formula(self.derived),"muted"))
        if self.spec["id"] in ("time","multi_time"):
            axis=QCheckBox("使用数值横轴（同一横坐标取均值）")
            axis.setChecked(o["numeric_x"]); self.form.addRow(axis)
            self.opt_widgets["numeric_x"]=axis; axis.toggled.connect(self.toggle_axis)
        for r in self.spec["roles"]:
            choices=[n for n,t in types.items() if t==("数值" if r=="t" and o["numeric_x"] else TYPES[r]) or (self.spec["id"] in ("scatter","reg") and r in "xy" and t=="日期")]
            if r=="m":
                w=QListWidget(); w.setMaximumHeight(110); w.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
                for n in choices:
                    item=QListWidgetItem(n,w); item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(CHECK.Checked if n in fields.get(r,[]) else CHECK.Unchecked)
                w.itemChanged.connect(self.dirty)
            else:
                w=combo([""]+choices); w.setCurrentText(fields.get(r,"")); w.currentTextChanged.connect(self.dirty)
            self.field_widgets[r]=w; self.form.addRow("横轴数值" if r=="t" and o["numeric_x"] else ROLES[r],w)
        self.form.addRow(button("设置派生差值列",self.derive))
        if not self.sample:
            self.form.addRow(button("核对字段类型与缺失值",self.edit_types))

        def entry(key,name):
            w=QLineEdit(o[key]); self.opt_widgets[key]=w; self.form.addRow(name,w); w.textChanged.connect(self.dirty)
        def choice(key,name,items):
            w=combo(items); w.setCurrentText(o[key]); self.opt_widgets[key]=w; self.form.addRow(name,w); w.currentTextChanged.connect(self.dirty); return w
        def check(key,name):
            w=QCheckBox(name); w.setChecked(o[key]); self.opt_widgets[key]=w; self.form.addRow(w); w.toggled.connect(self.dirty)
        def number(key,name,lo,hi):
            w=QDoubleSpinBox() if isinstance(o[key],float) else QSpinBox(); w.setRange(lo,hi); w.setValue(o[key])
            if isinstance(w,QDoubleSpinBox): w.setSingleStep(.2)
            self.opt_widgets[key]=w; self.form.addRow(name,w); w.valueChanged.connect(self.dirty)
        k=self.spec["id"]
        self.form=self.forms[3]
        self.form.addRow(label("标题与标注","section"))
        entry("title","标题"); entry("note","图注")
        self.form.addRow(label("可在文字中使用数学表达式，例如 $R^2$。","muted"))
        check("legend","显示图例"); entry("legend_names","图例名（用 | 分隔）")
        choice("legend_loc","图例位置",["best","upper right","upper left","lower right","lower left","center right","center left"])
        self.form.addRow(label("输出尺寸","section"))
        number("width","图宽（英寸）",2,18); number("height","图高（英寸）",2,18)
        number("dpi","分辨率（dpi）",72,1200)
        output=label("","muted")
        def pixels():
            width,height,dpi=[self.opt_widgets[key].value() for key in ("width","height","dpi")]
            output.setText(f"PNG 约 {round(width*dpi)} × {round(height*dpi)} px")
        for key in ("width","height","dpi"):self.opt_widgets[key].valueChanged.connect(pixels)
        pixels();self.form.addRow(output)
        self.form=self.forms[1]
        self.form.addRow(label("快速套用","section"))
        self.form.addRow(button("论文单栏",lambda:self.style_action("论文")),button("汇报 PPT",lambda:self.style_action("汇报")))
        self.form.addRow(label("颜色与字体","section"))
        palette=choice("palette","学术色板",list(PALETTES)); self.color=o["color"]
        swatches=QLabel();swatches.setFixedHeight(15); self.form.addRow("",swatches)
        def refresh(name):
            colors=PALETTES[name]
            stops=", ".join(f"stop:{(i+dx)/len(colors):.5f} {c}" for i,c in enumerate(colors) for dx in (0,.999))
            swatches.setStyleSheet("background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"+stops+");")
        palette.currentTextChanged.connect(refresh); refresh(o["palette"])
        self.color_btn=button(self.color or "选择主色",self.pick_color)
        self.form.addRow(self.color_btn,button("恢复色板主色",self.reset_color))
        cm=choice("cmap","连续色图",["viridis","plasma","inferno","cividis","coolwarm","RdBu_r","rainbow"])
        gradient=QLabel(); gradient.setFixedHeight(12); self.form.addRow("",gradient)
        def grad(name):
            colors=[mpl.colors.to_hex(mpl.colormaps[name](i/6)) for i in range(7)]
            stops=", ".join(f"stop:{i/6:.3f} {c}" for i,c in enumerate(colors))
            gradient.setStyleSheet("background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"+stops+");")
        grad(cm.currentText()); cm.currentTextChanged.connect(grad)
        if k not in ("corr","cluster","count","calendar"):
            self.form.setRowVisible(cm,False);self.form.setRowVisible(gradient,False)
        choice("font","字体",["Microsoft YaHei","SimHei","SimSun","Arial","Times New Roman","DejaVu Sans"])
        number("fontsize","字号（pt）",6,28)
        if k in ("reg","time","multi_time","peaks","dual","band"):
            choice("line_style","线型",["-","--","-.",":"])
        if k in ("time","multi_time","dual","band","peaks"):check("show_points","标记数据点")
        if k in ("scatter","reg","marg_box","marg_hist","jitter","strip","box_pts","categorical","count","bubble","time","multi_time","dual","band","peaks"):
            choice("marker","点形状",["o","s","^","v","D","P","X"])
            number("point_size","点面积（pt²）",1,500)
            if k not in ("time","multi_time","dual","band","peaks","count"):
                number("alpha","不透明度",.05,1.)
                self.opt_widgets["alpha"].setSingleStep(.05)
        if k in ("scatter","reg","count","bubble","div_lolli","lollipop","div_area","slope","dumbbell","density","hist_kde","box","box_pts","andrews","parallel","categorical","decompose","multi_time","season","time","peaks","dual","band"):
            number("lw","线宽（pt）",.2,6.)
        self.form=self.forms[2]
        self.form.addRow(label("轴标题与刻度","section"))
        entry("xlabel","X 轴"); entry("ylabel","Y 轴")
        check("grid","水平网格线"); check("frame","四边细框")
        number("axis_width","轴宽（pt）",.1,3.)
        number("tick_angle","X 刻度旋转（°）",-90,90)
        self.form.addRow(label("显示范围 · 留空自动计算","section"))
        self.limits=[]
        for n,value in zip(("X 下限","X 上限","Y 下限","Y 上限"),o["limits"]):
            w=QLineEdit("" if value is None else str(value)); w.setPlaceholderText("自动"); w.textChanged.connect(self.dirty)
            self.limits.append(w); self.form.addRow(n,w)
        self.form=self.forms[0]
        self.form.addRow(label("图表说明","section"))
        if k in ("band","categorical"): choice("error","误差范围",list(TITLES))
        if k=="decompose": number("period","季节周期",2,366)
        if k in ("hist","hist_kde","marg_hist","pairs"): number("bins","直方图区间数",2,150)
        if k in ("cluster","dendro"): check("standardize","聚类前按列标准化")
        if k=="corr": choice("corr","相关系数",["pearson","spearman","kendall"])
        if k in ("scatter","reg","bubble","count"): check("identity","显示 1:1 参考线")
        self.form.addRow(label(self.spec["question"],"muted"))
        self.form.addRow(label("在「版面」修改标题、图例与导出尺寸。","muted"))
        self.base_options=dict(o)
    def pick_color(self):
        c=QColorDialog.getColor(QColor(self.color or "#177b79"),self,"图形主色")
        if c.isValid(): self.color=c.name(); self.color_btn.setText(self.color); self.dirty()
    def derive(self):
        cols=[n for n,t in self.active_types.items() if t in ("数值","日期")]
        if len(cols)<2: self.error("至少需要两个数值字段或两个日期字段。"); return
        d=QDialog(self); d.setWindowTitle("派生差值"); f=QFormLayout(d); name=QLineEdit("差值"); a=combo(cols); b=combo(cols); b.setCurrentIndex(1)
        if self.derived:
            name.setText(self.derived["name"]); a.setCurrentText(self.derived["left"]); b.setCurrentText(self.derived["right"])
        f.addRow("新列名",name); f.addRow("被减数",a); f.addRow("减数",b)
        f.addRow(label("新列 = 被减数 − 减数；正值表示前者较大。两个日期相减的单位为天。"))
        f.addRow(button("应用公式",d.accept,True))
        if d.exec():
            item={"name":name.text().strip(),"left":a.currentText(),"right":b.currentText()}
            if not item["name"] or item["name"] in self.active_types or item["left"]==item["right"] or self.active_types[item["left"]]!=self.active_types[item["right"]]: self.error("请指定新的列名，并选择两个不同且同类型的字段。"); return
            fields=self.fields()
            if "y" in fields: fields["y"]=item["name"]
            try:self.restore(fields,self.options(),item)
            except ValueError as exc:self.error(exc)
    def fields(self):
        return {r:([w.item(i).text() for i in range(w.count()) if w.item(i).checkState()==CHECK.Checked] if r=="m" else w.currentText()) for r,w in self.field_widgets.items()}
    def options(self):
        o=dict(self.base_options)
        for k,w in self.opt_widgets.items():
            if isinstance(w,QLineEdit): val=w.text()
            elif isinstance(w,QCheckBox): val=w.isChecked()
            elif isinstance(w,QComboBox): val=w.currentText()
            elif isinstance(w,QSlider): val=w.value()/10
            else: val=w.value()
            o[k]=val
        o["color"]=self.color
        try:o["limits"]=[float(w.text()) if w.text().strip() else None for w in self.limits]
        except ValueError:raise ValueError("坐标上下限请填写数字，留空可自动设定。")
        if any(x is not None and not math.isfinite(x) for x in o["limits"]): raise ValueError("坐标范围需要有限数值。")
        return o
    def save(self,only_code):
        if not self.source or self.figure is None: return
        name=self.spec["name"]; folder=Path(self.path).parent if self.path and not self.sample else ORIGINAL/"exports"
        try:folder.mkdir(exist_ok=True)
        except OSError:folder=Path.home()
        filters="Python 源码 (*.py)" if only_code else "PNG 图片 (*.png);;PDF 矢量图 (*.pdf);;SVG 矢量图 (*.svg)"
        path,selected=QFileDialog.getSaveFileName(self,"导出",str(folder/name),filters)
        if not path: return
        ext=selected.split("*.")[-1].split(")")[0]; dest=Path(path)
        if not dest.suffix:
            dest=dest.with_suffix("."+ext)
            if dest.exists() and QMessageBox.question(self,"替换文件",f"{dest.name} 已存在，是否覆盖？")!=QMessageBox.StandardButton.Yes:return
        if dest.suffix.lower() not in ((".py",) if only_code else (".png",".pdf",".svg")): self.error("请使用所选图片或源码的扩展名。"); return
        try:
            self.review_mapping(self.spec["id"],self.fields(),self.derived)
            if only_code: dest.write_text(self.source,encoding="utf8")
            else:
                if dest.with_suffix(".py").exists() and QMessageBox.question(self,"替换配套源码","同名 .py 已存在，是否覆盖？")!=QMessageBox.StandardButton.Yes: return
                o=self.options(); fields=self.fields()
                src=source_for(self.spec,fields,o,self.derived,"" if self.sample else self.path,self.sheet,dest.suffix[1:].lower(),self.refs())
                run_job(self,"导出图片与复绘源码",lambda:export_pair(dest,self.figure,src),cancellable=False)
            self.statusBar().showMessage(f"已导出：{dest}")
        except Exception as exc: self.error(exc)
    def dependencies(self):
        pkgs=["matplotlib","pandas","seaborn","scipy","statsmodels","openpyxl","xlrd","squarify","joypy","pywaffle","calmap"]
        missing=[p for p in pkgs if find_spec(p) is None]
        if not missing: QMessageBox.information(self,"绘图环境","全部绘图依赖均已安装。\n"+sys.executable); return
        cmd=[sys.executable,"-m","pip","install",*missing]
        if QMessageBox.question(self,"补充依赖","缺少："+"、".join(missing)+"\n"+subprocess.list2cmdline(cmd)+"\n现在安装？")==QMessageBox.StandardButton.Yes:
            proc=QProgressDialog("正在安装所选绘图依赖…",None,0,0,self)
            from PySide6.QtCore import QProcess
            job=QProcess(self); job.finished.connect(proc.accept); job.start(cmd[0],cmd[1:])
            if not job.waitForStarted(): self.error(job.errorString()); return
            proc.exec(); job.waitForFinished(-1)
            if job.exitCode(): self.error("安装失败，请检查网络。")
            else: self.statusBar().showMessage("依赖已安装。")


