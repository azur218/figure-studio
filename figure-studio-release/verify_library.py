"""Folder import, source routing/review, replay and theme regression checks."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
os.environ["QT_QPA_PLATFORM"]="offscreen"
ROOT=Path(__file__).resolve().parent
os.environ["MPLCONFIGDIR"]=str(ROOT/"cache"/"matplotlib")
from PySide6.QtCore import QItemSelectionModel
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtGui import QPalette,QColor
import pandas as pd
from ui import Studio,STYLE
from library import discover,audit,materialize,session_key,DEFAULT_BASE,DEFAULT_MODEL
from library_ui import SourcePicker
from engine import load_table
from PIL import Image
import numpy as np

def check():
    app=QApplication.instance() or QApplication([])
    dark=QPalette()
    for r in (QPalette.ColorRole.Window,QPalette.ColorRole.Base,QPalette.ColorRole.Text):dark.setColor(r,QColor("#101010"))
    app.setPalette(dark); app.setStyle("Fusion");app.setStyleSheet(STYLE)
    win=Studio(); win.show();app.processEvents()
    win.error=lambda msg:(_ for _ in ()).throw(AssertionError(msg))
    assert app.palette().base().color().lightness()>200 and app.palette().text().color().lightness()<90
    assert session_key("https://api.deepseek.com.example.org")==""
    with TemporaryDirectory(dir=ROOT/"cache"/"temp") as tmp:
        root=Path(tmp); a=root/"试验甲"; b=root/"试验乙"; a.mkdir(); b.mkdir()
        first=a/"secret-location-one.csv"; second=b/"other.tsv"
        first.write_text("试验记录\nstage;error\nA;2\nB;4\n",encoding="utf8")
        second.write_text("stage\terror\nA\t6\nB\t8\n",encoding="utf8")
        book=b/"work.xlsx"
        with pd.ExcelWriter(book) as x:
            pd.DataFrame({"date":["2024-01-01"],"rain":[7]}).to_excel(x,index=False,sheet_name="气象")
            pd.DataFrame({"height":[5],"mass":[10]}).to_excel(x,index=False,sheet_name="形态")
        (b/"records.json").write_text('[{"rate":0.5,"class":"sensitive-value"}]',encoding="utf8")
        md=b/"notes.md";md.write_text("研究记录\n\n|剂量|测量|\n|---|---|\n|2|5|\n",encoding="utf8")
        from zipfile import ZipFile
        doc=b/"报告.docx"; xmlrows=""
        for row in (("试验","指标"),("A","8")):
            xmlrows+="<w:tr>"+"".join(f"<w:tc><w:p><w:r><w:t>{v}</w:t></w:r></w:p></w:tc>" for v in row)+"</w:tr>"
        with ZipFile(doc,"w") as z:z.writestr("word/document.xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:tbl>'+xmlrows+'</w:tbl></w:body></w:document>')
        assert load_table(doc,"表 1")["指标"].iloc[0]==8 and load_table(md,"表 1")["剂量"].iloc[0]==2
        (a/"picture.png").write_bytes(b"ignored")
        # The picker returns both folders, not just the current row.
        picker=SourcePicker(win,str(root))
        import time
        for _ in range(15): app.processEvents();time.sleep(.02)
        picker.view.selectionModel().select(picker.fs.index(str(a)),QItemSelectionModel.SelectionFlag.Select)
        picker.view.selectionModel().select(picker.fs.index(str(b)),QItemSelectionModel.SelectionFlag.Select)
        picker.selected(); assert set(map(Path,picker.paths))=={a,b}
        calls=[]
        def respond(base,key,body):
            raw=json.dumps(body,ensure_ascii=False)
            assert "secret-location" not in raw and "sensitive-value" not in raw and str(root) not in raw and "2024-01-01" not in raw
            u=json.loads(body["messages"][1]["content"])
            if "提案" in u:
                calls.append("review");return '{"approved":[0]}'
            if "需求" not in u:
                calls.append("organize");return json.dumps({"topics":{k:"本地资料" for k in u["表结构"]}})
            calls.append("match");ids=[i for i,ts in u["表结构"].items() if set(ts)=={"stage","error"}]
            return json.dumps({"candidates":[dict(id="box_pts",sources=ids,fields={"g":"stage","y":"error"},derived=None,reason="比较分期误差")],"missing":[]})
        win.prefs={"base":"http://localhost","model":"offline-test"};win.api_key=""
        with patch("ui.ask",side_effect=respond):
            with patch.object(win,"pick_sources",return_value=[str(a),str(b),str(first)]):
                assert win.import_file()
            assert len(win.tables)==7
            assert len([t for t in win.tables.values() if t.path==str(book)])==2
            win.goal.setPlainText("合并两份独立试验，按 stage 比较 error 分布")
            win.model_request("recommend"); assert len(win.candidates)==1
            p=win.candidates[0];win.use_candidate(p)
            assert len(win.active_ids)==2 and sorted(win.df.error)==[2,4,6,8]
            win.route("box_pts"); assert win.spec["id"]=="box_pts"
            assert calls==["organize","match","review","match","review"]
            script=root/"replay.py";script.write_text(win.source,encoding="utf8")
            win.figure.savefig(root/"preview.png",dpi=300)
            subprocess.run([sys.executable,"-I","-B",str(script)],cwd=root,check=True)
            assert np.array_equal(np.asarray(Image.open(root/"replay.png")),np.asarray(Image.open(root/"preview.png")))
            # Any difference in ordering of paths does not change source identities or repeat samples.
            assert set(discover([str(b),str(a)],win.tables)[0])==set(win.tables)
            try: audit(win.tables,[p],"test","测试",lambda body:'{"approved":[],"reason":"不相符"}')
            except ValueError: pass
            else: raise AssertionError("未阻止审查失败")
            first.write_text("stage;error\nA;9\n",encoding="utf8")
            try: materialize(win.tables,p)
            except ValueError: pass
            else: raise AssertionError("未识别源文件改变")
    win.goto(0);app.processEvents();win.grab().save(str(ROOT/"cache"/"library-theme.png"));win.close()
    print("通过：深色系统调色板、多选目录、混合输入、Excel 多表、跨表审查、固定模板、来源修改检测及独立复绘。")

if __name__=="__main__":check()
