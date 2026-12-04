"""Compact boxed scientific maps; preserve site coordinates."""
import math
import numpy as np
from matplotlib.colors import LightSource, LinearSegmentedColormap
import matplotlib.patheffects as pe
from .terrain import map_bounds, terrain_grid
import geopandas as gpd
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch, Rectangle
from matplotlib.ticker import FuncFormatter, MaxNLocator
from matplotlib.transforms import Bbox
from pyproj import Transformer, Geod
from shapely.geometry import box

def _labels(ax, points, obstacles):
    fig=ax.figure
    fig.canvas.draw()
    renderer=fig.canvas.get_renderer()
    area=ax.get_window_extent(renderer).padded(-5)
    coords=[ax.transData.transform((r.geometry.x,r.geometry.y)) for r in points.itertuples()]
    occupied=list(obstacles)+[Bbox.from_bounds(x-5,y-5,10,10) for x,y in coords]
    rows=list(points.itertuples())
    # Place crowded points first, then choose the nearest collision-free offset.
    order=sorted(range(len(rows)), key=lambda i: min((math.dist(coords[i],p) for j,p in enumerate(coords) if j!=i),default=1e9))
    directions=[(1,1),(-1,1),(1,-1),(-1,-1),(1,0),(-1,0),(0,1),(0,-1)]
    unresolved=[]
    for i in order:
        r=rows[i]
        chosen=None
        for d in (5,9,14,20,28,38,50,65):
            for dx,dy in directions:
                ann=ax.annotate(str(r.site), (r.geometry.x,r.geometry.y), xytext=(d*dx,d*dy),
                    textcoords="offset points",ha="left" if dx>0 else "right" if dx<0 else "center",
                    va="bottom" if dy>0 else "top" if dy<0 else "center",
                    fontsize=8,color="#222222",path_effects=[pe.withStroke(linewidth=2,foreground="white")],zorder=9)
                ann.update_positions(renderer)
                rect=ann.get_window_extent(renderer).padded(1.5)
                if area.contains(rect.x0,rect.y0) and area.contains(rect.x1,rect.y1) and not any(rect.overlaps(p) for p in occupied):
                    chosen=(ann,rect,d,dx,dy)
                    break
                ann.remove()
            if chosen: break
        if chosen:
            ann,rect,d,dx,dy=chosen
            occupied.append(rect)
            if d>=20:
                ax.annotate("",(r.geometry.x,r.geometry.y),xytext=(d*dx,d*dy),textcoords="offset points",
                            arrowprops=dict(arrowstyle="-",color="#777777",lw=.45,shrinkA=2,shrinkB=4),zorder=8)
        else:
            unresolved.append(str(r.site))
    return unresolved

def boxed_map(country,boundaries,selected,sites,crs,color,show_labels,inset,scale,north,legend,nice_distance,waterways=None,terrain_path=None):
    has_sites=sites is not None and not sites.empty
    focus=selected.to_crs(crs)
    points=sites.to_crs(crs) if has_sites else None
    x0,y0,x1,y1=(points if has_sites else focus).total_bounds
    cx,cy=(x0+x1)/2,(y0+y1)/2
    span=max(x1-x0,y1-y0,1000)
    bounds=map_bounds(points if has_sites else focus,has_sites)
    width=bounds[2]-bounds[0]
    frame=box(*bounds)
    fig=plt.figure(figsize=(6.5,6.35),facecolor="white")
    ax=fig.add_axes([.14,.105,.82,.84]); ax.set_facecolor("#f7f7f4")
    context=boundaries.to_crs(crs)
    context=context[context.geometry.intersects(frame)].copy()
    if not context.empty:
        context.geometry=context.geometry.simplify(max(span/2500,.1),preserve_topology=True)
        context=gpd.clip(context,frame)
        if not context.empty:
            context.plot(ax=ax,color="#f7f7f4",edgecolor="none",linewidth=.0,zorder=1)
    if not has_sites:
        visible=gpd.clip(focus,frame)
        if not visible.empty:
            visible.plot(ax=ax,color=color,edgecolor="#404040",linewidth=.7,zorder=2)
    ax.set_xlim(bounds[0],bounds[2]);ax.set_ylim(bounds[1],bounds[3]);ax.set_aspect("equal")
    handles=[]
    if terrain_path is not None:
        z,t=terrain_grid(terrain_path,crs,bounds)
        # Neutral shaded relief, with actual elevation contour values (metres).
        cmap=LinearSegmentedColormap.from_list("mapentra_relief",["#faf9f2","#c7cdbd","#939e89"])
        shade=LightSource(azdeg=315,altdeg=45).shade(np.ma.masked_invalid(z),cmap=cmap,
                    vert_exag=1,dx=abs(t.a),dy=abs(t.e),blend_mode="soft")
        ax.imshow(shade,extent=(bounds[0],bounds[2],bounds[1],bounds[3]),origin="upper",zorder=1.5)
        low,high=float(np.nanmin(z)),float(np.nanmax(z))
        interval=50 if high-low>=150 else 20 if high-low>=60 else 10
        levels=np.arange(math.ceil(low/interval)*interval,high,interval)
        xs=bounds[0]+(np.arange(z.shape[1])+.5)*t.a
        ys=bounds[3]+(np.arange(z.shape[0])+.5)*t.e
        if len(levels):
            contours=ax.contour(xs,ys,z,levels=levels,colors="#777b70",linewidths=.45,alpha=.85,zorder=2.2)
            ax.clabel(contours,levels=levels[::2],fmt="%d",fontsize=6,inline=True)
            handles.append(Line2D([],[],color="#777b70",lw=.55,label=f"Contours ({interval} m)"))
        fig.mapentra_terrain_range=(low,high)
    if waterways is not None and not waterways.empty:
        streams=gpd.clip(waterways.to_crs(crs),frame)
        streams=streams[streams.geom_type.isin(["LineString","MultiLineString"])]
        if not streams.empty:
            streams.plot(ax=ax,color="#447da8",linewidth=.85,zorder=3)
            handles.append(Line2D([],[],color="#447da8",lw=1,label="Waterway"))
    if has_sites:
        dhs=points.site.astype(str).str.strip().str.upper().eq("DHS")
        for mask,marker,fill,label in [(~dhs,"o","#a52b32","Sampling site"),(dhs,"^","#1c567e","Hydropower station")]:
            if mask.any():
                part=points.loc[mask]
                ax.scatter(part.geometry.x,part.geometry.y,s=20 if marker=="o" else 31,c=fill,marker=marker,edgecolors="white",linewidths=.55,zorder=5)
                handles.append(Line2D([],[],marker=marker,linestyle="none",markerfacecolor=fill,markeredgecolor="white",markersize=5.5,label=label))
    else:
        handles.append(Patch(facecolor=color,edgecolor="#404040",label="Study area"))
    # Compact locator and legend; choose corners with no sampling points where possible.
    def occupancy(rect):
        if not has_sites: return 0
        x,y,w,h=rect
        xx=(points.geometry.x-bounds[0])/width
        yy=(points.geometry.y-bounds[1])/width
        return int(((xx>=x-.025)&(xx<=x+w+.025)&(yy>=y-.025)&(yy<=y+h+.025)).sum())
    corners=[(.735,.735,.245,.245),(.02,.735,.245,.245),(.735,.02,.245,.245),(.02,.02,.245,.245)]
    inset_rect=min(corners,key=occupancy)
    reserved=[]
    if inset:
        iax=ax.inset_axes(inset_rect); iax.set_facecolor("white")
        # Country locator uses its own suitable local projection, not the site CRS.
        cc=country.to_crs(4326).copy()
        ff=selected.to_crs(4326).copy()
        cc.geometry=cc.geometry.simplify(.005,preserve_topology=True)
        ff.geometry=ff.geometry.simplify(.002,preserve_topology=True)
        cc.plot(ax=iax,color="#e4e7e1",edgecolor="#515851",linewidth=.4)
        ff.plot(ax=iax,color=color,edgecolor="#405f55",linewidth=.4)
        if has_sites:
            lon,lat=Transformer.from_crs(crs,4326,always_xy=True).transform(cx,cy)
            iax.scatter([lon],[lat],s=10,c="#a52b32",edgecolors="white",linewidths=.3,zorder=5)
        iax.set_xticks([]);iax.set_yticks([]);iax.set_xlabel("");iax.set_ylabel("")
        for s in iax.spines.values():s.set_color("#222222");s.set_linewidth(.75)
        if "shapeName" in country and len(country)==1:
            iax.text(.04,.04,str(country.iloc[0].shapeName),transform=iax.transAxes,fontsize=7,ha="left",va="bottom")
        reserved.append(inset_rect)
    if north:
        choices=[(.025,.84,.09,.14),(.88,.84,.09,.14)]
        rect=min(choices,key=lambda r:occupancy(r)+100*any(box(r[0],r[1],r[0]+r[2],r[1]+r[3]).intersects(box(q[0],q[1],q[0]+q[2],q[1]+q[3])) for q in reserved))
        x,y,w,h=rect
        ax.annotate("",xy=(x+w/2,y+.105),xytext=(x+w/2,y+.025),xycoords="axes fraction",
                    arrowprops=dict(arrowstyle="-|>",lw=1.2,color="#222222",mutation_scale=12))
        ax.text(x+w/2,y+.12,"N",transform=ax.transAxes,ha="center",va="center",fontsize=9,path_effects=[pe.withStroke(linewidth=2,foreground="white")],zorder=11)
        reserved.append(rect)
    leg=None
    if legend and handles:
        locs=[("lower left",(.018,.018,.38,.15)),("lower right",(.602,.018,.38,.15)),("upper left",(.018,.82,.38,.16))]
        loc,rect=min(locs,key=lambda v:occupancy(v[1])+100*any(box(v[1][0],v[1][1],v[1][0]+v[1][2],v[1][1]+v[1][3]).intersects(box(q[0],q[1],q[0]+q[2],q[1]+q[3])) for q in reserved))
        leg=ax.legend(handles=handles,loc=loc,frameon=True,fancybox=False,framealpha=1,facecolor="white",edgecolor="#222222",fontsize=7.5,borderpad=.65,handletextpad=.5,labelspacing=.45)
        leg.get_frame().set_linewidth(.65)
        reserved.append(rect)
    if scale:
        length=nice_distance(width)
        rects=[(.64,.04,.33,.09),(.04,.04,.33,.09),(.34,.04,.32,.09)]
        rect=min(rects,key=lambda r:occupancy(r)+100*any(box(r[0],r[1],r[0]+r[2],r[1]+r[3]).intersects(box(q[0],q[1],q[0]+q[2],q[1]+q[3])) for q in reserved))
        x,y,w,h=rect
        start=bounds[0]+(x+(w-length/width)/2)*width
        yy=bounds[1]+(y+.025)*width
        for j in range(2):
            ax.add_patch(Rectangle((start+j*length/2,yy),length/2,width*.007,facecolor="#222222" if j==0 else "white",edgecolor="#222222",linewidth=.6,zorder=7))
        for xx,t in [(start,"0"),(start+length/2,f"{length/2000:g}" if length>=1000 else f"{length/2:g}"),(start+length,f"{length/1000:g} km" if length>=1000 else f"{length:g} m")]:
            ax.text(xx,yy+width*.018,t,ha="center",va="bottom",fontsize=7,zorder=7)
        reserved.append(rect)
    inv=Transformer.from_crs(crs,4326,always_xy=True)
    digits=3 if width<30000 else 2
    def degree(v,pos,neg):
        return f"{abs(v):.{digits}f}°{pos if v>=0 else neg}"
    ax.xaxis.set_major_locator(MaxNLocator(5));ax.yaxis.set_major_locator(MaxNLocator(5))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x,_:degree(inv.transform(x,bounds[1])[0],"E","W")))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda y,_:degree(inv.transform(bounds[0],y)[1],"N","S")))
    ax.tick_params(axis="both",direction="out",length=3,width=.65,pad=3,labelsize=7.5,top=True,right=True,labeltop=False,labelright=False)
    ax.set_xlabel("");ax.set_ylabel("")
    for s in ax.spines.values():s.set_color("#222222");s.set_linewidth(.85)
    fig.canvas.draw()
    obstacles=[]
    for x,y,w,h in reserved:
        a=ax.transAxes.transform((x,y));b=ax.transAxes.transform((x+w,y+h))
        obstacles.append(Bbox.from_extents(*a,*b))
    if leg is not None: obstacles.append(leg.get_window_extent(fig.canvas.get_renderer()))
    fig.mapentra_unplaced_labels=_labels(ax,points,obstacles) if has_sites and show_labels and len(points)<=50 else (points.site.astype(str).tolist() if has_sites and show_labels else [])
    return fig,crs
