import json
import io
import tempfile
from pathlib import Path
import streamlit as st
import pandas as pd
import pycountry
import geopandas as gpd
import matplotlib.pyplot as plt
from mapentra.core import load_boundaries, parse_sites, outside_sites, render_map, export_figure

st.set_page_config(page_title="Mapentra", page_icon="🗺️", layout="wide")
st.title("Mapentra")
st.caption("Scientific Mapping, Simplified. | v0.1.0-dev")
st.markdown("Create a study-area map using real administrative boundaries. No GIS setup required.")

@st.cache_data(ttl=86400, show_spinner=False)
def cached_boundaries(iso, level):
    return load_boundaries(iso, level)

countries=sorted([(c.name,c.alpha_3) for c in pycountry.countries])
names=dict(countries)
default=next(i for i,(_,code) in enumerate(countries) if code=="TZA")
with st.sidebar:
    st.header("1. Study area")
    country_name=st.selectbox("Country",list(names),index=default)
    iso=names[country_name]
    level=st.selectbox("Administrative level", [0,1,2,3],index=1,
                       format_func=lambda n: ["Country (ADM0)","First-level (ADM1)","Second-level (ADM2)","Third-level (ADM3)"][n])
    st.caption("Administrative meanings and availability differ by country.")
try:
    with st.spinner("Retrieving boundary data…"):
        country,country_meta=cached_boundaries(iso,0)
        boundaries,meta=cached_boundaries(iso,level)
except Exception as exc:
    st.error(f"Boundary data unavailable: {exc}")
    st.stop()
labels={i:f"{r.shapeName} ({i+1})" for i,r in boundaries.iterrows()}
with st.sidebar:
    chosen=st.multiselect("Select study area(s)",list(labels),
                          format_func=labels.get, key=f"areas_{iso}_{level}",
                          default=[0] if level==0 else [])
    st.header("2. Sampling sites")
    st.download_button("CSV template","site,latitude,longitude\n",file_name="sampling_sites.csv")
    upload=st.file_uploader("Optional CSV",type=["csv"])
    st.header("3. Map appearance")
    title=""
    color=st.color_picker("Study area colour","#66a7a1")
    inset=st.checkbox("Country inset",True)
    scale=st.checkbox("Scale bar",True)
    north=st.checkbox("North arrow",True)
    legend=st.checkbox("Legend",True)
    labels_on=st.checkbox("Site labels",True)
    terrain_file=st.file_uploader("Optional terrain GeoTIFF (elevation in metres)",type=["tif","tiff"])
    river_file=st.file_uploader("Optional waterway GeoJSON (WGS84)",type=["geojson"])
    dpi=st.selectbox("Export resolution (PNG DPI)",[150,300,600],index=1)
if not chosen:
    st.info("Select one or more study areas in the sidebar to create a map.")
    st.stop()
selected=boundaries.loc[chosen]
sites=None
if upload is not None:
    try:
        sites=parse_sites(pd.read_csv(upload))
    except Exception as exc:
        st.error(f"Sampling data error: {exc}")
        st.stop()
    outside=outside_sites(sites,selected)
    if outside.any():
        st.warning(f"{outside.sum()} sampling site(s) fall outside the selected boundaries. Verify coordinates before export.")
        st.dataframe(sites.loc[outside,["site","latitude","longitude"]])
        if not st.checkbox("Include outside sites anyway"):
            st.stop()
source=f"geoBoundaries gbOpen | {meta.get('boundaryID','')} | {meta.get('boundaryYearRepresented','year unknown')} | {meta.get('boundarySource','')}"
try:
    waterways=None
    if river_file is not None:
        waterways=gpd.read_file(io.BytesIO(river_file.getvalue()))
        if waterways.crs is None: waterways=waterways.set_crs(4326)
        if not waterways.geom_type.isin(["LineString","MultiLineString"]).all():
            raise ValueError("Waterway file must contain only line geometries.")
    terrain_path=None
    if terrain_file is not None:
        terrain_tmp=tempfile.NamedTemporaryFile(suffix=".tif",delete=False)
        with terrain_tmp:
            terrain_tmp.write(terrain_file.getvalue())
        terrain_path=terrain_tmp.name
    fig,crs=render_map(country,boundaries,selected,sites,title,color,labels_on,inset,scale,north,legend,source,waterways=waterways,terrain_path=terrain_path)
    st.pyplot(fig,clear_figure=False)
    if fig.mapentra_unplaced_labels:
        st.warning("Labels not placed without collision: " + ", ".join(fig.mapentra_unplaced_labels))
    st.subheader("Export")
    cols=st.columns(3)
    for col,fmt,mime in zip(cols,["png","pdf","svg"],["image/png","application/pdf","image/svg+xml"]):
        col.download_button(f"Download {fmt.upper()}",export_figure(fig,fmt,dpi),file_name=f"study_area.{fmt}",mime=mime)
    provenance={"country":iso,"level":level,"selected":[labels[i] for i in chosen],
                "selected_shape_ids":selected["shapeID"].tolist() if "shapeID" in selected else [],
                "boundary":meta,"country_boundary":country_meta,"projection":crs.to_wkt(),
                "dpi":dpi,"style":{"title":title,"color":color,"inset":inset,"scale":scale,"north":north,"legend":legend,"site_labels":labels_on},
                "sites_count":0 if sites is None else len(sites),
                "unplaced_labels":fig.mapentra_unplaced_labels,
                "waterways_file":river_file.name if river_file is not None else None,
                "terrain_file":terrain_file.name if terrain_file is not None else None}
    st.download_button("Download map provenance",json.dumps(provenance,indent=2),file_name="map_provenance.json",mime="application/json")
    with st.expander("Boundary source and limitations"):
        st.json(meta)
        st.caption("Check boundary vintage and administrative names. North indicates local grid north; scale is approximate away from the projection centre. Wide or antimeridian-crossing areas are not supported.")
except Exception as exc:
    st.error(f"Map rendering failed: {exc}")
finally:
    if "terrain_path" in locals() and terrain_path is not None:
        Path(terrain_path).unlink(missing_ok=True)
    plt.close("all")
