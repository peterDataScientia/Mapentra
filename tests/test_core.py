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
