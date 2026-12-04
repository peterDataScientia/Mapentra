# Benchmark 001 — Kou River, Tanzania

Source: Gebreyohannes, N. M. (2022). Contamination Assessment and Optimization of Coagulation-Flocculation-Sedimentation Water Treatment Process for Kou River in Northern Tanzania. MSc dissertation, NM-AIST. Figure 3, printed p. 19 (PDF page 36).

[Original dissertation](https://dspace.nm-aist.ac.tz/server/api/core/bitstreams/1072c741-03a5-4c0a-8fab-52f1b8541158/content#page=36)

Coordinates transcribed from the figure's published location table and converted from DMS to signed decimal degrees (south negative, east positive). WGS84 assumed; original datum has not been confirmed. Includes 11 sampling stations and one hydropower station (DHS). No fabricated coordinates.

The first benchmark runs the existing Mapentra engine with current gbOpen ADM0 and ADM2 boundaries. Districts are selected by spatial intersection with the reported locations, not by guessing names. Output is administrative context, not a reconstruction of the original river/catchment boundary. River geometry, contours, distinct DHS symbology and local-scale layout are not implemented in this first benchmark. Compare the generated map with the source figure before accepting scientific accuracy.

Run from repository root: `python -m benchmarks.run_kou`. Outputs are placed in `benchmark_output/`.
