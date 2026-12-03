"""Focused regression checks for cancellation, receipts and long recommendation summaries."""
import json
import os
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent
os.environ["MPLCONFIGDIR"]=str(ROOT/"cache"/"matplotlib")
os.environ["QT_QPA_PLATFORM"]="offscreen"
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication,QPushButton
from activity import Activity,Cancelled,current,tracking,checkpoint
from library import discover
from library_ui import run_job
from ui import Studio,STYLE
from workflow import ask


def verify():
    app=QApplication([]); app.setStyle("Fusion"); app.setStyleSheet(STYLE)
    win=Studio(); win.show(); win.goto(1)
    base_item=dict(fields={"x":"日期","y":"观测值"},question="是否存在趋势？",reason="比较变化。",derived=None)
    items=[dict(base_item,id=i) for i in ("scatter","reg","count")]
    win.show_candidates(items,["字段说明"*1000]*30)
    for width,height in [(1350,845),(940,630)]:
        win.resize(width,height); app.processEvents()
        for i in range(3):
            card=win.candidate_box.itemAt(i).widget()
            viewport=card.parentWidget().parentWidget()
            for w in [card.layout().itemAt(1).widget(),*card.findChildren(QPushButton)]:
                assert viewport.rect().contains(w.mapTo(viewport,w.rect().center())),(width,w.geometry())
            assert card.layout().itemAt(1).widget().height()>=155
    assert "字段说明"*1000 in win.result_notes
    import pandas as pd
    with TemporaryDirectory(dir=ROOT/"cache"/"temp") as tmp:
        path=Path(tmp)/"试验.xlsx"
        with pd.ExcelWriter(path) as writer:
            for sheet in ("观测","模拟"):
                pd.DataFrame({"值":[1,2,3]}).to_excel(writer,sheet_name=sheet,index=False)
        state=Activity("文件扫描")
        with tracking(state),patch.object(state,"update",wraps=state.update) as events:
            assert len(discover([tmp])[0])==2
        updates=[c.kwargs for c in events.call_args_list]
        assert any(e.get("sub")== (1,2) and "模拟" in e["detail"] for e in updates)
        assert updates[-1]["done"]==updates[-1]["total"]==1
        def cancel_classification(*args):
            current().cancel.set(); checkpoint()
        win.prefs={"base":"http://127.0.0.1","model":"test"}
        with patch("ui.ask",side_effect=cancel_classification),patch.object(win,"pick_sources",return_value=[str(path)]):
            assert not win.import_file() and not win.tables and win.candidates==items

    stalled=Event(); release=Event(); calls=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_POST(self):
            req=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(req["model"])
            if req["model"]=="stall":
                stalled.set(); release.wait(5); return
            raw=b'data: {"choices":[{"delta":{"content":"OK"}}]}\n\ndata: {"choices":[],"usage":{"total_tokens":19,"prompt_tokens":15,"completion_tokens":4}}\n\ndata: [DONE]\n\n'
            self.send_response(200); self.send_header("Content-Type","text/event-stream"); self.end_headers()
            for chunk in (raw[:21],raw[21:]): self.wfile.write(chunk); self.wfile.flush()
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    thread=Thread(target=server.serve_forever,daemon=True); thread.start()
    base=f"http://127.0.0.1:{server.server_port}"
    def ask_model(model): return ask(base,"",{"model":model,"messages":[]})
    try:
        assert run_job(win,"流式收据",lambda:ask_model("stream"))=="OK"
        assert win.receipts[-1]["total_tokens"]==19
        def stop():
            if stalled.is_set(): app.activeModalWidget().stop.click()
            else: QTimer.singleShot(25,stop)
        QTimer.singleShot(25,stop); start=monotonic()
        try: run_job(win,"中止测试",lambda:[ask_model(k) for k in ("stall","unexpected")])
        except Cancelled: pass
        else: raise AssertionError("未中止")
        assert monotonic()-start<3 and calls==["stream","stall"]
        assert win.receipts[-1]["status"]=="已中止" and "total_tokens" not in win.receipts[-1]
    finally:
        release.set(); server.shutdown(); server.server_close(); thread.join()

    from live_api import chat_request
    state=Activity("余额核对")
    def exchange(manager,url,key,body,consume):
        consume(b'{"choices":[{"message":{"content":"OK"}}],"usage":{"total_tokens":19}}', b'application/json')
    with tracking(state),patch("live_api.balance",side_effect=[{"CNY":Decimal("1.10")},{"CNY":Decimal("1.09")}]),patch("live_api.exchange",exchange):
        chat_request("https://api.deepseek.com","",{"model":"test"})
    assert state.snapshot()[1][0]["delta"]=={"CNY":Decimal("0.01")}
    win.close(); print("通过：三图大小、长字段、流式回执、账户差额、等待首包时中止且无后续调用。")


if __name__=="__main__": verify()
