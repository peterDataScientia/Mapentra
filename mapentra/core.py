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
               north=True, legend=True, source="geoBoundaries gbOpen", waterways=None, terrain_path=None):
    from .layout import boxed_map
    has_sites=sites is not None and not sites.empty
    crs=local_crs(sites if has_sites else selected)
    return boxed_map(country,boundaries,selected,sites,crs,color,show_labels,inset,scale,north,legend,nice_distance,waterways,terrain_path)

def export_figure(fig, fmt, dpi=300):
    if fmt not in {"png","pdf","svg"}:
        raise ValueError("Unsupported export format.")
    out=io.BytesIO()
    fig.savefig(out,format=fmt,dpi=dpi,facecolor="white",bbox_inches="tight")
    return out.getvalue()
