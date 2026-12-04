"""Optional hydrography audit. OSM river/stream ways are not automatically identified as Kou River."""
from pathlib import Path
from datetime import datetime, timezone
import json
import hashlib
import geopandas as gpd
import pandas as pd
import requests
from shapely.geometry import LineString
import matplotlib.pyplot as plt
from mapentra.core import load_boundaries,parse_sites,render_map,export_figure

def main():
    out=Path("benchmark_output/waterways")
    out.mkdir(parents=True,exist_ok=True)
    sites=parse_sites(pd.read_csv(Path(__file__).parent/"001_kou_river/sites.csv"))
    west,south,east,north=sites.total_bounds
    bbox=(south-.025,west-.025,north+.025,east+.025)
    query='[out:json][timeout:45];way["waterway"~"^(river|stream)$"]('+','.join(f'{x:.7f}' for x in bbox)+');out geom;'
    endpoint="https://overpass-api.de/api/interpreter"
    report={"source":"OpenStreetMap contributors (ODbL)","source_url":"https://www.openstreetmap.org/copyright","query":query,"endpoint":endpoint,"retrieved_utc":datetime.now(timezone.utc).isoformat(),"status":"unavailable"}
    try:
        r=requests.get(endpoint,params={"data":query},headers={"User-Agent":"Mapentra research mapping benchmark (github.com/peterDataScientia/Mapentra)"},timeout=70)
        r.raise_for_status()
        payload=r.json()
        if payload.get("remark"): raise ValueError(payload["remark"])
        (out/"overpass_response.json").write_bytes(r.content)
        report["data_sha256"]=hashlib.sha256(r.content).hexdigest()
        records=[]
        for e in payload.get("elements",[]):
            geometry=e.get("geometry",[])
            if len(geometry)<2 or any("lon" not in p or "lat" not in p for p in geometry): continue
            tags=e.get("tags",{})
            records.append({"osm_id":e["id"],"name":tags.get("name",""),"waterway":tags.get("waterway",""),"geometry":LineString([(p["lon"],p["lat"]) for p in geometry])})
        report["way_count"]=len(records)
        report["names"]=sorted({r["name"] for r in records if r["name"]})
        if not records:
            report["status"]="no mapped waterways returned"
        else:
            waterways=gpd.GeoDataFrame(records,geometry="geometry",crs=4326)
            waterways.to_file(out/"waterways.geojson",driver="GeoJSON")
            country,_=load_boundaries("TZA",0,offline=True)
            districts,_=load_boundaries("TZA",2,offline=True)
            selected=districts[districts.geometry.intersects(sites.geometry.union_all())]
            fig,_=render_map(country,districts,selected,sites,waterways=waterways)
            try:
                # Required source credit; no descriptive caption or title in the map.
                fig.text(.96,.025,"© OpenStreetMap contributors",ha="right",fontsize=6)
                for fmt in ("png","svg","pdf"):
                    (out/f"kou_river_waterways.{fmt}").write_bytes(export_figure(fig,fmt,300))
                report["unplaced_labels"]=fig.mapentra_unplaced_labels
                report["status"]="rendered; river identity not independently verified"
            finally: plt.close(fig)
    except (requests.RequestException,ValueError) as exc:
        report["error"]=str(exc)
    finally:
        (out/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        print(json.dumps(report,indent=2))

if __name__=="__main__":
    main()
