"""Boundary retrieval, sampling validation and map rendering."""
import io
import math
import json
import re
import os
import gzip
import hashlib
import tempfile
from pathlib import Path
from datetime import datetime, timezone

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from shapely.geometry import box as geo_box
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter, MaxNLocator
import pandas as pd
import requests
from pyproj import CRS, Transformer

API = "https://www.geoboundaries.org/api/current/gbOpen"

def _decode_boundary(raw):
    data = gpd.read_file(io.BytesIO(raw))
    if data.empty or "shapeName" not in data:
        raise ValueError("No usable boundaries were returned.")
    if data.crs is None:
        data = data.set_crs(4326)
    data = data.to_crs(4326)
    data.geometry = data.geometry.make_valid()
    data = data[~data.geometry.is_empty & data.geometry.notna()].reset_index(drop=True)
    if data.empty:
        raise ValueError("No valid boundary geometries.")
    return data

def load_boundaries(iso, level, cache_dir=None, offline=None, refresh=False):
    """Cache exact upstream bytes and metadata; replay without network.
    
    Cached snapshots are used by default. Refresh explicitly to retrieve a new vintage.
    """
    if not re.fullmatch(r"[A-Z]{3}", iso) or level not in range(4):
        raise ValueError("Invalid country code or administrative level.")
    if offline is None:
        offline = os.environ.get("MAPENTRA_OFFLINE", "0") == "1"
    if offline and refresh:
        raise ValueError("Cannot refresh in offline mode.")
    cache = Path(cache_dir or os.environ.get("MAPENTRA_CACHE_DIR", "data/cache"))
    path = cache / f"{iso}_ADM{level}.json.gz"
    if path.is_file() and not refresh:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            snapshot = json.load(handle)
        raw = snapshot["geojson_text"].encode("utf-8")
        meta = snapshot["metadata"]
        if snapshot["iso"] != iso or snapshot["level"] != level or hashlib.sha256(raw).hexdigest() != meta["dataSHA256"]:
            raise ValueError(f"Boundary snapshot failed integrity check: {path}. Refresh to replace it.")
        return _decode_boundary(raw), {**meta, "retrievalMode": "cache"}
    if offline:
        raise FileNotFoundError(f"Offline boundary snapshot missing: {path}")
    response = requests.get(f"{API}/{iso}/ADM{level}/", timeout=30)
    response.raise_for_status()
    meta = response.json()
    response = requests.get(meta["gjDownloadURL"], timeout=90)
    response.raise_for_status()
    raw = response.content
    data = _decode_boundary(raw)
    meta["retrievedUTC"] = datetime.now(timezone.utc).isoformat()
    meta["dataSHA256"] = hashlib.sha256(raw).hexdigest()
    snapshot = {"iso": iso, "level": level, "metadata": meta, "geojson_text": raw.decode("utf-8")}
    cache.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=cache, suffix=".tmp")
    os.close(fd)
    try:
        with gzip.open(temp, "wt", encoding="utf-8") as handle:
            json.dump(snapshot, handle, ensure_ascii=False)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    return data, {**meta, "retrievalMode": "network"}

def parse_sites(data):
    df = data.copy()
    df.columns = df.columns.str.strip().str.lower()
    required = {"site", "latitude", "longitude"}
    if not required.issubset(df.columns) or df.columns.duplicated().any():
        raise ValueError("CSV requires unique site, latitude and longitude columns.")
    if len(df) > 5000:
        raise ValueError("At most 5,000 sites are supported in this prototype.")
    for col, limit in [("latitude", 90), ("longitude", 180)]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
        if df[col].isna().any() or not df[col].between(-limit, limit).all():
            raise ValueError(f"Invalid {col}: use WGS84 decimal degrees.")
    if df["site"].isna().any() or df["site"].astype(str).str.strip().eq("").any():
        raise ValueError("Each sampling point requires a site name.")
    return gpd.GeoDataFrame(df, geometry=gpd.points_from_xy(df.longitude, df.latitude), crs=4326)

def outside_sites(sites, selected):
    return ~sites.geometry.covered_by(selected.geometry.union_all())

def local_crs(selected):
    # Local azimuthal equidistant projection; north and scale are local.
    minx, miny, maxx, maxy = selected.total_bounds
    if maxx-minx > 120 or maxy-miny > 100:
        raise ValueError("Study area too broad or crosses the antimeridian; select a smaller area.")
    lon, lat = (minx+maxx)/2, (miny+maxy)/2
    return CRS.from_proj4(f"+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m +no_defs")

def nice_distance(width):
    target = width / 5
    if not math.isfinite(target) or target <= 0:
        raise ValueError("Invalid map extent.")
    power = 10 ** math.floor(math.log10(target))
    return max(x*power for x in (1, 2, 5) if x*power <= target)

def render_map(country, boundaries, selected, sites=None, title="", 
               color="#66a7a1", show_labels=True, inset=True, scale=True,
               north=True, legend=True, source="geoBoundaries gbOpen"):
    has_sites = sites is not None and not sites.empty
    crs = local_crs(sites if has_sites else selected)
    focus = selected.to_crs(crs)
    projected = sites.to_crs(crs) if has_sites else None
    x0,y0,x1,y1 = (projected if has_sites else focus).total_bounds
    span = max(x1-x0,y1-y0,1000)
    mx,my = (x0+x1)/2,(y0+y1)/2
    # Reserve label lanes around the sampling footprint, not the district.
    hw = max((x1-x0)/2,span*.25) + span*(.48 if has_sites and show_labels else .16)
    hh = max((y1-y0)/2,span*.25) + span*.20
    extent = (mx-hw,my-hh,mx+hw,my+hh)
    frame = geo_box(*extent)
    fig = plt.figure(figsize=(10,7.2),facecolor="white")
    ax = fig.add_axes([.31 if inset else .11,.12,.64 if inset else .84,.82])
    ax.set_facecolor("#fafafa")
    context = boundaries.to_crs(crs)
    context = context[context.geometry.intersects(frame)].copy()
    tolerance = max(span/2500, .1)
    if not context.empty:
        context.geometry = context.geometry.simplify(tolerance,preserve_topology=True)
        context = gpd.clip(context,frame)
        if not context.empty:
            context.plot(ax=ax,color="#f4f4f1",edgecolor="#a6aaa5",linewidth=.55)
    if not has_sites:
        visible = gpd.clip(focus,frame)
        visible.geometry = visible.geometry.simplify(tolerance,preserve_topology=True)
        visible.plot(ax=ax,color=color,edgecolor="#333333",linewidth=.8)
    ax.set_xlim(extent[0],extent[2]); ax.set_ylim(extent[1],extent[3]); ax.set_aspect("equal")
    handles=[]
    if has_sites:
        is_dhs = projected["site"].astype(str).str.strip().str.upper().eq("DHS")
        for mask, marker, fill, label in [(~is_dhs,"o","#b42318","Sampling site"),(is_dhs,"^","#245b8a","Hydropower station")]:
            if mask.any():
                part=projected.loc[mask]
                ax.scatter(part.geometry.x,part.geometry.y,s=25 if marker=="o" else 38,
                           marker=marker,c=fill,edgecolors="white",linewidths=.55,zorder=5)
                handles.append(Line2D([],[],marker=marker,linestyle="none",markerfacecolor=fill,
                                      markeredgecolor="white",markersize=6,label=label))
        if show_labels and len(projected)<=50:
            # Two fixed label lanes with nonoverlapping vertical spacing; points stay fixed.
            for left in (True,False):
                group=projected[(projected.geometry.x<=mx) if left else (projected.geometry.x>mx)]
                group=group.assign(_y=group.geometry.y).sort_values("_y")
                n=len(group)
                if not n: continue
                low,high=my-hh*.76,my+hh*.76
                min_gap=(high-low)/max(n-1,1)
                gap=min(span*.075,min_gap)
                ys=[max(low,min(high,float(y))) for y in group.geometry.y]
                for i in range(1,n):
                    ys[i]=max(ys[i],ys[i-1]+gap)
                if ys[-1]>high:
                    shift=ys[-1]-high; ys=[y-shift for y in ys]
                for i in range(n-2,-1,-1):
                    ys[i]=min(ys[i],ys[i+1]-gap)
                lx=mx+(-1 if left else 1)*hw*.91
                for row,ly in zip(group.itertuples(),ys):
                    ax.annotate(str(row.site),xy=(row.geometry.x,row.geometry.y),xytext=(lx,ly),
                                ha="left" if left else "right",va="center",fontsize=8 if n<=12 else 6,
                                arrowprops={"arrowstyle":"-","color":"#777777","lw":.45,"shrinkA":3,"shrinkB":4},
                                zorder=6)
    else:
        handles.append(Patch(facecolor=color,edgecolor="#333333",label="Study area"))
    inv=Transformer.from_crs(crs,4326,always_xy=True)
    def degree(value, positive, negative):
        digits=3 if has_sites and span<30000 else 2
        return f"{abs(value):.{digits}f}°{positive if value>=0 else negative}"
    # Geographic values at the bottom and left edges; no projected-axis prose.
    ax.xaxis.set_major_locator(MaxNLocator(4))
    ax.yaxis.set_major_locator(MaxNLocator(5))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x,_:degree(inv.transform(x,extent[1])[0],"E","W")))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda y,_:degree(inv.transform(extent[0],y)[1],"N","S")))
    ax.tick_params(labelsize=8,length=3,width=.6)
    for spine in ax.spines.values(): spine.set_linewidth(.7)
    if north:
        ax.annotate("N",xy=(.94,.96),xytext=(.94,.86),xycoords="axes fraction",
                    arrowprops={"arrowstyle":"-|>","color":"#222222","lw":1.2},
                    ha="center",va="center",fontsize=10,fontweight="bold")
    if scale:
        length=nice_distance(2*hw)
        start=extent[0]+.06*(2*hw); y=extent[1]+.055*(2*hh)
        ax.plot([start,start+length],[y,y],color="#222222",linewidth=2,solid_capstyle="butt")
        ax.text(start+length/2,y+.013*(2*hh),f"{length/1000:g} km" if length>=1000 else f"{length:g} m",
                ha="center",va="bottom",fontsize=8)
    if inset:
        iax=fig.add_axes([.045,.57,.225,.32])
        country_local=country.to_crs(crs).copy()
        country_local.geometry=country_local.geometry.simplify(500,preserve_topology=True)
        selected_local=focus.copy()
        selected_local.geometry=selected_local.geometry.simplify(250,preserve_topology=True)
        country_local.plot(ax=iax,color="#eeeeeb",edgecolor="#777777",linewidth=.45)
        selected_local.plot(ax=iax,color=color,edgecolor="#333333",linewidth=.4)
        if has_sites:
            iax.scatter([mx],[my],s=16,c="#b42318",edgecolors="white",linewidths=.3,zorder=5)
        iax.set_xticks([]); iax.set_yticks([])
        for spine in iax.spines.values(): spine.set_visible(False)
        if "shapeName" in country and len(country)==1:
            iax.set_title(str(country.iloc[0]["shapeName"]),fontsize=9,pad=3)
    if legend and handles:
        if inset:
            fig.legend(handles=handles,loc="upper left",bbox_to_anchor=(.045,.53),frameon=False,fontsize=9)
        else:
            fig.legend(handles=handles,loc="lower center",bbox_to_anchor=(.5,.025),ncol=2,frameon=False,fontsize=9)
    # GeoPandas may assign CRS axis titles automatically; clear them after all plotting.
    for axis in fig.axes:
        axis.set_xlabel("")
        axis.set_ylabel("")
    # No map title, caption, source prose or projection explanation in the figure.
    # Source and CRS belong in the separately exported provenance.
    return fig, crs

def export_figure(fig, fmt, dpi=300):
    if fmt not in {"png","pdf","svg"}:
        raise ValueError("Unsupported export format.")
    out=io.BytesIO()
    fig.savefig(out,format=fmt,dpi=dpi,facecolor="white",bbox_inches="tight")
    return out.getvalue()
