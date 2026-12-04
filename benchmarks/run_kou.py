"""Live-data integration benchmark using published Kou River site coordinates."""
from pathlib import Path
import json
import os
import pandas as pd
import matplotlib.pyplot as plt
from mapentra.core import load_boundaries, parse_sites, outside_sites, render_map, export_figure

def main():
    root = Path(__file__).resolve().parent
    sites = parse_sites(pd.read_csv(root / "001_kou_river" / "sites.csv"))
    assert len(sites) == 12 and sites.site.nunique() == 12
    country, country_meta = load_boundaries("TZA", 0)
    districts, meta = load_boundaries("TZA", 2)
    assert not outside_sites(sites, country).any(), "Published points outside national boundary"
    selected = districts[districts.geometry.intersects(sites.geometry.union_all())]
    assert not selected.empty, "No intersecting districts"
    assert not outside_sites(sites, selected).any(), "Unmatched sampling locations"
    out = Path(os.environ.get("MAPENTRA_BENCHMARK_OUTPUT", "benchmark_output"))
    out.mkdir(parents=True, exist_ok=True)
    fig, crs = render_map(country, districts, selected, sites,
        title="",
        source="Sites: Gebreyohannes (2022), Fig. 3 | Boundaries: geoBoundaries gbOpen")
    unplaced_labels=fig.mapentra_unplaced_labels
    try:
        for fmt in ("png", "svg", "pdf"):
            (out / f"kou_river_administrative_context.{fmt}").write_bytes(export_figure(fig, fmt, 300))
    finally:
        plt.close(fig)
    report = {"locations": len(sites), "unplaced_labels": unplaced_labels, "sampling_stations": 11, "hydropower_stations": 1,
              "intersecting_districts": selected.shapeName.tolist(),
              "outside_country": 0, "outside_selected_districts": 0,
              "coordinate_datum": "WGS84 assumed; unconfirmed in source",
              "projection": crs.to_wkt(), "country_boundary": country_meta,
              "district_boundary": meta,
              "limitations": ["Administrative context only", "No river geometry or contours in baseline",
                              "No verified catchment geometry", "Not a historical boundary reconstruction"]}
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("locations","intersecting_districts","outside_country","outside_selected_districts")}, indent=2))

if __name__ == "__main__":
    main()
