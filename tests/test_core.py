import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box
from mapentra.core import parse_sites, outside_sites, render_map, export_figure, nice_distance
import matplotlib.pyplot as plt

def test_sites():
    data=pd.DataFrame({"site":["A","B"],"latitude":[-8,-9],"longitude":[35,40]})
    sites=parse_sites(data)
    selected=gpd.GeoDataFrame(geometry=[box(34,-9,36,-7)],crs=4326)
    assert outside_sites(sites,selected).tolist()==[False,True]

def test_invalid_sites():
    with pytest.raises(ValueError):
        parse_sites(pd.DataFrame({"site":["A"],"latitude":[100],"longitude":[35]}))

def test_render():
    country=gpd.GeoDataFrame(geometry=[box(30,-12,40,-1)],crs=4326)
    selected=gpd.GeoDataFrame(geometry=[box(34,-9,36,-7)],crs=4326)
    fig,crs=render_map(country,selected,selected)
    try:
        assert crs.is_projected
        assert export_figure(fig,"png",150).startswith(b"\x89PNG")
        assert export_figure(fig,"pdf").startswith(b"%PDF")
        assert b"<svg" in export_figure(fig,"svg")
    finally:
        plt.close(fig)

def test_scale():
    assert nice_distance(10000)==2000

def test_cache_offline(tmp_path, monkeypatch):
    import json
    from mapentra import core
    from unittest.mock import Mock
    raw = json.dumps({"type":"FeatureCollection","features":[
        {"type":"Feature","properties":{"shapeName":"Test"},
         "geometry":{"type":"Polygon","coordinates":[[[34,-9],[36,-9],[36,-7],[34,-7],[34,-9]]]}}
    ]}).encode("utf-8")
    first=Mock()
    first.json.return_value={"gjDownloadURL":"https://example.invalid/boundary.geojson","boundaryID":"test"}
    second=Mock()
    second.content=raw
    getter=Mock(side_effect=[first,second])
    monkeypatch.setattr(core.requests,"get",getter)
    a,ma=core.load_boundaries("TZA",2,cache_dir=tmp_path)
    assert getter.call_count==2 and ma["retrievalMode"]=="network"
    getter.side_effect=AssertionError("Offline mode attempted network")
    b,mb=core.load_boundaries("TZA",2,cache_dir=tmp_path,offline=True)
    assert getter.call_count==2 and mb["retrievalMode"]=="cache"
    assert ma["dataSHA256"]==mb["dataSHA256"]
    assert a.geometry.equals(b.geometry)
    with pytest.raises(FileNotFoundError):
        core.load_boundaries("TZA",1,cache_dir=tmp_path,offline=True)

def test_cache_integrity(tmp_path):
    import gzip
    import json
    from mapentra.core import load_boundaries
    with gzip.open(tmp_path/"TZA_ADM0.json.gz","wt",encoding="utf-8") as handle:
        json.dump({"iso":"TZA","level":0,"metadata":{"dataSHA256":"invalid"},"geojson_text":"{}"},handle)
    with pytest.raises(ValueError,match="integrity"):
        load_boundaries("TZA",0,cache_dir=tmp_path,offline=True)

def test_sampling_extent_and_no_clutter():
    country=gpd.GeoDataFrame(geometry=[box(30,-12,40,-1)],crs=4326)
    selected=gpd.GeoDataFrame(geometry=[box(34,-9,36,-3)],crs=4326)
    sites=parse_sites(pd.DataFrame({"site":["S1","S2","DHS"],"latitude":[-4.00,-4.01,-4.02],"longitude":[35.64,35.65,35.66]}))
    fig,crs=render_map(country,selected,selected,sites,title="Do not display this",source="Do not display this either")
    try:
        ax=fig.axes[0]
        assert ax.get_xlim()[1]-ax.get_xlim()[0]<10000
        assert fig._suptitle is None
        assert not fig.texts
        assert not ax.get_xlabel() and not ax.get_ylabel()
        assert len(ax.collections)>=2
    finally:
        plt.close(fig)

def test_boxed_label_placement():
    country=gpd.GeoDataFrame(geometry=[box(30,-12,40,-1)],crs=4326)
    selected=gpd.GeoDataFrame(geometry=[box(34,-9,36,-3)],crs=4326)
    sites=parse_sites(pd.DataFrame({"site":["S1","S2","S3"],"latitude":[-4,-4.0001,-4.02],"longitude":[35.64,35.6401,35.66]}))
    fig,crs=render_map(country,selected,selected,sites)
    try:
        assert fig.mapentra_unplaced_labels == []
        assert fig._suptitle is None
        assert all(s.get_visible() for s in fig.axes[0].spines.values())
    finally:
        plt.close(fig)

def test_terrain_render(tmp_path):
    import numpy as np
    import rasterio
    from rasterio.transform import from_bounds
    from mapentra.core import local_crs
    from mapentra.terrain import map_bounds,tile_url
    assert "S05_00_E035_00" in tile_url(-5,35)
    country=gpd.GeoDataFrame(geometry=[box(30,-12,40,-1)],crs=4326)
    selected=gpd.GeoDataFrame(geometry=[box(34,-9,36,-3)],crs=4326)
    sites=parse_sites(pd.DataFrame({"site":["S1","S2"],"latitude":[-4,-4.02],"longitude":[35.64,35.66]}))
    crs=local_crs(sites)
    extent=map_bounds(sites.to_crs(crs),True)
    path=tmp_path/"fixture.tif"
    with rasterio.open(path,"w",driver="GTiff",height=128,width=128,count=1,dtype="float32",crs=crs,
                       transform=from_bounds(*extent,128,128)) as ds:
        ds.write(np.linspace(1000,1300,128*128,dtype="float32").reshape(128,128),1)
    fig,_=render_map(country,selected,selected,sites,terrain_path=path)
    try:
        assert len(fig.axes[0].images)==1
        assert fig.mapentra_terrain_range[1]>fig.mapentra_terrain_range[0]
    finally: plt.close(fig)
