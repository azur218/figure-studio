"""Local editor state, project files and serialized Matplotlib previews."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt,QTimer,QSaveFile,QIODevice
from PySide6.QtGui import QImage,QShortcut,QKeySequence
from matplotlib.backends.backend_agg import FigureCanvasAgg
from workflow import *
from library import Table,stamp
from library_ui import run_job
from activity import Cancelled

STYLE_KEYS="palette color cmap lw fontsize width height dpi font frame grid axis_width tick_angle point_size alpha marker line_style legend_loc show_points".split()

def paint_chart(df,spec,state,path,sheet,refs):
    fields,o,d=state
    with RENDER_LOCK:
        fig,n=render(df,spec,fields,o,d)
        fig.set_dpi(min(200,max(100,1440/o['width'])))
        canvas=FigureCanvasAgg(fig)
        canvas.draw()
        w,h=canvas.get_width_height()
        image=QImage(canvas.buffer_rgba(),w,h,w*4,QImage.Format.Format_RGBA8888).copy()
        source=source_for(spec,fields,o,d,path,sheet,sources=refs)
        return fig,n,image,source,method(spec,o)

class Editor:
    def allow_schema(self):
        from urllib.parse import urlsplit
        return self.cloud_ok.isChecked() or urlsplit(self.prefs["base"]).hostname in ("localhost","127.0.0.1","::1")

    def local_chart(self,k):
        if not self.tables and not self.import_file():return
        if len(self.tables)==1 and self.df is not None:self.open_editor(k,False)
        else:self.manual_source(k)

    def setup_editor(self,w):
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="chart")
        self.poll=QTimer(self)
        self.poll.setInterval(40)
        self.poll.timeout.connect(self.finish_preview)
        self.revision=0
        self.job=self.pending=self.style_buffer=None
        self.history=[]
        self.index=-1
        for key,action in [("Ctrl+Z",self.undo_btn.click),("Ctrl+Y",self.redo_btn.click),
                           ("Ctrl+S",self.plan_btn.click),("Ctrl+E",self.save_img.click),("F5",self.redraw)]:
            shortcut=QShortcut(QKeySequence(key),w)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)

    def show_table(self):
        df=self.active_df
        self.table.clear()
        rows=min(len(df),200)
        cols=min(len(df.columns),60)
        self.table.setRowCount(rows)
        self.table.setColumnCount(cols)
        self.table.setHorizontalHeaderLabels(list(map(str,df.columns[:cols])))
        for i,row in enumerate(df.iloc[:rows,:cols].itertuples(index=False,name=None)):
            for j,value in enumerate(row):
                self.table.setItem(i,j,QTableWidgetItem("—" if pd.isna(value) else str(value)))
        self.viewer.setTabText(1,f"原表 {rows}/{len(df)} 行 · {cols}/{len(df.columns)} 列")
        self.table.resizeColumnsToContents()
        for i in range(cols):self.table.setColumnWidth(i,min(260,max(92,self.table.columnWidth(i))))

    def invalidate(self):
        self.revision+=1
        self.pending=None
        self.figure=None
        self.source=""
        self.code.clear()
        for b in (self.save_py,self.save_img,self.plan_btn,self.copy_source):b.setEnabled(False)

    def dirty(self,*_):
        if not self.ready:return
        self.invalidate()
        self.timer.start()
        self.stats.setText("参数已更改，正在更新预览…")
        self.undo_btn.setEnabled(bool(self.history))
        self.redo_btn.setEnabled(False)

    def snapshot(self):
        return deepcopy((self.fields(),self.options(),self.derived))

    def capture(self):
        state=self.snapshot()
        if not self.history or self.history[self.index]!=state:
            self.history=(self.history[:self.index+1]+[state])[-51:]
            self.index=len(self.history)-1
        self.undo_btn.setEnabled(self.index>0)
        self.redo_btn.setEnabled(self.index<len(self.history)-1)
        return (self.active_df,self.spec,state,"" if self.sample else self.path,self.sheet,self.refs())

    def step(self,direction):
        if not self.history:return
        if direction<0:
            try:self.capture()
            except ValueError:direction=0
        self.index=max(0,min(len(self.history)-1,self.index+direction))
        self.restore(*self.history[self.index])

    def restore(self,fields,o,derived):
        self.ready=False
        self.derived=derived
        self.build_form(fields,o)
        self.ready=True
        self.dirty()
        self.schedule()

    def toggle_axis(self,checked):
        if not self.ready:return
        try:fields,o,d=self.snapshot()
        except ValueError as exc:
            w=self.opt_widgets["numeric_x"]
            w.blockSignals(True); w.setChecked(not checked); w.blockSignals(False)
            self.error(exc);return
        fields["t"]=next((n for n,t in self.active_types.items() if t==("数值" if checked else "日期") and n!=fields.get("y")),"")
        self.restore(fields,o,d)

    def style_action(self,mode):
        try:fields,o,d=self.snapshot()
        except ValueError as exc:self.error(exc);return
        if mode=="复制":
            self.style_buffer={k:o[k] for k in STYLE_KEYS}
            self.paste_btn.setEnabled(True)
            self.statusBar().showMessage("已复制样式，可在其他图表粘贴。",5000)
            return
        if mode=="粘贴":o.update(self.style_buffer)
        elif mode=="重置":
            o={**default_settings(self.spec),"numeric_x":o["numeric_x"]}
        elif mode=="论文":
            o.update(width=3.54,height=2.72,fontsize=8,dpi=600,lw=1.1,frame=True,axis_width=.65,palette="藏青",color="",point_size=14)
        elif mode=="汇报":
            o.update(width=8.,height=5.,fontsize=15,dpi=300,lw=2.,frame=True,axis_width=1.,palette="色盲友好",color="",point_size=44)
        self.restore(fields,o,d)

    def reset_color(self):
        self.color=""
        self.color_btn.setText("选择主色")
        self.dirty()

    def schedule(self):
        if not self.ready:return
        self.timer.stop()
        self.invalidate()
        try:self.pending=(self.revision,self.capture())
        except Exception as exc:self.failure(exc);return
        self.stats.setText("正在绘图…")
        self.finish_preview()

    def finish_preview(self):
        if self.job:
            rev,future=self.job
            if not future.done():return
            self.job=None
            if self.ready and rev==self.revision:
                try:self.present(future.result())
                except Exception as exc:self.failure(exc)
        if self.pending and self.ready:
            rev,args=self.pending
            self.pending=None
            self.job=(rev,self.pool.submit(paint_chart,*args))
            self.poll.start()
        else:self.poll.stop()

    def redraw(self,initial=False):
        if not self.ready:return
        self.timer.stop()
        self.invalidate()
        try:
            args=self.capture()
            result=run_job(self,"准备编辑器",lambda:paint_chart(*args)) if initial else paint_chart(*args)
            self.present(result)
        except Exception as exc:self.failure(exc)

    def present(self,result):
        from ui import clear_layout,FigurePreview
        fig,n,image,source,description=result
        clear_layout(self.preview_box)
        self.preview_box.addWidget(FigurePreview(image))
        self.figure=fig
        self.source=source
        self.code.setPlainText(source)
        skipped=len(self.active_df)-n
        self.stats.setText(f"有效记录 {n} / {len(self.active_df)}"+(f"   ·   未参与 {skipped}" if skipped else "")+"   ·   "+description)
        for b in (self.save_py,self.save_img,self.plan_btn,self.copy_source):b.setEnabled(True)

    def failure(self,exc):
        from ui import label,button,clear_layout
        clear_layout(self.preview_box)
        self.preview_box.addStretch()
        self.preview_box.addWidget(label("请检查字段和参数","section"))
        self.preview_box.addWidget(label(str(exc) or "预览已取消"))
        self.preview_box.addWidget(button("重新绘制",self.schedule))
        self.preview_box.addStretch()
        self.stats.setText("当前配置无法导出。修改参数后会自动重绘。")

    def closeEvent(self,event):
        self.timer.stop()
        self.poll.stop()
        self.pool.shutdown(wait=False,cancel_futures=True)
        super().closeEvent(event)

    def save_plan(self):
        if not self.figure:return
        path,_=QFileDialog.getSaveFileName(self,"保存绘图方案",self.spec["name"]+".figplan","绘图方案 (*.figplan)")
        if not path:return
        try:
            if not path.lower().endswith(".figplan"):
                path+=".figplan"
                if Path(path).exists() and QMessageBox.question(self,"替换方案","同名方案已存在，是否覆盖？")!=QMessageBox.StandardButton.Yes:return
            sources=[]
            if not self.sample:
                for key in self.active_ids:
                    t=self.tables[key]
                    if stamp(t.path)!=t.stamp:raise ValueError("原表已更改，请重新导入。")
                    sources.append(dict(path=t.path,sheet=t.sheet,types=t.types,stamp=t.stamp))
            data=json.dumps(dict(version=1,chart=self.spec["id"],state=self.snapshot(),sources=sources),ensure_ascii=False,allow_nan=False,indent=2).encode()
            f=QSaveFile(path)
            if not f.open(QIODevice.OpenModeFlag.WriteOnly) or f.write(data)!=len(data) or not f.commit():
                raise OSError(f.errorString())
            self.statusBar().showMessage("已保存方案（只引用原表） "+path)
        except Exception as exc:self.error(exc)

    def open_plan(self):
        path,_=QFileDialog.getOpenFileName(self,"打开绘图方案","","绘图方案 (*.figplan)")
        if not path:return
        try:
            k,fields,o,d,tables,df=run_job(self,"核对原表与字段",lambda:read_plan(path))
            if tables:
                self.clear_active()
                self.tables.update(tables)
                self.select_active(list(tables),df)
                self.update_labels()
            self.open_editor(k,not tables,fields,d,o)
        except Exception as exc:self.error("无法打开方案。"+str(exc))

    def batch_export(self):
        paths,_=QFileDialog.getOpenFileNames(self,"选择一个或多个已保存的绘图方案","","绘图方案 (*.figplan)")
        if not paths:return
        parent=QFileDialog.getExistingDirectory(self,"选择图集保存位置（自动新建目录）")
        if not parent:return
        try:
            folder=run_job(self,"批量绘图",lambda:export_book(paths,parent))
            self.statusBar().showMessage(f"已导出 {len(paths)} 幅图及合并 PDF   {folder}")
        except Exception as exc:self.error(exc)


def read_plan(path):
    data=json.loads(Path(path).read_text("utf8"))
    k=data["chart"]
    fields,o,d=data["state"]
    defaults=default_settings(CAT[k])
    if data["version"]!=1 or set(o)!=set(defaults) or set(fields)!=set(CAT[k]["roles"]):
        raise ValueError("方案格式不兼容。")
    if any(type(o[key])!=type(value) for key,value in defaults.items()) or len(o["limits"])!=4:
        raise ValueError("方案中的参数类型有误。")
    tables={}
    for src in data["sources"]:
        t=Table(**src)
        t.stamp=tuple(t.stamp)
        if not Path(t.path).drive.endswith(":") or stamp(t.path)!=t.stamp:
            raise ValueError("本地原表已变更或移动，请重新导入并核对字段。")
        tables[t.key]=t
    df=load_sources([(t.path,t.sheet) for t in tables.values()]) if tables else demo_data(k)
    if any(stamp(t.path)!=t.stamp for t in tables.values()):raise ValueError("读取期间数据已变化。")
    prepare(df,CAT[k],fields,d,o["numeric_x"])
    return k,fields,o,d,tables,df


def export_book(paths,parent):
    from matplotlib.backends.backend_pdf import PdfPages
    from activity import checkpoint,progress
    folder=Path(parent)/datetime.now().strftime("科研图集_%Y%m%d_%H%M%S_%f")
    with TemporaryDirectory(dir=parent) as tmp:
        staging=Path(tmp)/"book"
        staging.mkdir()
        with RENDER_LOCK,PdfPages(staging/"图集.pdf") as pdf:
            for i,path in enumerate(paths,1):
                checkpoint()
                progress("绘制图集",i-1,len(paths),Path(path).name)
                try:
                    k,fields,o,d,tables,df=read_plan(path)
                    refs=[(t.path,t.sheet) for t in tables.values()]
                    p,sheet=refs[0] if refs else ("",0)
                    fig,_=render(df,CAT[k],fields,o,d)
                    src=source_for(CAT[k],fields,o,d,p,sheet,sources=refs if len(refs)>1 else None)
                    export_pair(staging/f"{i:02d}_{Path(path).stem}.png",fig,src)
                    pdf.savefig(fig,dpi=o["dpi"])
                    fig.clear()
                except Cancelled:raise
                except Exception as exc:raise ValueError(Path(path).name+" · "+str(exc)) from exc
        checkpoint()
        staging.rename(folder)
    return folder
