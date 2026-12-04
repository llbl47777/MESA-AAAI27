# -*- coding: utf-8 -*-
"""Regenerate all seven empirical figures used by the supplement."""
import argparse
import json, os
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import matplotlib.patheffects as pe

plt.rcParams.update({
    "pdf.fonttype":42,"ps.fonttype":42,"font.family":"serif","font.serif":["DejaVu Serif"],
    "mathtext.fontset":"dejavuserif","font.size":8,"axes.labelsize":8,"axes.titlesize":8,
    "xtick.labelsize":7,"ytick.labelsize":7,"legend.fontsize":7,"axes.linewidth":0.6,
    "legend.frameon":False,"xtick.major.width":0.6,"ytick.major.width":0.6,
    "xtick.major.size":2.5,"ytick.major.size":2.5,"lines.solid_capstyle":"round",
})
C={"blue":"#0072B2","orange":"#E69F00","green":"#009E73","verm":"#D55E00","sky":"#56B4E9",
   "purple":"#CC79A7","yellow":"#F0E442","black":"#000000"}
HOSTS=["lns2","balance","address","tackle","tackle_alns"]
HCOL={"lns2":C["blue"],"balance":C["orange"],"address":C["green"],"tackle":C["verm"],"tackle_alns":C["purple"]}
HLAB={"lns2":"LNS2","balance":"BALANCE","address":"ADDRESS","tackle":"TACKLE","tackle_alns":"ALNS rep."}
HALO=[pe.withStroke(linewidth=1.6,foreground="white")]
WD=Path("data_release/breadth/aggregates")
OUT=Path("reproduced/figures")
W=lambda f: json.loads((WD/f).read_text(encoding="utf-8"))
def save(fig,name):
    OUT.mkdir(parents=True,exist_ok=True)
    fig.savefig(OUT/(name+".pdf"),bbox_inches="tight",pad_inches=0.02)
    fig.savefig(OUT/(name+".png"),bbox_inches="tight",pad_inches=0.02,dpi=300)
    plt.close(fig); print("wrote",name)
def nospines(ax):
    for s in ("top","right"): ax.spines[s].set_visible(False)
def bt(l): return 100*(1-np.exp(l/100.0))

# ---------------------------------------------------------------- 1. permap heat
def fig_permap_heat():
    fp=W("A_full_permap.json")
    regorder=["warehouse","city","game","dispersed","maze","room"]
    cells=sorted(fp["lns2"],key=lambda c:(regorder.index(c["regime"]),c["map"],c["N"]))
    lab=[f"{c['map']}.N{c['N']}" for c in cells]
    cellregs=[c["regime"] for c in cells]
    M=np.full((len(cells),len(HOSTS)),np.nan)
    idx={(c["map"],c["N"]):i for i,c in enumerate(cells)}
    for j,h in enumerate(HOSTS):
        for c in fp[h]:
            M[idx[(c["map"],c["N"])],j]=c["bt_hl"]
    fig,ax=plt.subplots(figsize=(3.35,7.7))
    im=ax.imshow(M,aspect="auto",cmap="RdBu",vmin=-25,vmax=25)
    ax.set_xticks(range(len(HOSTS)))
    ax.set_xticklabels(["LNS2","BAL.","ADDR.","TACK.","ALNS"],fontsize=6.2,rotation=25,ha="left")
    ax.set_yticks(range(len(cells))); ax.set_yticklabels(lab,fontsize=4.9)
    ax.xaxis.tick_top()
    for i in range(len(cells)):
        for j in range(len(HOSTS)):
            if not np.isnan(M[i,j]):
                v=M[i,j]; tc="white" if abs(v)>15 else "#222"
                ax.text(j,i,f"{v:.0f}",ha="center",va="center",fontsize=5.0,
                        fontweight="semibold",color=tc)
    # Light rules separate map regimes.
    for i in range(1,len(cellregs)):
        if cellregs[i] != cellregs[i-1]:
            ax.axhline(i-0.5,color="#555555",lw=0.55,zorder=4)
    # Box the sole certified regression: tackle @ room-32-32-4.N126.
    if ("room-32-32-4",126) in idx:
        ri=idx[("room-32-32-4",126)]; cj=HOSTS.index("tackle")
        ax.add_patch(Rectangle((cj-0.5,ri-0.5),1,1,fill=False,edgecolor="k",lw=1.2,zorder=5))
    cb=fig.colorbar(im,ax=ax,fraction=0.05,pad=0.03,extend="both")
    cb.set_label("delay reduction (%)  (blue = better)",fontsize=6.5); cb.ax.tick_params(labelsize=5.8)
    ax.tick_params(length=0)
    save(fig,"fig_permap_heat")

# ---------------------------------------------------------------- 2. spine small multiples
def fig_spine():
    fp=W("A_full_permap.json")
    spine=["random-32-32-20","warehouse-20-40-10-2-2","Paris_1_256","den520d","ost003d","maze-32-32-4","room-32-32-4","room-64-64-8"]
    tiers=[0.4,0.6,0.8,1.0]
    fig,axs=plt.subplots(2,4,figsize=(6.9,3.4),constrained_layout=True,sharex=True)
    for mp,ax in zip(spine,axs.flat):
        for h in HOSTS:
            rows=sorted([c for c in fp[h] if c["map"]==mp],key=lambda c:c["N"])
            if len(rows)>=4:
                y=[rows[k]["bt_hl"] for k in range(4)]
                ax.plot(tiers,y,color=HCOL[h],lw=1.3,marker="o",ms=2.6)
        ax.axhline(0,color="#999",lw=0.6,ls=(0,(2,2)))
        ax.text(0.03,0.94,mp.replace("-20-40-10-2-2","").replace("random-32-32-20","random-32"),
                transform=ax.transAxes,ha="left",va="top",fontsize=6.6,fontweight="bold")
        ax.set_xticks(tiers); ax.tick_params(labelsize=6.4); ax.grid(axis="y",alpha=0.25,lw=0.5); nospines(ax)
    handles=[plt.Line2D([0],[0],color=HCOL[h],lw=1.6,marker="o",ms=3) for h in HOSTS]
    fig.legend(handles,[HLAB[h] for h in HOSTS],loc="upper center",ncol=5,frameon=False,
               fontsize=7,bbox_to_anchor=(0.5,1.06))
    fig.supxlabel("agent-count tier ($\\times N^{\\ast}$)",fontsize=8); fig.supylabel("delay reduction (%)",fontsize=8)
    save(fig,"fig_spine")

# ---------------------------------------------------------------- 3. late-dominance dumbbell
def fig_latedom():
    an=W("anytime_tables.json"); ld=an["late_dominance"]
    rows=[]
    for e in ld:
        rows.append((e["sota"],e["map"],e["N"],e["full_t300_hl"],e["rr50_v5_t300_hl"]))
    rows.sort(key=lambda r:(r[3]-r[4]))   # full - rr50 ascending (full most-better at top)
    n=len(rows); ys=np.arange(n)[::-1]
    fig,ax=plt.subplots(figsize=(3.35,5.55))
    for (h,mp,N,f,r),y in zip(rows,ys):
        if y % 2 == 0:
            ax.axhspan(y-0.48,y+0.48,color="#f5f5f5",zorder=0)
        ax.plot([f,r],[y,y],color="#b8b8b8",lw=0.55,zorder=1)
        ax.scatter([f],[y],s=13,color=C["blue"],alpha=0.88,zorder=3)
        ax.scatter([r],[y],s=13,color=C["verm"],alpha=0.88,zorder=3)
    ax.axvline(0,color="#999",lw=0.8,ls=(0,(2,2)))
    ax.set_yticks(ys); ax.set_yticklabels([f"{HLAB[h]} / {mp[:11]}.N{N}" for h,mp,N,_,_ in rows],fontsize=4.6)
    ax.set_ylim(-0.7,n-0.3); ax.set_xlabel("$t{=}300$ paired $\\ell$ (log-points; $<0$ better)")
    ax.scatter([],[],s=14,color=C["blue"],label="MESA-Auto"); ax.scatter([],[],s=14,color=C["verm"],label=r"$\delta=50$")
    ax.legend(loc="lower left",fontsize=6.2,frameon=False,handletextpad=0.3)
    ax.tick_params(axis="y",length=0); ax.grid(axis="x",alpha=0.2,lw=0.5); nospines(ax)
    save(fig,"fig_latedom")

# ---------------------------------------------------------------- 4. side-by-regime bars
def fig_side_by_regime():
    ct=W("contrasts_tables.json")
    asg=ct["accept_side_gain"]["per_regime"]; rsg=ct["repair_side_gain"]["per_regime"]
    regs=["city","warehouse","game","dispersed","maze","room","gen:grandom","gen:gpogr","gen:gtiles","gen:gware","gen:groom","gen:gpogm","gen:gmazeb","gen:gmaze"]
    regs=[r for r in regs if r in asg and r in rsg]
    acc=[bt(asg[r]["median_l"]) for r in regs]; rep=[bt(rsg[r]["median_l"]) for r in regs]
    x=np.arange(len(regs)); w=0.38
    fig,ax=plt.subplots(figsize=(6.9,2.7),constrained_layout=True)
    b1=ax.bar(x-w/2,acc,w,color=C["green"],label="acceptance-side contribution")
    b2=ax.bar(x+w/2,rep,w,color=C["blue"],label="ordering-side contribution")
    for bars,vals in [(b1,acc),(b2,rep)]:
        for bar,v in zip(bars,vals):
            if abs(v)>=1:
                ax.text(bar.get_x()+bar.get_width()/2,v+(0.25 if v>=0 else -0.25),f"{v:.0f}",
                        ha="center",va=("bottom" if v>=0 else "top"),fontsize=6,color="#333")
    ax.axhline(0,color="#777",lw=0.7)
    labels=[("empty/random" if r=="dispersed" else r.replace("gen:","")) for r in regs]
    ax.set_xticks(x); ax.set_xticklabels(labels,rotation=30,ha="right",fontsize=6.6)
    first_generated=next((i for i,r in enumerate(regs) if r.startswith("gen:")),len(regs))
    if 0 < first_generated < len(regs):
        ax.axvline(first_generated-0.5,color="#777777",lw=0.8,ls=(0,(3,2)))
        ax.text((first_generated-1)/2,1.02,"official regimes",ha="center",va="bottom",
                fontsize=6.2,color="#555555",transform=ax.get_xaxis_transform())
        ax.text((first_generated+len(regs)-1)/2,1.02,"generated families",ha="center",va="bottom",
                fontsize=6.2,color="#555555",transform=ax.get_xaxis_transform())
    ax.set_ylabel("median delay reduction (%)")
    ax.legend(loc="upper right",frameon=False,fontsize=6.6)
    ax.grid(axis="y",alpha=0.25,lw=0.5); nospines(ax)
    save(fig,"fig_side_by_regime")

# ---------------------------------------------------------------- 5. generated ECDF grid
def fig_gen_ecdf():
    gt=W("gen_tables.json"); fam2=gt["families"]
    order=["grandom","gpogr","gtiles","gware","gpogm","gmazeb","groom","gmaze"]
    fig,axs=plt.subplots(2,4,figsize=(6.9,3.5),constrained_layout=True,sharex=True,sharey=True)
    for fam,ax in zip(order,axs.flat):
        for h in HOSTS:
            v=np.sort(np.array(fam2[fam]["per_host"][h].get("ecdf_map_hl_l",[])))
            if len(v): ax.step(v,np.arange(1,len(v)+1)/len(v),where="post",color=HCOL[h],lw=1.1)
        ax.axvline(0,color="#999",lw=0.7,ls=(0,(2,2)))
        null=(fam=="gmaze")
        ax.text(0.03,0.95,("gmaze (CONTROL)" if null else fam),transform=ax.transAxes,ha="left",va="top",
                fontsize=6.6,fontweight="bold",color=(C["verm"] if null else "#222"))
        ax.set_xlim(-45,12); ax.tick_params(labelsize=6.2); ax.grid(axis="y",alpha=0.22,lw=0.5); nospines(ax)
    handles=[plt.Line2D([0],[0],color=HCOL[h],lw=1.6) for h in HOSTS]
    fig.legend(handles,[HLAB[h] for h in HOSTS],loc="upper center",ncol=5,frameon=False,fontsize=7,bbox_to_anchor=(0.5,1.05))
    fig.supxlabel("per-map improvement $\\ell$ (log-points; $<0$ better)",fontsize=8)
    fig.supylabel("cumulative fraction of maps",fontsize=8)
    save(fig,"fig_gen_ecdf")

# ---------------------------------------------------------------- 6. lock vs load bars
def fig_lock_load():
    ab=W("absolutes.json"); hl=W("headline_tables.json")
    cells=[(r["map"],r["N"]) for r in hl["lock_decontention"]]
    data=[]
    for mp,N in cells:
        k=f"{mp}.N{N}"
        L=ab["L"]["tackle"].get(k,{}).get("stock",{}).get("med")
        A=ab["A"]["tackle"].get(k,{}).get("stock",{}).get("med")
        if L and A: data.append((mp,N,L,A,A/L))
    data.sort(key=lambda d:-d[4])
    x=np.arange(len(data)); w=0.38
    fig,ax=plt.subplots(figsize=(3.4,2.7),constrained_layout=True)
    ax.bar(x-w/2,[d[2] for d in data],w,color=C["green"],label="LOCK (8-worker)")
    ax.bar(x+w/2,[d[3] for d in data],w,color=C["orange"],label="A batch (loaded)")
    for i,d in enumerate(data):
        ax.text(i,max(d[2],d[3])*1.15,f"$\\times${d[4]:.1f}",ha="center",va="bottom",fontsize=6.5,color="#333")
    ax.set_yscale("log"); ax.set_ylabel("original-host median delay")
    shortm={"Paris_1_256":"Paris","warehouse-20-40-10-2-2":"warehouse","random-32-32-20":"random-32"}
    ax.set_xticks(x); ax.set_xticklabels([f"{shortm.get(mp,mp)}.N{N}" for mp,N,_,_,_ in data],rotation=30,ha="right",fontsize=6)
    ax.legend(loc="upper right",frameon=False,fontsize=6.6)
    ax.grid(axis="y",alpha=0.25,lw=0.5); nospines(ax)
    save(fig,"fig_lock_load")

# ---------------------------------------------------------------- 7. armgrid (per-arm bt on representative cells)
def fig_armgrid():
    aa=W("A_allarms.json")
    cells=[("tackle","warehouse-20-40-10-2-2",600),("tackle","warehouse-20-40-10-2-2",1000),
           ("lns2","warehouse-20-40-10-2-2",800),("balance","warehouse-20-40-10-2-2",600),
           ("balance","warehouse-20-40-10-2-2",1000)]
    arms=["spsa_only","v5_only","full","cart_v5"]
    acol={"spsa_only":C["green"],"v5_only":C["orange"],"full":C["blue"],"cart_v5":C["purple"]}
    alab={"spsa_only":"acceptance-only","v5_only":"ordering-only","full":"MESA-Auto","cart_v5":"Cartesian control"}
    vals={}
    for h,mp,N in cells:
        k=f"{mp}.N{N}"; vals[(h,N)]={a:aa[h][k]["arms"][a]["bt_hl"] for a in arms}
    x=np.arange(len(cells)); w=0.19
    fig,ax=plt.subplots(figsize=(3.4,2.5),constrained_layout=True)
    for i,a in enumerate(arms):
        y=[vals[(h,N)][a] for h,_,N in cells]
        ax.bar(x+(i-1.5)*w,y,w,color=acol[a],label=alab[a])
    ax.axhline(0,color="#777",lw=0.7)
    ax.set_xticks(x); ax.set_xticklabels([f"{HLAB[h]}\nN{N}" for h,_,N in cells],fontsize=6.4)
    ax.set_ylabel("delay reduction (%) vs. original")
    ax.legend(loc="upper left",frameon=False,fontsize=6.2,ncol=2,columnspacing=0.8)
    ax.grid(axis="y",alpha=0.25,lw=0.5); nospines(ax)
    save(fig,"fig_armgrid")


def main():
    global WD, OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root",type=Path,default=Path("data_release"))
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    WD=args.data_root/"breadth"/"aggregates"
    OUT=args.out
    fig_permap_heat(); fig_spine(); fig_latedom(); fig_side_by_regime()
    fig_gen_ecdf(); fig_lock_load(); fig_armgrid()
    print("ALL SUPPLEMENT FIGURES DONE ->",OUT)


if __name__=="__main__":
    main()
