"""离线验收，所有文件都写入临时目录。运行时使用原绘图助手的虚拟环境。"""
from pathlib import Path
import sys,os,tempfile
work=Path(__file__).resolve().parent
sys.path.insert(1,"D:/AI/FigureStudio")
(work/'cache'/'temp').mkdir(parents=True,exist_ok=True)
sandbox=tempfile.TemporaryDirectory(dir=work/'cache'/'temp')
qa=Path(sandbox.name)
os.environ["QT_QPA_PLATFORM"]="offscreen"
os.environ["MPLCONFIGDIR"]=str(qa/'mpl')
from engine import example
example().to_csv(qa/'合成数据.csv',index=False,encoding='utf-8-sig')
from ui import *
from unittest.mock import patch
from PySide6.QtTest import QTest
import faulthandler
faulthandler.dump_traceback_later(90,exit=True)
app=QApplication([]);app.setStyle("Fusion");app.setStyleSheet(STYLE)
win=Studio()
win.api_key=""
win.can_call=lambda:False
errors=[]
win.error=lambda exc:(print("UI ERROR",exc,flush=True),errors.append(str(exc)))
win.resize(1350,845);win.show()
def grab(n):
    QTest.qWait(140)
    print(n,win.size(),flush=True)
    win.grab().save(str(qa/(n+".png")))
grab("after-gallery")
with patch.object(win,'pick_sources',return_value=[str(qa/"合成数据.csv")]):assert win.import_file()
win.local_chart("reg")
print(win.fields(),flush=True)
for k,v in {"x":"观测","y":"模拟"}.items():win.field_widgets[k].setCurrentText(v)
win.opt_widgets['title'].setText('观测与模拟对照（合成示例）')
win.opt_widgets['palette'].setCurrentText('色盲友好')
win.opt_widgets['identity'].setChecked(True)
win.redraw()
print(win.stats.text(),flush=True)
assert win.figure
win.tabs.setCurrentIndex(1)
grab('after-editor')
win.resize(960,640)
win.tabs.setCurrentIndex(0)
grab('compact')
win.resize(1350,845)
win.viewer.setCurrentIndex(1)
win.tabs.setCurrentIndex(3)
grab("data")
win.viewer.setCurrentIndex(0)
import time
def settle():
    end=time.monotonic()+20
    while win.timer.isActive() or win.job or win.pending:
        app.processEvents()
        time.sleep(.012)
        assert time.monotonic()<end
    app.processEvents()
    assert win.figure and win.save_img.isEnabled(),win.stats.text()
old=win.failure
win.failure=lambda exc:(print('input:',exc,flush=True),old(exc))
win.style_action("复制")
win.style_action("论文")
settle()
assert win.options()["dpi"]==600
win.undo_btn.click()
settle()
assert win.options()["dpi"]==300
win.redo_btn.click()
settle()
assert win.options()["dpi"]==600
win.paste_btn.click()
settle()
assert win.options()["dpi"]==300
win.limits[0].setText("bad")
win.schedule()
assert win.figure is None and not win.save_img.isEnabled()
win.limits[0].setText("22")
win.limits[1].setText("1")
win.redraw()
assert win.figure is None
win.limits[0].clear();win.limits[1].clear()
for i in range(16):
    win.opt_widgets["title"].setText(f"连续修改 {i}")
    win.schedule()
settle()
assert win.figure._suptitle.get_text()=="连续修改 15"
print("states OK",flush=True)
tmp=qa/("outputs"+str(time.time_ns()))
tmp.mkdir()
for ext in ["png","pdf","svg","py"]:
    out=tmp/("图形"+ext+"."+ext)
    with patch.object(QFileDialog,"getSaveFileName",return_value=(str(out),"导出 (*."+ext+")")):win.save(ext=="py")
    assert out.stat().st_size>2000
    assert out.with_suffix(".py").exists()
plan=tmp/"配置.figplan"
state=win.snapshot()
with patch.object(QFileDialog,"getSaveFileName",return_value=(str(plan),"")):win.plan_btn.click()
assert plan.exists()
print("exports OK",tmp,flush=True)
win.open_editor("box",True)
with patch.object(QFileDialog,"getOpenFileName",return_value=(str(plan),"")):win.open_plan()
assert win.snapshot()==state and win.figure,(win.snapshot(),state)
print("plan OK",flush=True)
win.open_editor("time",False)
win.opt_widgets["numeric_x"].click()
win.redraw()
assert win.figure
second=tmp/"折线图.figplan"
with patch.object(QFileDialog,"getSaveFileName",return_value=(str(second),"")):win.plan_btn.click()
with patch.object(QFileDialog,"getOpenFileNames",return_value=([str(plan),str(second)],"")),patch.object(QFileDialog,"getExistingDirectory",return_value=str(tmp)):
    win.batch_export()
book=next(tmp.glob("科研图集*"))
assert len(list(book.glob("*.png")))==2 and len(list(book.glob("*.py")))==2 and (book/"图集.pdf").stat().st_size>5000
print("batch OK",flush=True)
from PIL import Image
import subprocess
script=tmp/"图形png.py"
out=tmp/"重绘.png"
subprocess.run([sys.executable,"-B",str(script),"--output",str(out)],check=True)
img=np.array(Image.open(tmp/"图形png.png"))
replay=np.array(Image.open(out))
print("复绘",img.shape,replay.shape,"pixel match",np.array_equal(img,replay),flush=True)
assert np.array_equal(img,replay)
for k in ["time","multi_time","scatter","bar","box_pts","hist","corr","categorical","dual"]:
    win.open_editor(k,False)
    print(k,win.fields(),win.stats.text()[:32],flush=True)
    assert win.figure
    if k in ("time","multi_time"):
        win.opt_widgets["numeric_x"].click()
        settle()
        assert win.options()["numeric_x"]
        assert win.figure.axes[0].lines[0].get_xdata()[0]==win.df[win.fields()["t"]].min()
        win.opt_widgets["show_points"].click()
        win.style_action("汇报")
        settle()
        assert win.figure.axes[0].lines[0].get_marker()=="o"
assert not errors
import traceback
failures=[]
sys.excepthook=lambda *args:failures.append(traceback.format_exception(*args))
win.resize(940,630)
win.search.setText("折线")
assert win.cards.count()>=2
win.search.clear()
for k in CAT:
    win.open_editor(k,True)
    app.processEvents()
    if not win.figure or win.fields()!=demo_fields(CAT[k]) or win.options()!=default_settings(CAT[k]):
        failures.append((k,win.stats.text(),win.fields(),{key:value for key,value in win.options().items() if value!=default_settings(CAT[k])[key]}))
    if not win.save_img.isVisible() or win.width()>940:failures.append((k,win.size()))
print("50 UI checks",failures[:8],flush=True)
win.close()
assert not failures
from workflow import *
from workbench import read_plan
from tempfile import TemporaryDirectory
def rejects(fn):
    try:fn()
    except ValueError as e:print("拒绝",str(e)[:48]);return
    raise AssertionError("应当拒绝")
with TemporaryDirectory(dir=qa) as tmp:
    p=Path(tmp)/"试验.csv"
    for data in ["列一,列一\n1,2\n3,4\n","列一,列二\n1,2,3\n4,5,6\n",""]:
        p.write_text(data,encoding="utf-8-sig")
        rejects(lambda:load_table(p))
    p.write_text("\n\n观测日期,模拟日期,原数值\n2024-02-28,2024/03/01,2\n2024/02/29,2024-02-27,3\n2024-03-02,,5\n",encoding="utf-8-sig")
    df=load_table(p)
    assert len(df)==3
    f={"x":"观测日期","y":"模拟日期"}
    d=prepare(df,CAT["reg"],f)
    assert (d.y-d.x).tolist()==[2,-2]
    derived=dict(name="日期差",left="模拟日期",right="观测日期")
    assert prepare(df,CAT["hist"],{"y":"日期差"},derived).y.tolist()==[2,-2]
    rejects(lambda:prepare(df,CAT["reg"],dict(x="原数值",y="模拟日期")))
    fig,n=render(pd.DataFrame(dict(a=[1,2,3],b=[4,4,4])),CAT["reg"],dict(x="a",y="b"),{})
    assert "无定义" in fig.axes[0].lines[0].get_label()
    rejects(lambda:render(df,CAT["reg"],f,dict(width=18.,height=18.,dpi=1200)))
    rejects(lambda:render(pd.DataFrame(dict(a=["A","B","A"],b=["X","X","Y"],y=[3,2,1])),CAT["pyramid"],dict(g="a",h="b",y="y"),{}))
    plan=json.loads(next(qa.glob("outputs*/配置.figplan")).read_text("utf8"))
    plan["sources"][0]["path"]=str(p)
    dest=Path(tmp)/"旧方案.figplan"
    dest.write_text(json.dumps(plan))
    rejects(lambda:read_plan(dest))
print("edge PASS")
sandbox.cleanup()
