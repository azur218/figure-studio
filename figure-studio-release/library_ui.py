"""Folder picker, local source inventory, and background selection for the Qt workbench."""
from copy import deepcopy
from time import monotonic
from pathlib import Path
from PySide6.QtCore import QDir,QThread,Qt,QTimer
from PySide6.QtGui import QColor,QPalette
from PySide6.QtWidgets import (QAbstractItemView,QDialog,QDialogButtonBox,QFileSystemModel,
    QHBoxLayout,QHeaderView,QLabel,QLineEdit,QListView,QPushButton,QTableWidget,
    QTableWidgetItem,QVBoxLayout,QWidget,QPlainTextEdit,QProgressBar)
from activity import Activity,Cancelled,checkpoint,meter,progress,tracking
from library import (FORMATS,discover,classify,choose,audit,materialize,stamp,scoped_tables)
from engine import load_table,default_settings
from drawing import render
from workflow import CAT

def light_theme(app):
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    palette=QPalette()
    roles={"Window":"#f5f6f3","WindowText":"#172e30","Base":"#ffffff","AlternateBase":"#edf3f0",
           "Text":"#172e30","Button":"#f6f8f7","ButtonText":"#173633","Highlight":"#185f56",
           "HighlightedText":"#ffffff","PlaceholderText":"#536561","ToolTipBase":"#fffbea","ToolTipText":"#192e29",
           "BrightText":"#ffffff","Link":"#125b79","Light":"#ffffff","Mid":"#aebdb8","Dark":"#657570"}
    for role,color in roles.items(): palette.setColor(getattr(QPalette.ColorRole,role),QColor(color))
    for role in ("WindowText","Text","ButtonText"):
        palette.setColor(QPalette.ColorGroup.Disabled,getattr(QPalette.ColorRole,role),QColor("#626e6a"))
    app.setPalette(palette)

class Job(QThread):
    def __init__(self,fn,activity): super().__init__(); self.fn=fn; self.activity=activity; self.result=None; self.failure=None
    def run(self):
        try:
            with tracking(self.activity):
                checkpoint()
                self.result=self.fn()
                checkpoint()
        except Exception as exc: self.failure=exc

class TaskDialog(QDialog):
    def __init__(self,parent,title,state,cancellable=True):
        super().__init__(parent)
        self.state=state; self.cancellable=cancellable; self.last_detail=None; self.setWindowTitle(title); self.resize(580,320)
        box=QVBoxLayout(self)
        self.stage=QLabel(title); self.stage.setObjectName("section"); box.addWidget(self.stage)
        self.bar=QProgressBar(); box.addWidget(self.bar)
        self.sheets=QProgressBar(); self.sheets.setFormat("当前文件已读取 %v / %m 张表"); box.addWidget(self.sheets)
        self.files=QPlainTextEdit(); self.files.setReadOnly(True); box.addWidget(self.files,1)
        self.status=QLabel(); self.status.setWordWrap(True); box.addWidget(self.status)
        self.usage=QLabel(); self.usage.setWordWrap(True); box.addWidget(self.usage)
        self.usage.setToolTip("账户净扣为请求前后的官方余额差，受接口精度、入账延迟及其他收支影响；用量以接口回执为准。")
        self.stop=QPushButton("中止操作"); self.stop.clicked.connect(self.reject); box.addWidget(self.stop)
        self.stop.setVisible(cancellable)
        self.clock=QTimer(self); self.clock.timeout.connect(self.refresh); self.clock.start(150)
        self.refresh()
    def reject(self):
        if not self.cancellable: return
        self.state.cancel.set(); self.stop.setEnabled(False); self.stop.setText("正在中止…")
        self.refresh()
    def closeEvent(self,event):
        self.reject(); event.ignore()
    def refresh(self):
        s,rows=self.state.snapshot(); now=monotonic()
        self.stage.setText(s["stage"])
        self.bar.setRange(0,s["total"])
        if s["total"]:
            self.bar.setValue(s["done"]); self.bar.setFormat("已完成 %v / %m（%p%）")
        self.sheets.setVisible(bool(s["sub"]))
        if s["sub"]:
            completed,total=s["sub"]; self.sheets.setRange(0,total); self.sheets.setValue(completed)
        if self.last_detail!=s["detail"]:
            self.last_detail=s["detail"]; self.files.setPlainText(self.last_detail)
        phase=s["network"] or ("正在结束当前步骤" if self.state.cancel.is_set() else "本机处理中")
        received=f" · 已接收 {s['received']:,} 字节" if s["network"] and s["received"] else ""
        self.status.setText(f"{phase}{received} · 已用 {int(now-self.state.started)} 秒 · 距上次进展 {int(now-s['updated'])} 秒")
        self.usage.setText(meter(rows))

def run_job(parent,title,fn,cancellable=True):
    state=Activity(title); dialog=TaskDialog(parent,title,state,cancellable)
    job=Job(fn,state); job.finished.connect(dialog.accept); job.start(); dialog.exec(); job.wait()
    dialog.clock.stop(); dialog.deleteLater()
    _,rows=state.snapshot()
    if rows: parent.record_usage(rows)
    if state.cancel.is_set(): raise Cancelled()
    if job.failure: raise job.failure
    return job.result

class SourcePicker(QDialog):
    def __init__(self,parent,initial):
        super().__init__(parent); self.setWindowTitle("导入数据 · 文件夹和文件可多选"); self.resize(760,530)
        self.paths=[]; v=QVBoxLayout(self); line=QHBoxLayout(); v.addLayout(line)
        self.address=QLineEdit(); self.address.setPlaceholderText("输入本地文件夹路径，按回车打开")
        up=QPushButton("上一级"); line.addWidget(up); line.addWidget(self.address,1)
        v.addWidget(QLabel("双击进入文件夹；Ctrl 或 Shift 可同时选中多个文件夹和数据文件。"))
        self.fs=QFileSystemModel(self); self.fs.setFilter(QDir.Filter.AllDirs|QDir.Filter.Files|QDir.Filter.NoDotAndDotDot|QDir.Filter.Drives)
        self.fs.setNameFilters(["*"+s for s in sorted(FORMATS)]); self.fs.setNameFilterDisables(False)
        self.fs.setRootPath(""); self.view=QListView(); self.view.setModel(self.fs)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection); v.addWidget(self.view)
        self.view.doubleClicked.connect(self.visit); self.address.returnPressed.connect(lambda:self.navigate(self.address.text()))
        up.clicked.connect(lambda:self.navigate(str(Path(self.current).parent) if self.current and Path(self.current).parent!=Path(self.current) else ""))
        buttons=QHBoxLayout(); v.addLayout(buttons)
        for caption,action in (("导入当前文件夹",self.current_folder),("导入所选项目",self.selected),("取消",self.reject)):
            btn=QPushButton(caption); btn.setAutoDefault(False); btn.clicked.connect(action); buttons.addWidget(btn)
        self.navigate(initial)
    def navigate(self,value):
        value=value.strip().strip('"')
        if value and not Path(value).is_dir(): return
        self.current=str(Path(value).resolve()) if value else ""; self.address.setText(self.current)
        self.view.setRootIndex(self.fs.index(self.current))
    def visit(self,index):
        path=self.fs.filePath(index)
        if Path(path).is_dir(): self.navigate(path)
        else: self.selected()
    def current_folder(self):
        if self.current: self.paths=[self.current]; self.accept()
    def selected(self):
        self.paths=[self.fs.filePath(i) for i in self.view.selectedIndexes() if i.column()==0]
        if self.paths: self.accept()

class LibraryUI:
    def init_library(self):
        self.tables={}; self.active_ids=[]; self.reviewed=None
        self.last_folder="D:/"; self.goal_at_selection=""
    def pick_sources(self):
        d=SourcePicker(self,self.last_folder)
        return d.paths if d.exec() else []
    def library_label(self):
        if not self.tables: return "尚未导入数据"
        text=f"数据资料：{len({t.path for t in self.tables.values()})} 个文件 · {len(self.tables)} 张表"
        return text
    def source_caption(self,ids):
        return "、".join(self.tables[i].label for i in ids)
    def update_labels(self):
        self.data_info.setText(self.library_label()); self.ai_data.setText(self.library_label())
    def select_active(self,ids,df):
        first=self.tables[ids[0]]; self.active_ids=list(ids)
        self.df,self.path,self.sheet,self.types=df,first.path,first.sheet,dict(first.types)
    def add_data(self,roots):
        sources,issues=run_job(self,"正在本机扫描文件夹和工作表…",lambda:discover(roots,self.tables))
        if not sources:
            self.error("未找到可绘图的数据表。"+("\n"+"\n".join(issues[:5]) if issues else "")); return False
        if self.can_call() and self.allow_schema():
            sources=deepcopy(sources)
            try: run_job(self,"正在按字段整理资料…",lambda:classify(sources,self.prefs["model"],self.send_body))
            except Cancelled: raise
            except Exception as exc: issues.append("AI 分类暂不可用："+str(exc))
        if len(sources)==1:
            t=next(iter(sources.values())); frame=self.read_one(t)
        self.tables=sources; root=Path(roots[0]); self.last_folder=str(root if root.is_dir() else root.parent)
        self.clear_active(); self.update_labels()
        if len(sources)==1: self.select_active([t.key],frame)
        self.statusBar().showMessage(self.library_label()+("；需留意："+issues[0] if issues else ""))
        self.scan_issues=issues
        return True
    def read_one(self,t):
        def read():
            progress("读取本地数据表",0,1,t.label)
            frame=load_table(t.path,t.sheet)
            progress("读取本地数据表",1,1,t.label)
            return frame
        return run_job(self,"读取数据表",read)
    def clear_active(self):
        self.reset_candidates(); self.active_ids=[]; self.reviewed=None; self.goal_at_selection=""
        self.df=None; self.types={}; self.path=""; self.sheet=0
        if self.spec and not self.sample:
            self.ready=False; self.timer.stop(); self.invalidate(); self.active_df=None; self.table.clear(); self.spec=None; self.figure=None; self.source=""
            self.code.clear(); self.save_img.setEnabled(False); self.save_py.setEnabled(False)
            self.nav[2].setEnabled(False)
            if self.stack.currentIndex()==2: self.goto(1)
    def can_call(self):
        from urllib.parse import urlsplit
        return bool(self.api_key or urlsplit(self.prefs["base"]).hostname in ("localhost","127.0.0.1","::1"))
    def manage_sources(self):
        if not self.tables: self.import_file(); return
        d=QDialog(self); d.setWindowTitle("管理本次绘图使用的数据表"); d.resize(850,480); v=QVBoxLayout(d)
        v.addWidget(QLabel("勾选需要参与选图的表。双击一行可核对字段类型。"))
        items=list(self.tables.values()); grid=QTableWidget(len(items),3); grid.setHorizontalHeaderLabels(["参与","本地文件 / 工作表","字段分类"])
        grid.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch); v.addWidget(grid)
        grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for i,t in enumerate(items):
            check=QTableWidgetItem(); check.setFlags(Qt.ItemFlag.ItemIsEnabled|Qt.ItemFlag.ItemIsUserCheckable)
            check.setCheckState(Qt.CheckState.Checked); grid.setItem(i,0,check)
            item=QTableWidgetItem(t.label); item.setToolTip(t.path); grid.setItem(i,1,item)
            grid.setItem(i,2,QTableWidgetItem(t.topic or "待分类"))
        changes={}
        def edit(i,col):
            if col==0:return
            t=items[i]
            try:
                df=self.read_one(t)
                ts=self.schema_dialog(df,changes.get(t.key,t.types))
                if ts is not None: changes[t.key]=ts
            except Exception as exc:self.error(exc)
        grid.cellDoubleClicked.connect(edit)
        if getattr(self,"scan_issues",[]):
            note=QLabel(f"{len(self.scan_issues)} 条读取或分类提示"); note.setToolTip("\n".join(self.scan_issues)); v.addWidget(note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(d.accept); buttons.rejected.connect(d.reject); v.addWidget(buttons)
        if d.exec():
            self.tables={t.key:t for i,t in enumerate(items) if grid.item(i,0).checkState()==Qt.CheckState.Checked}
            for k,ts in changes.items():
                if k in self.tables: self.tables[k].types=ts; self.tables[k].topic=""
            self.clear_active(); self.update_labels()
            if len(self.tables)==1:
                t=next(iter(self.tables.values()))
                try: self.select_active([t.key],self.read_one(t))
                except Exception as exc: self.error(exc)
    def route(self,fixed=None):
        if not self.tables and not self.import_file():return
        goal=self.goal.toPlainText().strip()
        if not goal and not fixed: self.error("请描述研究问题，然后点击推荐图表。");return
        if not self.can_call():
            if not self.api_settings() or not self.can_call():
                if fixed:self.manual_source(fixed)
                return
        if not self.allow_schema():
            self.goto(1); self.error("请先核对接口并允许发送字段信息，或在图库使用本地绘图。"); return
        goal=goal or CAT[fixed]["question"]
        def work():
            model=self.prefs["model"]
            scope=scoped_tables(self.tables,goal)
            options,notes=choose(scope,model,goal,fixed,self.send_body)
            passes=audit(self.tables,options,model,goal,self.send_body)
            results=[]
            for index,p in enumerate(passes):
                try:
                    frame,_=materialize(self.tables,p)
                    spec=CAT[p["id"]]
                    progress("试绘候选图表",index,len(passes),spec["name"]+" · "+self.source_caption(p["sources"]))
                    fig,_=render(frame,spec,p["fields"],default_settings(spec),p["derived"])
                    fig.clear()
                    if len(p["sources"])==1:
                        t=scope[p["sources"][0]]
                        p["alternatives"]=[key for key,other in scope.items() if other.types==t.types]
                    results.append(p)
                except (ValueError,OSError) as exc: notes.append(str(exc))
                progress("试绘候选图表",index+1,len(passes))
            return results,notes
        try:
            items,notes=run_job(self,"正在匹配绘图数据…",work)
            if not items:raise ValueError("未找到符合当前要求的表。"+"；".join(notes[:4]))
            self.goal_at_selection=goal
            if fixed:self.use_candidate(items[0])
            else:self.show_candidates(items,notes)
        except Exception as exc:self.error(exc)
    def use_candidate(self,p):
        if not self.resolve_source(p):return
        df,_=run_job(self,"准备绘图数据",lambda:materialize(self.tables,p)); self.select_active(p["sources"],df)
        self.reviewed=self.signature(p)
        self.open_editor(p["id"],False,p["fields"],p["derived"])
    def resolve_source(self,p):
        choices=p.get("alternatives",[])
        if len(choices)<2:return True
        from PySide6.QtWidgets import QInputDialog
        names=[f"{i+1}. {self.tables[k].path}  ·  {self.tables[k].sheet}" for i,k in enumerate(choices)]
        name,ok=QInputDialog.getItem(self,"选择数据来源","这些表的字段和类型相同，请指定本次使用的表：",names,choices.index(p["sources"][0]),False)
        if not ok:return False
        chosen=choices[names.index(name)]
        if chosen!=p["sources"][0]:
            if not self.allow_schema():raise ValueError("已停止模型审查，请在图库中选用本地绘图。")
            revised={**p,"sources":[chosen]}
            run_job(self,"正在匹配绘图数据…",lambda:audit(self.tables,[revised],self.prefs["model"],self.goal_at_selection,self.send_body))
            p["sources"]=[chosen]
        p["alternatives"]=[]
        return True
    def signature(self,p):
        import json
        return json.dumps([p["id"],p["sources"],p["fields"],p["derived"]],sort_keys=True,ensure_ascii=False)
    def refs(self):
        if self.sample or len(self.active_ids)<2:return None
        return [(self.tables[i].path,self.tables[i].sheet) for i in self.active_ids]
    def review_mapping(self,k,fields,derived):
        if not self.active_ids or self.sample:return
        for i in self.active_ids:
            t=self.tables[i]
            if stamp(t.path)!=t.stamp: raise ValueError(f"{t.label} 已变更，请重新导入后输出。")
        p={"id":k,"sources":self.active_ids,"fields":fields,"derived":derived,"question":CAT[k]["question"]}
        signature=self.signature(p)
        if self.reviewed==signature:return
        if not self.can_call() or not self.allow_schema():return
        def verify():
            audit(self.tables,[p],self.prefs["model"],self.goal_at_selection or CAT[k]["question"],self.send_body)
            materialize(self.tables,p)
        run_job(self,"正在准备图表…",verify); self.reviewed=signature
    def manual_source(self,k):
        from PySide6.QtWidgets import QInputDialog
        tables=list(self.tables.values()); labels=[f"{i+1}. {t.label}" for i,t in enumerate(tables)]
        value,ok=QInputDialog.getItem(self,"手动选择本地数据","数据来源",labels,0,False)
        if ok:
            t=tables[labels.index(value)]; self.reviewed=None
            try: self.select_active([t.key],self.read_one(t)); self.open_editor(k,False)
            except Exception as exc: self.error(exc)
