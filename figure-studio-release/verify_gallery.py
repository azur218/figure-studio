"""生成示意图；--verify 在临时目录验证成品与独立源码。"""
import os
from pathlib import Path
ROOT=Path(__file__).resolve().parent
os.environ.setdefault("MPLCONFIGDIR",str(ROOT/"cache"/"matplotlib"))
from workflow import *
import argparse
import subprocess
import tempfile
import traceback

def main():
    p=argparse.ArgumentParser(); p.add_argument("--verify",action="store_true"); args=p.parse_args()
    THUMBS.mkdir(exist_ok=True); errors=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"cache"/"temp") as tmp:
        temp=Path(tmp)
        for k,s in CAT.items():
            try:
                fields=demo_fields(s); data=demo_data(k); o=default_settings(s)
                thumb={**o,"title":"","width":3.8,"height":2.4,"fontsize":7,"lw":1.2}
                fig,_=render(data,s,fields,thumb); fig.savefig(THUMBS/(k+".png"),dpi=95); fig.clear()
                if args.verify:
                    csv=temp/(k+".csv"); data.to_csv(csv,index=False)
                    fig,_=render(load_table(csv),s,fields,o)
                    for ext in ("png","pdf","svg"):
                        dest=temp/(k+"."+ext); fig.savefig(dest,dpi=300)
                        assert dest.stat().st_size>500
                        if ext=="pdf": assert dest.read_bytes().startswith(b"%PDF")
                        if ext=="svg": assert "<svg" in dest.read_text("utf8")
                    script=temp/(k+".py"); script.write_text(source_for(s,fields,o,None,csv,0),encoding="utf8")
                    fig.clear()
                print(k,"OK",flush=True)
            except Exception:
                errors.append(k); traceback.print_exc()
        if args.verify and not errors:
            # Clean Python interpreter; exported scripts have no project modules on sys.path.
            runner="import runpy,sys,pathlib; d=pathlib.Path.cwd(); scripts=sorted(d.glob('*.py')); "+'\nfor p in scripts:\n sys.argv=[str(p),"--output",str(d/(p.stem+"-replay.png"))]; runpy.run_path(str(p),run_name="__main__"); print("REPLAY",p.stem,flush=True)'
            subprocess.run([sys.executable,"-I","-c",runner],cwd=temp,check=True)
            from PIL import Image
            for k in CAT:
                a=np.asarray(Image.open(temp/(k+".png"))).astype(float)
                b=np.asarray(Image.open(temp/(k+"-replay.png"))).astype(float)
                if a.shape!=b.shape or np.mean(abs(a-b))>.01: errors.append(k+" 复现偏差")
    if errors: raise SystemExit("失败："+", ".join(errors))

if __name__=="__main__": main()
