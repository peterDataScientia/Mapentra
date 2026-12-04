"""Real Copernicus GLO-30 terrain, projected to the map grid."""
import math
import hashlib
import os
from pathlib import Path
from datetime import datetime,timezone
import numpy as np
import requests
import rasterio
from rasterio.warp import reproject, transform_bounds, Resampling
from rasterio.transform import from_bounds

CREDIT="produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved"
BUCKET="https://copernicus-dem-30m.s3.amazonaws.com"

def map_bounds(focus, detailed):
    x0,y0,x1,y1=focus.total_bounds
    cx,cy=(x0+x1)/2,(y0+y1)/2
    width=max(x1-x0,y1-y0,1000)*(1.95 if detailed else 1.18)
    return (cx-width/2,cy-width/2,cx+width/2,cy+width/2)

def tile_url(lat,lon):
    token=f"Copernicus_DSM_COG_10_{'N' if lat>=0 else 'S'}{abs(lat):02d}_00_{'E' if lon>=0 else 'W'}{abs(lon):03d}_00_DEM"
    return f"{BUCKET}/{token}/{token}.tif"

def fetch_terrain(crs,bounds,outfile,cache_dir="data/cache/terrain"):
    """Download required tiles, then reproject to a bounded 30-m grid."""
    west,south,east,north=transform_bounds(crs,"EPSG:4326",*bounds,densify_pts=21)
    if east<=west or north<=south or east-west>2 or north-south>2:
        raise ValueError("Automatic GLO-30 terrain is limited to local study areas (at most 2 degrees per axis).")
    urls=[tile_url(lat,lon) for lat in range(math.floor(south),math.ceil(north)) for lon in range(math.floor(west),math.ceil(east))]
    cache=Path(cache_dir); cache.mkdir(parents=True,exist_ok=True)
    n=max(2,min(1600,math.ceil((bounds[2]-bounds[0])/30)))
    m=max(2,min(1600,math.ceil((bounds[3]-bounds[1])/30)))
    transform=from_bounds(*bounds,n,m)
    z=np.full((m,n),np.nan,dtype="float32")
    sources=[]
    for url in urls:
        path=cache/url.rsplit("/",1)[-1]
        if not path.exists():
            tmp=path.with_suffix(".part")
            try:
                with requests.get(url,stream=True,timeout=(15,90)) as resp:
                    resp.raise_for_status()
                    with tmp.open("wb") as handle:
                        for chunk in resp.iter_content(1024*1024): handle.write(chunk)
                with rasterio.open(tmp) as ds:
                    if not ds.crs or ds.count!=1: raise ValueError("Unexpected DEM tile.")
                os.replace(tmp,path)
            finally:
                tmp.unlink(missing_ok=True)
        with rasterio.open(path) as ds:
            reproject(source=rasterio.band(ds,1),destination=z,src_transform=ds.transform,src_crs=ds.crs,
                      src_nodata=ds.nodata,dst_transform=transform,dst_crs=crs,dst_nodata=np.nan,
                      resampling=Resampling.bilinear,init_dest_nodata=False)
        sources.append({"url":url,"sha256":hashlib.sha256(path.read_bytes()).hexdigest()})
    coverage=float(np.isfinite(z).mean())
    if coverage<.99:
        raise ValueError(f"Terrain coverage insufficient ({coverage:.1%}); no synthetic fill.")
    outfile=Path(outfile);outfile.parent.mkdir(parents=True,exist_ok=True)
    with rasterio.open(outfile,"w",driver="GTiff",height=m,width=n,count=1,dtype="float32",crs=crs,
                       transform=transform,nodata=np.nan,compress="deflate") as ds:
        ds.write(z,1);ds.update_tags(source="Copernicus GLO-30",attribution=CREDIT)
    return {"source":"Copernicus GLO-30 DSM","attribution":CREDIT,"retrieved_utc":datetime.now(timezone.utc).isoformat(),
            "coverage_fraction":coverage,"elevation_min_m":float(np.nanmin(z)),"elevation_max_m":float(np.nanmax(z)),
            "grid_spacing_m":[abs(transform.a),abs(transform.e)],"tiles":sources}

def terrain_grid(path,crs,bounds):
    """Read a real georeferenced raster into a bounded map grid."""
    n=max(2,min(1600,math.ceil((bounds[2]-bounds[0])/30)))
    m=max(2,min(1600,math.ceil((bounds[3]-bounds[1])/30)))
    transform=from_bounds(*bounds,n,m)
    z=np.full((m,n),np.nan,dtype="float32")
    with rasterio.open(path) as ds:
        if ds.crs is None: raise ValueError("Terrain GeoTIFF must have a CRS.")
        reproject(source=rasterio.band(ds,1),destination=z,src_transform=ds.transform,src_crs=ds.crs,
                  src_nodata=ds.nodata,dst_transform=transform,dst_crs=crs,dst_nodata=np.nan,
                  resampling=Resampling.bilinear)
    if np.isfinite(z).mean()<.99:
        raise ValueError("Terrain GeoTIFF does not cover the map extent.")
    return z,transform
