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
from matplotlib.lines import Line2D
from matplotlib.ticker import FuncFormatter
import pandas as pd
import requests
from pyproj import CRS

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

def render_map(country, boundaries, selected, sites=None, title="Study area",
               color="#66a7a1", show_labels=True, inset=True, scale=True,
               north=True, legend=True, source="geoBoundaries gbOpen"):
    crs = local_crs(selected)
    focus = selected.to_crs(crs)
    context = boundaries.to_crs(crs)
    fig, ax = plt.subplots(figsize=(10, 8))
    fig.subplots_adjust(left=.10, right=.96, top=.90, bottom=.17)
    ax.set_facecolor("#f5f8fa")
    context.plot(ax=ax, color="#e7ebed", edgecolor="#8a959d", linewidth=.55)
    focus.plot(ax=ax, color=color, edgecolor="#263d42", linewidth=1.1)
    x0,y0,x1,y1 = focus.total_bounds
    if sites is not None and not sites.empty:
        projected = sites.to_crs(crs)
        a,b,c,d = projected.total_bounds
        x0,y0,x1,y1 = min(x0,a),min(y0,b),max(x1,c),max(y1,d)
        projected.plot(ax=ax, color="#b42318", markersize=26, edgecolor="white", linewidth=.5, zorder=5)
        if show_labels and len(projected)<=50:
            for row in projected.itertuples():
                ax.annotate(str(row.site), (row.geometry.x,row.geometry.y), xytext=(4,4),
                            textcoords="offset points", fontsize=7, zorder=6)
    pad = max(x1-x0,y1-y0,1000)*.13
    ax.set_xlim(x0-pad,x1+pad)
    ax.set_ylim(y0-pad,y1+pad)
    ax.set_aspect("equal")
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x,_: f"{x/1000:g}"))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda y,_: f"{y/1000:g}"))
    ax.tick_params(labelsize=8)
    ax.set_xlabel("Local easting (km)", fontsize=9)
    ax.set_ylabel("Local northing (km)", fontsize=9)
    ax.grid(alpha=.18, linewidth=.5)
    if north:
        ax.annotate("N", xy=(.94,.95), xytext=(.94,.84), xycoords="axes fraction",
                    arrowprops={"arrowstyle":"-|>","color":"#24333b","lw":1.7},
                    ha="center", va="center", fontsize=11, fontweight="bold")
    if scale:
        # Projected local scale (not a guarantee of uniform geodesic distance).
        lo,hi=ax.get_xlim()
        bottom,top=ax.get_ylim()
        length=nice_distance(hi-lo)
        start=lo+.05*(hi-lo)
        y=bottom+.05*(top-bottom)
        ax.plot([start,start+length],[y,y],color="black",linewidth=2.5,solid_capstyle="butt")
        ax.text(start+length/2,y+.012*(top-bottom),f"{length/1000:g} km" if length>=1000 else f"{length:g} m",
                ha="center",va="bottom",fontsize=8)
    if inset:
        iax=ax.inset_axes([.025,.69,.27,.28])
        country.plot(ax=iax,color="#e7ebed",edgecolor="#68757d",linewidth=.5)
        selected.plot(ax=iax,color=color,edgecolor="#263d42",linewidth=.4)
        iax.set_xticks([]); iax.set_yticks([])
        iax.set_title("Country context",fontsize=8,pad=3)
    if legend:
        handles=[Patch(facecolor=color,edgecolor="#263d42",label="Study area")]
        if sites is not None and not sites.empty:
            handles.append(Line2D([],[],marker="o",linestyle="none",color="#b42318",label="Sampling site"))
        fig.legend(handles=handles,loc="lower center",bbox_to_anchor=(.5,.065),ncol=2,frameon=False)
    fig.suptitle(title,fontsize=17,fontweight="semibold",y=.96)
    fig.text(.10,.035,source[:180],fontsize=7,wrap=True)
    fig.text(.10,.015,"Local azimuthal equidistant projection; scale and grid north are approximate away from map centre.",fontsize=7)
    return fig, crs

def export_figure(fig, fmt, dpi=300):
    if fmt not in {"png","pdf","svg"}:
        raise ValueError("Unsupported export format.")
    out=io.BytesIO()
    fig.savefig(out,format=fmt,dpi=dpi,facecolor="white",bbox_inches="tight")
    return out.getvalue()
