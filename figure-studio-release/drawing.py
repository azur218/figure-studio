from engine import *
from matplotlib.patches import Patch, Rectangle

def simple_plot(fig,d,k,f,o,c):
    from scipy.stats import linregress, gaussian_kde
    from scipy.spatial import ConvexHull
    lw=o["lw"]
    if k in ("marg_box","marg_hist"):
        gs=fig.add_gridspec(2,2,height_ratios=[1,4],width_ratios=[4,1],wspace=.05,hspace=.05)
        ax=fig.add_subplot(gs[1,0]); top=fig.add_subplot(gs[0,0],sharex=ax); right=fig.add_subplot(gs[1,1],sharey=ax)
        ax.scatter(d.x,d.y,color=c[0],s=o["point_size"],marker=o["marker"],alpha=o["alpha"])
        if k=="marg_hist":
            top.hist(d.x,bins=o["bins"],color=c[1]); right.hist(d.y,bins=o["bins"],orientation="horizontal",color=c[1])
        else:
            top.boxplot(d.x,vert=False); right.boxplot(d.y)
        top.tick_params(labelbottom=False); right.tick_params(labelleft=False)
        return ax
    ax=fig.subplots()
    if k in ("scatter","reg","count","bubble"):
        if k=="count":
            p=d.groupby(["x","y"]).size().reset_index(name="n")
            im=ax.scatter(p.x,p.y,s=o["point_size"]*p.n,marker=o["marker"],c=p.n,cmap=o["cmap"]); fig.colorbar(im,ax=ax,label="频数")
        elif k=="bubble":
            if (d.z<0).any() or d.z.max()<=0: raise ValueError("气泡大小必须非负且至少有一个正值。")
            for i,(g,v) in enumerate(d.groupby("g",sort=False)):
                col=c[i%len(c)]; ax.scatter(v.x,v.y,s=o["point_size"]*v.z/d.z.max(),label=g,marker=o["marker"],color=col,alpha=o["alpha"])
                pts=v[["x","y"]].drop_duplicates().to_numpy()
                if len(pts)>=3 and np.linalg.matrix_rank(pts-pts.mean(axis=0))==2:
                    edge=pts[ConvexHull(pts).vertices]; ax.fill(*edge.T,color=col,alpha=.14,edgecolor=col,linewidth=lw)
        else:
            ax.scatter(d.x,d.y,s=o["point_size"],marker=o["marker"],color=c[0],alpha=o["alpha"])
            if k=="reg":
                if d.x.nunique()<2: raise ValueError("线性回归至少需要两个不同的 X 值。")
                fit=linregress(d.x,d.y); xx=np.array([d.x.min(),d.x.max()])
                label=f"OLS · R²={fit.rvalue**2:.3f}" if d.y.nunique()>1 else "OLS · R² 无定义"
                ax.plot(xx,fit.intercept+fit.slope*xx,color=c[1],lw=lw,linestyle=o["line_style"],label=label)
        if o["identity"]:
            bounds=[min(d.x.min(),d.y.min()),max(d.x.max(),d.y.max())]; ax.plot(bounds,bounds,"--",color="#727982",lw=lw,label="1:1")
    elif k in DISTRIB:
        distribution(ax,d,k,c,lw,o["error"],o)
    elif k in DIVERGE|RANK:
        v=d.groupby("g",sort=False).y.mean().sort_values(); iy=np.arange(len(v))
        colors=[c[1] if k in DIVERGE and n<0 else c[0] for n in v]
        ax.axvline(0,lw=.8,color="#89919a")
        if k in ("rank_bar","div_bar"): ax.barh(iy,v,color=colors)
        elif k=="div_text":
            span=abs(v).max()*.25+.01
            ax.set_xlim(min(v.min(),0)-span,max(v.max(),0)+span)
            for j,(n,col) in enumerate(zip(v,colors)): ax.text(n,j,f"{n:+.2g}",ha="center",va="center",color=col)
            ax.set_ylim(-.5,len(v)-.5)
        else:
            if k in ("div_lolli","lollipop"): ax.hlines(iy,0,v,colors=colors,lw=lw)
            ax.scatter(v,iy,c=colors)
        ax.set_yticks(iy,v.index)
    elif k=="div_area":
        v=d.groupby("x").y.mean(); xx=v.index.to_numpy()
        ax.plot(xx,v,color=c[0],lw=lw)
        for positive,col in [(v>=0,c[0]),(v<0,c[1])]:
            ax.fill_between(xx,0,v,where=positive,interpolate=True,color=col,alpha=.5)
    elif k in ("slope","dumbbell"):
        v=d.groupby("g",sort=False)[["x","y"]].mean()
        for i,(g,row) in enumerate(v.iterrows()):
            if k=="slope": ax.plot([0,1],row.to_numpy(),marker="o",color=c[i%len(c)],label=g,lw=lw)
            else:
                ax.plot(row.to_numpy(),[i,i],color="#b6b9be",lw=lw)
                for j,col in enumerate(["x","y"]): ax.scatter(row[col],i,color=c[j],label=f[col] if i==0 else None)
        if k=="slope": ax.set_xticks([0,1],[f["x"],f["y"]])
        else: ax.set_yticks(range(len(v)),v.index)
    elif k in ("hist","density","hist_kde"):
        if k!="density": ax.hist(d.y,bins=o["bins"],density=k=="hist_kde",color=c[0],alpha=.65)
        if k!="hist":
            if d.y.nunique()<2: raise ValueError("密度估计需要至少两个不同值。")
            xx=np.linspace(d.y.min(),d.y.max(),180); yy=gaussian_kde(d.y)(xx)
            ax.plot(xx,yy,color=c[1],lw=lw); ax.fill_between(xx,0,yy,color=c[0],alpha=.15)
    elif k=="cat_hist":
        v=d.g.value_counts(sort=False); ax.bar(v.index,v,color=c[0])
    elif k=="pyramid":
        w=d.pivot_table(index="g",columns="h",values="y",aggfunc="sum")
        if w.isna().any().any(): raise ValueError("金字塔的类别与系列组合不完整，不能将缺测视为零。")
        if len(w.columns)!=2 or (d.y<0).any(): raise ValueError("金字塔需要两种系列和非负数量。")
        for i,h in enumerate(w): ax.barh(w.index,w[h]*(-1 if i==0 else 1),label=h,color=c[i])
        ax.xaxis.set_major_formatter(mpl.ticker.FuncFormatter(lambda x,pos:f"{abs(x):g}"))
    elif k in COMPOSITION:
        v=d.groupby("g",sort=False).y.sum(); cols=[c[i%len(c)] for i in range(len(v))]
        if k=="bar": ax.bar(v.index,v,color=cols)
        else:
            if (d.y<0).any() or v.sum()<=0: raise ValueError("组成图需要非负数值且总量大于零。")
            if k=="pie": ax.pie(v,labels=v.index,colors=cols,autopct="%.1f%%")
            elif k=="treemap":
                import squarify
                pos=v[v>0].sort_values(ascending=False)
                squarify.plot(sizes=pos,label=[f"{g}\n{n/v.sum():.1%}" for g,n in pos.items()],color=cols,ax=ax,pad=True)
                ax.axis("off")
            else:
                raw=v/v.sum()*100; counts=np.floor(raw).astype(int)
                order=np.argsort(-(raw-counts).to_numpy(),kind="stable")
                counts.iloc[order[:100-int(counts.sum())]]+=1
                i=0
                for n,col in zip(counts,cols):
                    for _ in range(n):
                        ax.add_patch(Rectangle((i%10,i//10),.92,.92,color=col)); i+=1
                ax.set(xlim=(0,10),ylim=(0,10),aspect="equal"); ax.axis("off")
                ax.legend(handles=[Patch(color=col,label=str(g)) for g,col in zip(v.index,cols)],loc="center left",bbox_to_anchor=(1,.5))
    else: raise ValueError(f"未知模板：{k}")
    return ax

def labels(k,f):
    if k in MATRIX or k in ("slope","waffle","treemap","pie","acf","ccf","calendar","season","decompose"): return "", ""
    if k in DIVERGE|RANK or k in ("joy","strip"): return f["y"],f["g"]
    if k=="dumbbell": return "",f["g"]
    if k in ("hist","density","hist_kde"): return f["y"],"频数" if k=="hist" else "概率密度"
    if k=="cat_hist": return f["g"],"记录数"
    if k=="pyramid": return f["y"],f["g"]
    return f.get("t") or f.get("x") or f.get("g",""),f.get("y","")

from threading import RLock
RENDER_LOCK=RLock()

def render(df,spec,fields,options,derived=None):
    with RENDER_LOCK:
        return _render(df,spec,fields,options,derived)

def _render(df,spec,fields,options,derived=None):
    k=spec["id"]; o={**default_settings(spec),**options}
    if o["numeric_x"] and k not in ("time","multi_time"): raise ValueError("本模板需要日期横轴。")
    if not (2<=o["width"]<=18 and 2<=o["height"]<=18 and 72<=o["dpi"]<=1200):
        raise ValueError("图幅必须为 2–18 英寸，分辨率为 72–1200 dpi。")
    if o["width"]*o["height"]*o["dpi"]**2>64000000:
        raise ValueError("输出超过 6400 万像素，请减小尺寸或分辨率。")
    if not (.2<=o["lw"]<=6 and 0<o["alpha"]<=1 and 1<=o["point_size"]<=500):
        raise ValueError("线宽、透明度或点面积超出可用范围。")
    d=prepare(df,spec,fields,derived,o["numeric_x"]); colors=list(PALETTES[o["palette"]])
    if o["color"]: colors[0]=o["color"]
    for lo,hi in [o["limits"][:2],o["limits"][2:]]:
        if lo is not None and hi is not None and lo>=hi: raise ValueError("坐标下限必须小于上限。")
    with mpl.rc_context({"font.family":"sans-serif","font.sans-serif":[o["font"],"Microsoft YaHei","SimHei","Noto Sans CJK SC","DejaVu Sans"],
                         "axes.unicode_minus":False,"pdf.fonttype":42,"svg.fonttype":"path","font.size":o["fontsize"],
                         "axes.spines.top":o["frame"],"axes.spines.right":o["frame"],"axes.linewidth":o["axis_width"]}):
        fig=Figure(figsize=(o["width"],o["height"]),layout="constrained",facecolor="white")
        if k in MATRIX: ax=matrix_plot(fig,d,k,fields,o,colors)
        elif k in TIMED: ax=time_plot(fig,d,k,fields,o,colors)
        else: ax=simple_plot(fig,d,k,fields,o,colors)
        if date_pair(df,spec,fields):
            from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
            for axis in (ax.xaxis,ax.yaxis):
                locator=AutoDateLocator(minticks=3,maxticks=6)
                axis.set_major_locator(locator); axis.set_major_formatter(ConciseDateFormatter(locator))
        fig._export_dpi=o["dpi"]
        for axis in fig.axes:
            axis.tick_params(width=o["axis_width"],length=3)
        if o["grid"]:
            ax.set_axisbelow(True)
            ax.grid(True,axis="y",lw=.55,color="#d6e0e4",alpha=.75)
        if o["tick_angle"]:ax.tick_params(axis="x",labelrotation=o["tick_angle"])
        x,y=labels(k,fields)
        if o["xlabel"] or x: ax.set_xlabel(o["xlabel"] or x)
        if o["ylabel"] or y: ax.set_ylabel(o["ylabel"] or y)
        if o["title"]: fig.suptitle(o["title"],fontweight="bold")
        if o["note"]: fig.supxlabel(o["note"],fontsize=o["fontsize"]*.85)
        if any(v is not None for v in o["limits"][:2]): ax.set_xlim(*o["limits"][:2])
        if any(v is not None for v in o["limits"][2:]): ax.set_ylim(*o["limits"][2:])
        handles,names=ax.get_legend_handles_labels(); old=ax.get_legend()
        if k=="dual":
            other,labels2=fig.axes[1].get_legend_handles_labels()
            handles+=other; names+=labels2
        if o["legend"]:
            if handles: ax.legend(handles,names,fontsize="small",loc=o["legend_loc"],frameon=False)
            leg=ax.get_legend()
            if leg and o["legend_names"]:
                for label,new in zip(leg.get_texts(),o["legend_names"].split("|")): label.set_text(new.strip())
        elif old: old.remove()
    return fig,len(d)

