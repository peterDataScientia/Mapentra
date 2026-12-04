# Mapentra

**Scientific Mapping, Simplified.**

Mapentra is a research-oriented mapping application for creating study-area maps without specialized GIS expertise.

## Quick start

Use Python 3.11 or 3.12.

```bash
git clone https://github.com/peterDataScientia/Mapentra.git
cd Mapentra
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

## MVP (0.1.0-dev)

- Select a country and administrative level (ADM0–ADM3, where available).
- Select one or more study areas.
- Import optional sampling locations as CSV (site, latitude, longitude; WGS84 decimal degrees).
- Preview maps with country inset, north arrow, scale bar, legend and coordinate labels.
- Export PNG, SVG, PDF and boundary provenance.

Boundary data is retrieved from [geoBoundaries gbOpen](https://www.geoboundaries.org/api). Availability and vintage vary; verify administrative names and limits against appropriate official sources. The application is not a legal boundary authority. Internet is required for uncached downloads.

## Development status

Prototype, not yet a validated scientific release. Test cartographic accuracy, source availability and export quality before publication. Sampling locations are processed by the running application; do not upload sensitive locations to an untrusted host.

See `tests/` for offline tests. Run `python -m pytest -q` after installing pytest.

## Reproducible boundary snapshots

Mapentra saves the original geoBoundaries GeoJSON text and source metadata as compressed snapshots in `data/cache/` (or `MAPENTRA_CACHE_DIR`). Subsequent runs reuse the same vintage. SHA-256 integrity is checked on read. Set `MAPENTRA_OFFLINE=1` to prohibit boundary downloads. To replace a snapshot, use `load_boundaries("TZA", 2, refresh=True)` explicitly. Keep snapshots with your research outputs; they are not committed as mutable data to main.

The Kou River benchmark downloads ADM0 and ADM2 once, reruns in strict offline mode, and compares source hashes and spatial results. GitHub Actions artifacts include maps, reports and compressed boundary snapshots.

## Boxed layout

The default renderer uses a compact black map frame, internal locator and legend, sampling-driven extent, and measured collision-aware label placement. Labels that cannot fit are reported rather than silently overlapping. Optional WGS84 waterway GeoJSON can be uploaded; use verified line geometry and cite its source in the figure caption. No river geometry is inferred from sampling points.

## Terrain and geographic context

The Kou River benchmark now obtains real Copernicus GLO-30 DSM tiles, reprojects a clipped GeoTIFF, and renders shaded relief plus elevation contours. The source URLs, checksums, coverage and attribution are stored alongside the figure. The app accepts a georeferenced elevation GeoTIFF in metres. A missing catchment polygon is never inferred from sampling points; the displayed frame is a viewport, not a study-area boundary. Use the supplied attribution in the figure caption.
