"""Strict terrain benchmark. Never substitutes synthetic elevation."""
import json
from pathlib import Path
import pandas as pd
import geopandas as gpd
import matplotlib.pyplot as plt
from mapentra.core import load_boundaries,parse_sites,render_map,export_figure,local_crs
from mapentra.terrain import fetch_terrain,map_bounds

def main():
    out=Path("benchmark_output/terrain")
    out.mkdir(parents=True,exist_ok=True)
    sites=parse_sites(pd.read_csv(Path(__file__).parent/"001_kou_river/sites.csv"))
    country,_=load_boundaries("TZA",0,offline=True)
    districts,_=load_boundaries("TZA",2,offline=True)
    selected=districts[districts.geometry.intersects(sites.geometry.union_all())]
    crs=local_crs(sites)
    bounds=map_bounds(sites.to_crs(crs),True)
    terrain=out/"copernicus_glo30.tif"
    report=fetch_terrain(crs,bounds,terrain)
    water=Path("benchmark_output/waterways/waterways.geojson")
    waterways=gpd.read_file(water) if water.exists() else None
    fig,_=render_map(country,districts,selected,sites,waterways=waterways,terrain_path=terrain)
    try:
        if waterways is not None:
            fig.text(.96,.025,"© OpenStreetMap contributors",ha="right",fontsize=6)
        for fmt in ("png","pdf","svg"):
            (out/f"kou_terrain.{fmt}").write_bytes(export_figure(fig,fmt,300))
        report["unplaced_labels"]=fig.mapentra_unplaced_labels
        report["waterways_present"]=waterways is not None
        report["limitations"]=["Study-area polygon unavailable; rectangular display extent is not a catchment boundary.","Mapped waterways not independently identified as Kou River.","DSM includes vegetation and built structures."]
        (out/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        (out/"figure_caption_attribution.txt").write_text(report["attribution"]+"\n"+("© OpenStreetMap contributors (https://www.openstreetmap.org/copyright)\n" if waterways is not None else "")+"Sampling coordinates: Gebreyohannes (2022), Figure 3. Administrative boundaries: geoBoundaries gbOpen.\n",encoding="utf-8")
        print(json.dumps(report,indent=2))
    finally: plt.close(fig)

if __name__=="__main__":
    main()
