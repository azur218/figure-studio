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
QSplitter::handle {background:#dce3de;} QStatusBar {background:#edf2ef;}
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

class Studio(LibraryUI,QMainWindow):
    def __init__(self):
        super().__init__()
        light_theme(QApplication.instance())
        for filename in ("msyh.ttc","msyhbd.ttc"):
            font_path=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/filename
            if font_path.exists(): QFontDatabase.addApplicationFont(str(font_path))
        QApplication.instance().setFont(QFont("Microsoft YaHei",10))
        self.setWindowTitle("科研绘图助手"); self.resize(1350,845); self.setMinimumSize(940,630)
        self.df=None; self.path=""; self.sheet=0; self.types={}; self.spec=None; self.derived=None
        self.figure=None; self.source=""; self.candidates=[]; self.sample=True; self.ready=False
        self.api_path=ROOT/"settings.json"; self.prefs={"base":DEFAULT_BASE,"model":DEFAULT_MODEL}
        if self.api_path.is_file():
            try:
                saved=json.loads(self.api_path.read_text("utf8"))
                if saved.get("base") and saved.get("model"): self.prefs={k:saved[k] for k in ("base","model")}
            except (ValueError,OSError): pass
        self.api_key=session_key(self.prefs["base"]); self.init_library()
        main=QWidget(); self.setCentralWidget(main); row=QHBoxLayout(main); row.setContentsMargins(0,0,0,0); row.setSpacing(0)
        rail=QFrame(); rail.setObjectName("rail"); rail.setFixedWidth(163); side=QVBoxLayout(rail); side.setContentsMargins(12,22,12,15)
        side.addWidget(label("科研绘图助手","brand")); side.addSpacing(22); self.stack=QStackedWidget(); self.nav=[]
        for i,name in enumerate(("模板图库","AI 选图","绘图编辑")):
            b=button(name,lambda i=i:self.goto(i)); b.setCheckable(True); b.setObjectName("nav"); self.nav.append(b); side.addWidget(b)
        side.addStretch()
        for name,fn in [("模型接口",self.api_settings),("绘图环境",self.dependencies)]:
            b=button(name,fn); b.setObjectName("nav"); side.addWidget(b)
        row.addWidget(rail); row.addWidget(self.stack,1)
        self.timer=QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(320); self.timer.timeout.connect(self.redraw)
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
        bar=QHBoxLayout(); self.search=QLineEdit(); self.search.setPlaceholderText("搜索图名或研究问题"); self.family=combo(["全部类别"]+GROUPS)
        self.amount=label("","muted"); bar.addWidget(self.search,2); bar.addWidget(self.family); bar.addWidget(self.amount); v.addLayout(bar)
        self.data_info=label("当前使用示例数据","muted"); b=QHBoxLayout(); b.addWidget(self.data_info,1)
        b.addWidget(button("导入数据",self.import_file)); b.addWidget(button("描述需求，让 AI 推荐",lambda:self.goto(1),True)); v.addLayout(b)
        b.insertWidget(2,button("管理数据表",self.manage_sources))
        self.cards=Gallery(); self.cards.setViewMode(QListView.ViewMode.IconMode); self.cards.setResizeMode(QListView.ResizeMode.Adjust)
        self.cards.setMovement(QListView.Movement.Static); self.cards.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.cards.setSpacing(7); self.cards.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        v.addWidget(self.cards,1); self.search.textChanged.connect(self.fill_gallery); self.family.currentTextChanged.connect(self.fill_gallery); self.fill_gallery()
    def fill_gallery(self):
        self.cards.clear(); text=self.search.text().strip().lower(); group=self.family.currentText()
        for k,s in CAT.items():
            if group!="全部类别" and group!=s["family"] or text not in (s["name"]+s["question"]+k).lower(): continue
            item=QListWidgetItem(); item.setSizeHint(QSize(225,223)); self.cards.addItem(item)
            card=QFrame(); card.setObjectName("card"); v=QVBoxLayout(card); v.setContentsMargins(10,5,10,8); v.setSpacing(2)
            v.addWidget(preview_image(k,197,97)); v.addWidget(label(s["family"]+" · 示例数据","muted"))
            v.addWidget(label(s["name"],"section")); v.addWidget(label(s["question"])); v.addStretch()
            v.addWidget(button("查看模板",lambda k=k:self.detail(k)))
            card.mouseReleaseEvent=lambda event,k=k:self.detail(k) if event.button()==Qt.MouseButton.LeftButton else None
            self.cards.setItemWidget(item,card)
        self.amount.setText(f"{self.cards.count()} / 50 张")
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
        row.addWidget(button("用我的数据绘图",actual,True))
        def offline():
            dlg.accept()
            if self.tables or self.import_file():self.manual_source(k)
        row.addWidget(button("手动选表",offline)); dlg.exec()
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
    def edit_types(self):
        if self.df is None: self.import_file(); return
        types=self.schema_dialog(self.df,self.types)
        if types is not None:
            self.types=types; self.reset_candidates()
            if self.spec and not self.sample: self.open_editor(self.spec["id"],False)
            self.goto(1)
    def ai_page(self):
        w,v=page(); self.stack.addWidget(w); v.addWidget(label("描述你的研究问题","heading"))
        bar=QHBoxLayout(); self.ai_data=label("尚未导入数据","muted"); bar.addWidget(self.ai_data,1); bar.addWidget(button("导入数据",self.import_file)); bar.addWidget(button("管理数据表",self.manage_sources)); v.addLayout(bar)
        self.goal=QPlainTextEdit(); self.goal.setPlaceholderText("例如：我想知道模拟和实测相差多少，哪个生育阶段偏差最大？"); self.goal.setMaximumHeight(68); v.addWidget(self.goal)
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
            self.prefs={"base":url.text().strip(),"model":model.text().strip()}
            self.api_key=key.text().strip() or session_key(self.prefs["base"])
            self.api_path.write_text(json.dumps(self.prefs,ensure_ascii=False),encoding="utf8")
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
        w,v=page(); self.stack.addWidget(w); self.editor_title=label("绘图编辑","heading"); v.addWidget(self.editor_title)
        row=QHBoxLayout(); self.current_data=label("","muted"); row.addWidget(self.current_data,1)
        def change_data():
            k=self.spec["id"]
            if self.import_file():self.route(k)
        row.addWidget(button("换数据",change_data)); row.addWidget(button("AI 生成初稿",lambda:self.model_request("draft"))); v.addLayout(row)
        split=QSplitter(Qt.Orientation.Horizontal); v.addWidget(split,1)
        self.viewer=QTabWidget(); preview=QWidget(); self.preview_box=QVBoxLayout(preview); self.preview_box.setContentsMargins(3,3,3,3)
        self.viewer.addTab(preview,"预览"); src=QWidget(); vb=QVBoxLayout(src)
        self.code=QPlainTextEdit(); self.code.setReadOnly(True); self.code.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.code.setFont(QFont("Consolas",9)); vb.addWidget(self.code); vb.addWidget(button("复制完整源码",lambda:QApplication.clipboard().setText(self.source)))
        self.viewer.addTab(src,"完整源码"); split.addWidget(self.viewer)
        self.controls=QWidget(); self.form=QFormLayout(self.controls); self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        a=scroll(self.controls); a.setMinimumWidth(290); split.addWidget(a); split.setStretchFactor(0,3); split.setSizes([760,335])
        self.stats=label("","muted"); v.addWidget(self.stats)
        row=QHBoxLayout(); v.addLayout(row); row.addStretch(); self.save_py=button("导出 .py",lambda:self.save(True)); self.save_img=button("导出图片及源码",lambda:self.save(False),True)
        row.addWidget(self.save_py); row.addWidget(self.save_img)
    def open_editor(self,k,sample,fields=None,derived=None,opts=None):
        self.ready=False; self.timer.stop(); self.spec=CAT[k]; self.sample=sample; self.derived=derived
        self.active_df=demo_data(k) if sample else self.df
        if self.active_df is None: self.error("请先导入数据。"); return
        self.active_types=inferred(self.active_df) if sample else dict(self.types)
        self.nav[2].setEnabled(True); self.goto(2)
        self.current_data.setText("示例数据" if sample else self.source_caption(self.active_ids) or self.data_info.text())
        self.editor_title.setText(self.spec["name"]); self.viewer.setCurrentIndex(0)
        self.build_form(fields or (demo_fields(self.spec) if sample else mapping(self.spec,self.active_types)),opts or default_settings(self.spec))
        self.ready=True; self.redraw(initial=True)
    def build_form(self,fields,o):
        while self.form.rowCount(): self.form.removeRow(0)
        self.field_widgets={}; self.opt_widgets={}; types=dict(self.active_types)
        self.form.addRow(label("字段映射","section"))
        if self.derived:
            types[self.derived["name"]]="数值"; self.form.addRow(label(self.formula(self.derived),"muted"))
        for r in self.spec["roles"]:
            choices=[n for n,t in types.items() if t==TYPES[r] or (self.spec["id"] in ("scatter","reg") and r in "xy" and t=="日期")]
            if r=="m":
                w=QListWidget(); w.setMaximumHeight(110); w.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
                for n in choices:
                    item=QListWidgetItem(n,w); item.setFlags(item.flags()|Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(CHECK.Checked if n in fields.get(r,[]) else CHECK.Unchecked)
                w.itemChanged.connect(self.dirty)
            else:
                w=combo([""]+choices); w.setCurrentText(fields.get(r,"")); w.currentTextChanged.connect(self.dirty)
            self.field_widgets[r]=w; self.form.addRow(ROLES[r],w)
        self.form.addRow(button("设置派生差值列",self.derive))
        self.form.addRow(label("图形与文字","section"))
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
        for key,name in [("title","标题"),("xlabel","X 轴"),("ylabel","Y 轴"),("note","图注")]: entry(key,name)
        check("legend","显示图例"); entry("legend_names","图例名（以 | 分隔）")
        choice("palette","学术色板",list(PALETTES)); self.color=o["color"]
        self.color_btn=button(self.color or "选择主色",self.pick_color); self.form.addRow("自定义颜色",self.color_btn)
        cm=choice("cmap","连续色图",["viridis","plasma","inferno","cividis","coolwarm","RdBu_r","rainbow"])
        gradient=QLabel(); gradient.setFixedHeight(12); self.form.addRow("",gradient)
        def grad(name):
            colors=[mpl.colors.to_hex(mpl.colormaps[name](i/6)) for i in range(7)]
            stops=", ".join(f"stop:{i/6:.3f} {c}" for i,c in enumerate(colors))
            gradient.setStyleSheet("background:qlineargradient(x1:0,y1:0,x2:1,y2:0,"+stops+");")
        grad(cm.currentText()); cm.currentTextChanged.connect(grad)
        w=QSlider(Qt.Orientation.Horizontal); w.setRange(2,60); w.setValue(round(o["lw"]*10))
        self.opt_widgets["lw"]=w; w.valueChanged.connect(self.dirty); self.form.addRow("线宽（0.2–6 pt）",w)
        number("fontsize","字号（pt）",6,28); number("width","图宽（英寸）",2,18); number("height","图高（英寸）",2,18)
        self.limits=[]
        for n,value in zip(("X 下限","X 上限","Y 下限","Y 上限"),o["limits"]):
            w=QLineEdit("" if value is None else str(value)); w.setPlaceholderText("自动"); w.textChanged.connect(self.dirty)
            self.limits.append(w); self.form.addRow(n,w)
        if k in ("band","categorical"): choice("error","误差范围",list(TITLES))
        if k=="decompose": number("period","季节周期",2,366)
        if k in ("hist","hist_kde","marg_hist","pairs"): number("bins","直方图区间数",2,150)
        if k in ("cluster","dendro"): check("standardize","聚类前按列标准化")
        if k=="corr": choice("corr","相关系数",["pearson","spearman","kendall"])
        if k in ("scatter","reg","bubble","count"): check("identity","显示 1:1 参考线")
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
            self.open_editor(self.spec["id"],self.sample,fields,item,self.options())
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
        o["color"]=self.color; o["limits"]=[float(w.text()) if w.text().strip() else None for w in self.limits]
        if any(x is not None and not math.isfinite(x) for x in o["limits"]): raise ValueError("坐标范围需要有限数值。")
        return o
    def dirty(self,*_):
        if self.ready:
            self.figure=None; self.source=""; self.save_py.setEnabled(False); self.save_img.setEnabled(False); self.code.clear(); self.timer.start()
    def redraw(self,initial=False):
        if not self.ready: return
        self.timer.stop()
        clear_layout(self.preview_box); self.figure=None; self.source=""; self.code.clear()
        try:
            fields=self.fields(); o=self.options()
            def prepare_editor():
                progress("准备编辑器预览",0,2,self.spec["name"])
                fig,n=render(self.active_df,self.spec,fields,o,self.derived)
                progress("准备编辑器预览",1,2,"生成独立复绘源码")
                source=source_for(self.spec,fields,o,self.derived,"" if self.sample else self.path,self.sheet,sources=self.refs())
                progress("准备编辑器预览",2,2,self.spec["name"])
                return fig,n,source
            fig,n,source=run_job(self,"准备编辑器",prepare_editor) if initial else prepare_editor()
            self.preview_box.addWidget(FigurePreview(fig))
            self.figure=fig; self.source=source; self.code.setPlainText(source)
            self.stats.setText(f"有效观测 {n}/{len(self.active_df)}   ·   "+method(self.spec,o))
        except Cancelled:
            self.stats.setText("预览准备已中止。调整字段或参数可重新绘图。")
        except Exception as exc:
            self.preview_box.addWidget(label("请检查当前字段或参数","section")); self.preview_box.addWidget(label(str(exc))); self.preview_box.addStretch()
            self.stats.setText("当前配置尚未生成结果。")
        self.save_img.setEnabled(self.figure is not None); self.save_py.setEnabled(bool(self.source))
    def save(self,only_code):
        if not self.source or self.figure is None: return
        name=self.spec["name"]; folder=Path(self.path).parent if self.path and not self.sample else ROOT/"exports"
        folder.mkdir(exist_ok=True)
        filters="Python 源码 (*.py)" if only_code else "PNG 图片 (*.png);;PDF 矢量图 (*.pdf);;SVG 矢量图 (*.svg)"
        path,selected=QFileDialog.getSaveFileName(self,"导出",str(folder/name),filters)
        if not path: return
        ext=selected.split("*.")[-1].split(")")[0]; dest=Path(path)
        if not dest.suffix: dest=dest.with_suffix("."+ext)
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
