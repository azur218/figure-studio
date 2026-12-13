"""本地绘图实现。此模块也完整嵌入每份独立导出脚本。"""
from pathlib import Path
import math
import numpy as np
import pandas as pd
import matplotlib as mpl
from matplotlib.figure import Figure
from matplotlib.colors import LinearSegmentedColormap

PALETTES = {"藏青":["#143d66","#287cb4","#56a19d","#d58231","#8567a4","#af5163"],"蓝橙":["#15588a","#c97020","#207c68","#934f75","#73889b"],"海潮":["#177b79","#e18b46","#5579ac","#bd6480","#746291","#a28a44"],
            "色盲友好":["#0072B2","#E69F00","#009E73","#CC79A7","#D55E00","#56B4E9"],
            "冷暖":["#405a9c","#df8657","#689e8d","#a75d72","#bda464"]}
MATRIX = {"corr","pairs","dendro","cluster","andrews","parallel"}
COMPOSITION = {"waffle","pie","treemap","bar"}
RANK = {"rank_bar","dot","lollipop"}
DIVERGE = {"div_bar","div_text","div_dot","div_lolli"}
DISTRIB = {"jitter","strip","joy","box","box_pts","violin","categorical"}
TIMED = {"time","peaks","acf","ccf","decompose","multi_time","dual","band","stack","areas","calendar","season"}

def check_headers(row):
    labels=[str(x).strip() for x in row.dropna() if str(x).strip()]
    if len(labels)!=len(set(labels)):
        raise ValueError("表头存在重复列名，请先区分同名字段。")

def load_table(path, sheet=0, nrows=None):
    p = Path(path)
    if not p.is_file():
        raise ValueError("找不到数据文件，请重新选择。")
    suffix=p.suffix.lower()
    if suffix in (".docx",".md",".markdown"):
        index=int(sheet.split()[-1])-1 if isinstance(sheet,str) else sheet
        rows=document_tables(p)[index]
        preview=pd.DataFrame(rows[:35]).replace("",None)
        offset=first_header(preview)
        width=max(map(len,rows))
        if data_like_row(preview.iloc[offset]):
            names=[f"字段{i+1}" for i in range(width)]
        else:
            names=[value or f"字段{i+1}" for i,value in enumerate(rows[offset])]
            names.extend(f"字段{i+1}" for i in range(len(names),width))
            offset+=1
        records=[r+[""]*(width-len(r)) for r in rows[offset:None if nrows is None else offset+nrows]]
        df=pd.DataFrame(records,columns=names).replace("",np.nan)
        if not df.columns.is_unique: raise ValueError("文档表头有重名列。")
        for c in df:
            nums=pd.to_numeric(df[c],errors="coerce")
            if nums.notna().sum()==df[c].notna().sum():df[c]=nums
    elif suffix in (".xlsx",".xls",".xlsm"):
        preview=pd.read_excel(p,sheet_name=sheet,header=None,nrows=35)
        skip=first_header(preview)
        header=None if data_like_row(preview.iloc[skip]) else 0
        if header==0: check_headers(preview.iloc[skip])
        df = pd.read_excel(p, sheet_name=sheet,skiprows=skip,header=header,nrows=nrows)
        if header is None: df.columns=[f"字段{i+1}" for i in range(len(df.columns))]
    elif suffix in (".json",".jsonl",".ndjson"):
        import json
        if suffix==".json":
            contents=json.loads(p.read_text(encoding="utf-8-sig"))
            if isinstance(contents,dict):
                arrays=[v for v in contents.values() if isinstance(v,list) and v and isinstance(v[0],dict)]
                if len(arrays)==1: contents=arrays[0]
            if isinstance(contents,list):
                if not contents: raise ValueError("JSON 没有可用记录。")
                if all(isinstance(v,list) for v in contents):
                    df=pd.DataFrame(contents[:nrows]); df.columns=[f"字段{i+1}" for i in range(len(df.columns))]
                elif all(isinstance(v,dict) for v in contents): df=pd.json_normalize(contents[:nrows])
                else: raise ValueError("JSON 需要由对象或数组组成的记录列表。")
            else: df=pd.DataFrame(contents).head(nrows) if nrows is not None else pd.DataFrame(contents)
        else: df=pd.read_json(p,lines=True,nrows=nrows,encoding="utf-8-sig",convert_dates=False)
    elif suffix in (".csv",".tsv",".txt"):
        import csv
        with p.open("rb") as raw: bom=raw.read(2)
        for enc in (("utf-16",) if bom in (b"\xff\xfe",b"\xfe\xff") else ("utf-8-sig","gb18030")):
            try:
                with p.open(encoding=enc,newline="") as stream: sample=stream.read(65536)
                lines=[line for line in sample.splitlines() if line.strip()][:35]
                if not lines: raise ValueError("文件为空。")
                sep="\t" if suffix==".tsv" else ","
                for line in lines:
                    try: sep=csv.Sniffer().sniff(line,delimiters=",;\t|").delimiter; break
                    except csv.Error: continue
                if suffix==".txt" and all(sep not in line for line in lines): raise ValueError("纯文本未识别出表格分隔符。")
                preview=pd.DataFrame(list(csv.reader(lines,delimiter=sep))).replace("",None)
                skip=first_header(preview)
                header=None if data_like_row(preview.iloc[skip]) else 0
                if suffix==".txt" and len(preview)<2: raise ValueError("文本中没有可识别的数据行。")
                if header==0: check_headers(preview.iloc[skip])
                # skiprows counts physical lines, including blanks.
                physical=next(i for i,line in enumerate(sample.splitlines()) if line.strip() and
                              sum(bool(x.strip()) for x in sample.splitlines()[:i])==skip)
                df = pd.read_csv(p, encoding=enc,sep=sep,skiprows=physical,header=header,nrows=nrows)
                if not isinstance(df.index,pd.RangeIndex):
                    raise ValueError("数据列比表头多，请检查分隔符、引号和表头。")
                if header is None: df.columns=[f"字段{i+1}" for i in range(len(df.columns))]
                break
            except UnicodeDecodeError:
                if enc=="gb18030": raise ValueError("编码无法识别，请另存为 UTF-8 CSV。")
    else:
        raise ValueError("未识别到支持的表格格式。")
    df.columns = df.columns.map(lambda x:str(x).strip())
    if df.empty or not df.columns.is_unique:
        raise ValueError("数据表为空或列名重复。")
    return df

def document_tables(path):
    import re
    if path.suffix.lower()==".docx":
        from zipfile import ZipFile
        import xml.etree.ElementTree as ET
        ns={"w":"http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        with ZipFile(path) as archive:
            root=ET.fromstring(archive.read("word/document.xml"))
        tables=[]
        for table in root.findall(".//w:tbl",ns):
            rows=[]
            for tr in table.findall("w:tr",ns):
                row=[]
                for cell in tr.findall("w:tc",ns):
                    row.append(" ".join("".join(p.itertext()).strip() for p in cell.findall("w:p",ns)).strip())
                    span=cell.find("w:tcPr/w:gridSpan",ns)
                    if span is not None:row.extend([""]*(int(span.get("{"+ns["w"]+"}val","1"))-1))
                if row:rows.append(row)
            if len(rows)>=2:tables.append(rows)
        return tables
    def cells(line):
        return [v.strip().replace(r"\|","|") for v in re.split(r"(?<!\\)\|",line.strip().strip("|"))]
    lines=path.read_text("utf-8-sig").splitlines(); tables=[]; i=1; fenced=False
    while i<len(lines):
        if lines[i-1].lstrip().startswith(("```","~~~")): fenced=not fenced
        if not fenced and "|" in lines[i-1] and "|" in lines[i] and all(re.fullmatch(":?-{3,}:?",v) for v in cells(lines[i])):
            rows=[cells(lines[i-1])]; i+=1
            while i<len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(cells(lines[i])); i+=1
            if len(rows)>1:tables.append(rows)
        else:i+=1
    return tables

def first_header(preview):
    if preview.empty: raise ValueError("空表。")
    # Skip single-cell titles before the first tabular row.
    for idx,row in preview.iterrows():
        if row.notna().sum()>=2: return int(idx)
    return 0

def data_like_row(row):
    import re
    fields=[str(v).strip() for v in row.dropna()]
    return bool(fields) and any(re.fullmatch(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|\d{4}[-/]\d{1,2}[-/]\d{1,2}",v) for v in fields)

def load_sources(sources,on_read=None):
    frames=[]
    for index,(path,sheet) in enumerate(sources):
        if on_read: on_read(index)
        frames.append(load_table(path,sheet))
    if not frames: raise ValueError("尚未选择数据表。")
    if len(frames)==1: return frames[0]
    ref=set(frames[0].columns)
    if any(set(f.columns)!=ref for f in frames[1:]): raise ValueError("联合绘图需要各表字段一致。")
    for i,frame in enumerate(frames):
        if any(frame.reset_index(drop=True).equals(other[frame.columns].reset_index(drop=True)) for other in frames[:i]):
            raise ValueError("所选表中存在整表副本，请只保留其中一份。")
    return pd.concat(frames,ignore_index=True)

def inferred(df):
    result = {}
    for name, col in df.items():
        v = col.dropna()
        if pd.api.types.is_datetime64_any_dtype(col):
            typ = "日期"
        elif pd.api.types.is_numeric_dtype(col) and not pd.api.types.is_bool_dtype(col):
            typ = "数值"
        elif len(v) and v.astype(str).str.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}").all():
            typ = "日期"
        else:
            typ = "类别"
        result[name] = typ
    return result

def example():
    rng = np.random.default_rng(71)
    n=192
    a=np.arange(n); day=a//6; group=a%3
    x=rng.normal(5,.85,n)+group+1.2*np.sin(day*np.pi/6)+day*.035
    return pd.DataFrame({"观测":x,"模拟":x*.9+rng.normal(0,.9,n)+group*.4,
        "计量":rng.uniform(1,5,n)*(group+1),"偏差":rng.normal(0,.7,n)+group-1,
        "处理":np.array(["处理 A","处理 B","处理 C"])[group],
        "系列":np.where((a//3)%2,"试验","对照"),"日期":pd.Timestamp("2024-01-01")+pd.to_timedelta(day*31,unit="D")})

def demo_data(k):
    df=example()
    if k=="count":
        df[["观测","模拟"]]=df[["观测","模拟"]].round()
    return df

def default_settings(spec):
    return dict(title=spec["name"], xlabel="", ylabel="", legend=True, legend_names="", palette="海潮", color="",
                cmap="viridis", lw=1.6, fontsize=10, width=7.2, height=4.6, limits=[None]*4,
                font="Microsoft YaHei",frame=False,grid=False,axis_width=.8,tick_angle=0,
                point_size={"bubble":170,"jitter":13,"strip":12,"box_pts":13,"marg_box":15,"marg_hist":15,"categorical":36}.get(spec["id"],18),alpha=1.0 if spec["id"]=="categorical" else .60 if spec["id"] in ("jitter","box_pts","bubble","marg_hist","marg_box") else .65,marker="o",line_style="-",legend_loc="best",
                dpi=300,numeric_x=False,show_points=False,
                note="", error="SD", period=4, bins=12, standardize=True, corr="pearson", identity=False)

def is_date_column(col):
    if pd.api.types.is_datetime64_any_dtype(col): return True
    v=col.dropna()
    return (not pd.api.types.is_numeric_dtype(col) and len(v)>0 and
            v.astype(str).str.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}").all())

def date_pair(df,spec,fields):
    return (spec["id"] in ("scatter","reg") and
            all(fields.get(r) in df and is_date_column(df[fields[r]]) for r in ("x","y")))

def parse_dates(series):
    if pd.api.types.is_numeric_dtype(series):
        raise ValueError("纯数字不能自动当作日期，请使用明确的年月日。")
    if pd.api.types.is_datetime64_any_dtype(series):
        result=series
    else:
        text=series.astype('string').str.strip()
        # Do not silently infer a year, a locale, or a month/day order.
        valid=text.str.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T].*)?$",na=False)
        result=pd.to_datetime(text.where(valid),format="mixed",errors="coerce")
    if not pd.api.types.is_datetime64_any_dtype(result) or result.dt.tz is not None:
        raise ValueError("请先统一时区，使用当地日期或不含时区的时间。")
    return result

def prepare(df,spec,fields,derived=None,numeric_x=False):
    if derived:
        name,a,b = (derived[k] for k in ("name","left","right"))
        if not name.strip() or name in df or a not in df or b not in df:
            raise ValueError("派生列名称已存在、为空或缺少运算列。")
        if a==b or is_date_column(df[a])!=is_date_column(df[b]):
            raise ValueError("差值需选择两个不同的同类型字段。")
        if is_date_column(df[a]) and is_date_column(df[b]):
            delta=(parse_dates(df[a])-parse_dates(df[b])).dt.total_seconds()/86400
        else:
            delta=pd.to_numeric(df[a],errors="coerce")-pd.to_numeric(df[b],errors="coerce")
        df=df.assign(**{name:delta})
    data={}
    for r in spec["roles"]:
        val=fields.get(r)
        if r=="m":
            if not isinstance(val,list) or len(set(val))<2 or len(val)!=len(set(val)):
                raise ValueError("请至少选择两个不同的数值列。")
            for i,c in enumerate(val):
                if c not in df: raise ValueError(f"缺少列：{c}")
                if is_date_column(df[c]): raise ValueError("矩阵变量不能使用日期。")
                data[f"v{i}"]=pd.to_numeric(df[c],errors="coerce")
        else:
            if val not in df: raise ValueError(f"未指定或缺少字段 {r}：{val}")
            col=df[val]
            if r in "xy" and date_pair(df,spec,fields):
                col=(parse_dates(col)-pd.Timestamp("1970-01-01"))/pd.Timedelta(days=1)
            elif r in "xyz" or (r=="t" and numeric_x):
                if is_date_column(col): raise ValueError("日期不能直接作为数值。日期散点图请为 X、Y 同时选择日期。")
                col=pd.to_numeric(col,errors="coerce")
            elif r=="t":
                if pd.api.types.is_numeric_dtype(col): raise ValueError("日期列为纯数字，请转换为明确的日期格式。")
                col=parse_dates(col)
            data[r]=col
    d=pd.DataFrame(data).replace([np.inf,-np.inf],np.nan).dropna()
    if d.empty: raise ValueError("按当前字段清理缺失或无效值后，没有可用观测。")
    for r in ("g","h"):
        if r in d: d[r]=d[r].astype(str)
    if numeric_x and fields.get("t")==fields.get("y"): raise ValueError("请为横纵轴选择不同的数值列。")
    if "h" in d and fields.get("h")==fields.get("g"): raise ValueError("分层与系列需要不同字段。")
    if "x" in d and "y" in d and fields["x"]==fields["y"]: raise ValueError("请选择两个不同的数值变量。")
    return d

def error_size(v,kind):
    if kind=="关闭" or len(v)<2: return np.nan
    sd=v.std(ddof=1)
    if kind=="SD": return sd
    if kind=="SE": return sd/math.sqrt(len(v))
    from scipy.stats import t
    return t.ppf(.975,len(v)-1)*sd/math.sqrt(len(v))

def distribution(ax,d,k,c,lw,err,o):
    from scipy.stats import gaussian_kde
    rng=np.random.default_rng(71)
    groups=list(d.groupby("g",sort=False))
    for i,(name,part) in enumerate(groups):
        v=part.y.to_numpy(); color=c[i%len(c)]
        if k in ("jitter","box_pts","strip"):
            if k=="strip":
                ax.scatter(v,i+rng.uniform(-.13,.13,len(v)),s=o["point_size"],marker=o["marker"],color=color,alpha=o["alpha"])
            else:
                ax.scatter(i+rng.uniform(-.14,.14,len(v)),v,s=o["point_size"],marker=o["marker"],color=color,alpha=o["alpha"],zorder=3)
        if k in ("box","box_pts"):
            ax.boxplot(v,positions=[i],widths=.48,patch_artist=True,manage_ticks=False,
                       boxprops=dict(facecolor=color,alpha=.48,linewidth=lw),medianprops=dict(color="#283442",linewidth=lw))
        elif k in ("violin","joy"):
            if len(np.unique(v))<2: raise ValueError(f"{name} 的密度估计需要至少两个不同值。")
            if k=="violin":
                for body in ax.violinplot(v,positions=[i],showmedians=True)["bodies"]:
                    body.set_facecolor(color); body.set_alpha(.7)
            else:
                xx=np.linspace(d.y.min(),d.y.max(),160); yy=gaussian_kde(v)(xx)
                ax.fill_between(xx,i,i+.85*yy/yy.max(),color=color,alpha=.75)
        elif k=="categorical":
            ax.scatter(i,v.mean(),s=o["point_size"],marker=o["marker"],alpha=o["alpha"],color=color)
            delta=error_size(part.y,err)
            if np.isfinite(delta): ax.errorbar(i,v.mean(),yerr=delta,color=color,capsize=4,lw=lw)
    labels=[g for g,_ in groups]
    if k in ("joy","strip"): ax.set_yticks(range(len(labels)),labels)
    else: ax.set_xticks(range(len(labels)),labels)

def matrix_plot(fig,d,k,fields,opt,colors):
    from scipy.cluster.hierarchy import linkage,dendrogram,leaves_list
    matrix=d.filter(regex="^v[0-9]+$").copy()
    matrix.columns=fields["m"]; n=len(matrix.columns)
    if k=="pairs":
        if n>7: raise ValueError("矩阵图最多选 7 个变量，便于阅读。")
        axes=fig.subplots(n,n,squeeze=False)
        for i,a in enumerate(matrix):
            for j,b in enumerate(matrix):
                ax=axes[i,j]
                if i==j: ax.hist(matrix[a],bins=opt["bins"],color=colors[0])
                else: ax.scatter(matrix[b],matrix[a],s=4,color=colors[0],alpha=.5)
                if i==n-1: ax.set_xlabel(b)
                if j==0: ax.set_ylabel(a)
        return axes[-1,0]
    if k=="cluster":
        from matplotlib import gridspec
        gs=fig.add_gridspec(2,2,height_ratios=[1,5],width_ratios=[1,5],hspace=.02,wspace=.02)
        ax=fig.add_subplot(gs[1,1])
    else: ax=fig.subplots()
    if k=="corr":
        import seaborn as sns
        m=matrix.corr(method=opt["corr"])
        if m.isna().all().all(): raise ValueError("常数列或有效样本不足，无法计算相关系数。")
        sns.heatmap(m,ax=ax,vmin=-1,vmax=1,cmap=opt["cmap"],annot=n<=10,fmt=".2f")
    elif k in ("andrews","parallel"):
        from pandas.plotting import andrews_curves, parallel_coordinates
        group="__类别__"
        while group in matrix: group+="_"
        matrix[group]=d.g
        fn=andrews_curves if k=="andrews" else parallel_coordinates
        fn(matrix,group,ax=ax,color=colors,alpha=.45,linewidth=opt["lw"])
    else:
        if not 2<=len(matrix)<=3000: raise ValueError("层次聚类支持 2–3000 条完整记录，请先筛选。")
        if opt["standardize"]:
            sigma=matrix.std(ddof=0)
            if (sigma==0).any(): raise ValueError("标准化遇到常数列，请移除常数列或关闭标准化。")
            matrix=(matrix-matrix.mean())/sigma
        rows=linkage(matrix.to_numpy(),method="ward")
        if k=="dendro": dendrogram(rows,ax=ax,no_labels=len(matrix)>35,labels=matrix.index.astype(str).tolist())
        else:
            cols=linkage(matrix.to_numpy().T,method="ward")
            top=fig.add_subplot(gs[0,1]); left=fig.add_subplot(gs[1,0])
            dendrogram(cols,ax=top,no_labels=True); dendrogram(rows,ax=left,orientation="left",no_labels=True)
            left.invert_yaxis(); left.axis("off"); top.axis("off")
            m=matrix.iloc[leaves_list(rows),leaves_list(cols)]
            im=ax.imshow(m,aspect="auto",cmap=opt["cmap"])
            ax.set_xticks(range(n),m.columns,rotation=35); ax.set_yticks([])
            fig.colorbar(im,ax=[top,ax],shrink=.75)
    return ax

def time_plot(fig,d,k,f,o,c):
    from scipy.signal import find_peaks
    from statsmodels.graphics.tsaplots import plot_acf,plot_pacf
    from statsmodels.tsa.seasonal import seasonal_decompose
    lw=o["lw"]
    line_opts=dict(linestyle=o["line_style"],marker=o["marker"] if o["show_points"] else None,markersize=math.sqrt(o["point_size"]))
    s=d.groupby("t",sort=True).y.mean(); t=s.index
    if k in ("acf","ccf","decompose"):
        if len(t)<5 or pd.infer_freq(t) is None:
            raise ValueError("此模板需要至少五个等间隔时点，请先按明确规则重采样。")
        if s.nunique()<2: raise ValueError("时间序列为常数。")
    if k=="acf":
        a,b=fig.subplots(2,1); lag=min(30,len(s)//2-1)
        plot_acf(s,ax=a,lags=lag,title="ACF"); plot_pacf(s,ax=b,lags=lag,title="PACF",method="ywm")
        return b
    if k=="decompose":
        p=o["period"]
        if len(s)<2*p: raise ValueError("加法分解至少需要两个完整周期。")
        parts=seasonal_decompose(s,period=p,model="additive"); axes=fig.subplots(4,1,sharex=True)
        for ax,v,label in zip(axes,[s,parts.trend,parts.seasonal,parts.resid],["观测","趋势","季节","残差"]):
            ax.plot(t,v,color=c[0],lw=lw); ax.set_ylabel(label)
        return axes[-1]
    ax=fig.subplots()
    if k=="ccf":
        a=d.groupby("t").x.mean(); lags=np.arange(-min(30,len(s)-3),min(30,len(s)-3)+1)
        ax.bar(lags,[a.shift(int(l)).corr(s) for l in lags],color=c[0]); ax.set_xlabel("滞后期（正值：X 领先 Y）"); ax.set_ylabel("Pearson r")
    elif k in ("multi_time","stack","areas"):
        wide=d.pivot_table(index="t",columns="h",values="y",aggfunc="sum" if k=="stack" else "mean")
        if k=="stack":
            if wide.isna().any().any() or (wide<0).any().any(): raise ValueError("堆积面积图需要完整、非负的各时点系列总量。")
            ax.stackplot(wide.index,*wide.to_numpy().T,labels=wide.columns,colors=c)
        else:
            for i,h in enumerate(wide):
                color=c[i%len(c)]
                ax.plot(wide.index,wide[h],label=h,color=color,lw=lw,**line_opts)
                if k=="areas": ax.fill_between(wide.index,0,wide[h],color=color,alpha=.2)
    elif k=="calendar":
        dates=s.groupby(t.normalize()).mean(); years=sorted(dates.index.year.unique())
        if len(years)>12: raise ValueError("日历视图最多展示 12 年，请先筛选。")
        fig.delaxes(ax); axes=fig.subplots(len(years),1,squeeze=False)[:,0]
        for ax,year in zip(axes,years):
            arr=np.full((7,54),np.nan); start=pd.Timestamp(year=year,month=1,day=1)
            for dt,val in dates[dates.index.year==year].items():
                arr[dt.weekday(),((dt-start).days+start.weekday())//7]=val
            im=ax.imshow(arr,aspect="auto",cmap=o["cmap"],vmin=dates.min(),vmax=dates.max())
            ax.set_ylabel(str(year)); ax.set_yticks([0,6],["一","日"])
        fig.colorbar(im,ax=list(axes),shrink=.7); ax.set_xlabel("周")
    elif k=="season":
        for i,(year,v) in enumerate(s.groupby(t.year)):
            v=v.groupby(v.index.month).mean(); ax.plot(v.index,v,marker=".",label=str(year),color=c[i%len(c)],lw=lw)
        ax.set_xticks(range(1,13)); ax.set_xlabel("月")
    else:
        ax.plot(t,s,label=f["y"],color=c[0],lw=lw,**line_opts)
        if k=="peaks":
            for sign,marker,color in [(1,"^",c[1]),(-1,"v",c[2])]:
                ix=find_peaks(sign*s.to_numpy())[0]; ax.scatter(t[ix],s.iloc[ix],marker=marker,color=color,label="峰" if sign==1 else "谷")
        elif k=="dual":
            b=ax.twinx(); v=d.groupby("t").x.mean(); b.plot(v.index,v,color=c[1],lw=lw,label=f["x"],**line_opts); b.spines["right"].set_visible(True); b.set_ylabel(f["x"],color=c[1])
        elif k=="band":
            if o["error"]!="关闭":
                e=d.groupby("t").y.apply(lambda v:error_size(v,o["error"]))
                ax.fill_between(t,s-e,s+e,color=c[0],alpha=.23)
    return ax

