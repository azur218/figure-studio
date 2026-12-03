import os
import sys
import traceback
from pathlib import Path

ROOT=Path(__file__).resolve().parent
CACHE=ROOT/"cache"
for env,folder in (("MPLCONFIGDIR","matplotlib"),("TEMP","temp"),("TMP","temp"),("PIP_CACHE_DIR","pip"),("XDG_CACHE_HOME","qt")):
    where=CACHE/folder
    where.mkdir(parents=True,exist_ok=True)
    os.environ[env]=str(where)
sys.dont_write_bytecode=True

def main():
    from PySide6.QtWidgets import QApplication
    from ui import Studio,STYLE
    app=QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(STYLE)
    app.setApplicationName("科研绘图助手")
    win=Studio(); win.show()
    if not win.can_call():
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0,win.api_settings)
    return app.exec()

if __name__=="__main__":
    try: sys.exit(main())
    except Exception:
        (CACHE/"startup.log").write_text(traceback.format_exc(),encoding="utf8")
        import ctypes
        ctypes.windll.user32.MessageBoxW(None,"启动失败，详情见 "+str(CACHE/"startup.log"),"科研绘图助手",16)
