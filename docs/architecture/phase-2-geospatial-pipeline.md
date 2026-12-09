# Phase 2 — Geospatial Data Discovery and Pipeline Design

**Status:** architecture baseline plus the completed first authorized AHN6 DTM pilot; other data acquisition and processing remain pending
**Reviewed:** 2026-12-09

## 1. Scope and constraints

This document designs a bounded, reproducible pipeline for Rotterdam Centrum and records the first authorized AHN6 DTM diagnostic. Other dataset acquisition/processing, package installation, and Cesium application changes remain out of scope. Dataset coverage, terms, and service capabilities must be checked against current metadata before each acquisition.

The project Python environment already contains GeoPandas, Shapely, PyProj, Rasterio, laspy, and lazrs. These libraries support vector/raster/point-cloud inspection and clipping, but do not by themselves constitute a complete 3D Tiles compiler. Keep source processing separate from browser visualization and do not claim a GeoPackage, LAZ, or GeoTIFF is directly a Cesium terrain/3D Tiles product.

## 2. Bounded pilot area and CRS

Use the configured Rotterdam center, longitude **4.4777°**, latitude **51.9244°** (WGS 84 / EPSG:4326). Its transformed center is approximately **(92,438.466 m E, 437,716.030 m N)** in Amersfoort / RD New (EPSG:28992). Define the discovery AOI as a 3,000 m × 3,000 m square centered on that projected point and the first diagnostic AOI as a 250 m × 250 m square centered on the same point:

| CRS | Extent |
|---|---|
| EPSG:28992 (exact clipping AOI) | xmin 90,938.466; ymin 436,216.030; xmax 93,938.466; ymax 439,216.030 metres |
| EPSG:4326 (conservative, outward-rounded query envelope for 3 km AOI) | west 4.455616; south 51.910748; east 4.499771; north 51.938048 degrees |
| EPSG:28992 (exact first diagnostic AOI) | xmin 92,313.466; ymin 437,591.030; xmax 92,563.466; ymax 437,841.030 metres |

The geographic values are the transformed corner envelope rounded outward to six decimals (west/south down, east/north up); they are a conservative query envelope, not a clipping geometry. Use the exact projected square polygons as the authoritative AOIs. The 250 m diagnostic AOI fits wholly inside AHN6 grid cell `92000_437000` (E 92,000–93,000 m, N 437,000–438,000 m). A 500 m × 500 m square centered here also fits wholly inside that same cell: its bounds are E 92,188.466–92,688.466 m and N 437,466.030–437,966.030 m. It therefore does **not** intersect four AHN6 cells. A 1,000 m × 1,000 m square centered here crosses both the E=92,000 m and N=438,000 m cell boundaries and intersects four cells; this distinction is based on the square's full side length, not a 500 m half-width. Transform explicitly with PyProj (`always_xy=True`) and confirm the source service's axis order and CRS support before constructing requests. Do not send a 2D EPSG:28992 bbox to an API that requires a compound/3D CRS without following that API's documented CRS and axis-order rules.

The 3 km square is a discovery boundary, not a commitment to download every point cloud intersecting it. Begin with the 250 m diagnostic AOI in the central AHN6 tile, with a modest buffer only if a later analysis requires edge context and with all buffer dimensions recorded. Keep final products clipped to the authoritative AOI and record the actual bounds used.

## 3. Official source findings

### 3.1 3DBAG

The [official 3DBAG documentation](https://docs.3dbag.nl/en/) describes a national 3D building dataset derived from BAG building records and AHN elevation observations. The documented building geometry detail levels are **LoD 1.2**, **LoD 1.3**, and **LoD 2.2**. The dataset represents BAG buildings, not a complete terrain, vegetation, or street-object model. Source lineage is version-dependent; current documentation describes a BAG 2.0 basis and AHN3/AHN4-derived height data, so do not equate 3DBAG's source vintage with the newest AHN release.

Documented delivery options include:

- **3D Tiles:** the preferred browser delivery path where the national hosted tileset's coverage and current version meet the application need. The official [web-service documentation](https://docs.3dbag.nl/en/delivery/webservices/) links current service details. Cesium can stream the hosted tileset without downloading a national archive. Do not hardcode a versioned tileset URL from an old example; resolve the current version from official documentation/metadata at implementation time.
- **3D API:** documented API at `https://api.3dbag.nl`, exposing building features in CityJSON-family representations. The API documentation describes EPSG:7415 (Amersfoort / RD New + NAP) for feature coordinates and documents bbox and per-building retrieval/pagination. Read the current API/OpenAPI description for request parameter names, axis ordering, limits, and supported output immediately before use; do not infer a URL template from examples.
- **GeoPackage:** official [GeoPackage delivery](https://docs.3dbag.nl/en/delivery/gpkg/) offers per-tile packages as well as a very large national package. Prefer an intersecting per-tile package or documented area service; avoid the national package. Layers separate LoD/geometry representations and can include 2D and 3D data.
- **CityJSON:** official [CityJSON delivery](https://docs.3dbag.nl/en/delivery/cityjson/) provides building geometry and attributes. A CityJSON-specific tool is not among the currently approved installed libraries, so use only if an approved parser is selected later.
- **WFS/WMS:** documented for feature/map access; WMS is imagery, not a substitute for 3D geometry. Verify layer names, paging, CRS, service limits, and current status from capabilities before use.

Useful documented attributes include BAG identification (`identificatie`), original construction year (`oorspronkelijkbouwjaar`), status, LoD-specific height/area metrics, and geometry/quality indicators (including validity/quality flags). Field names and availability vary by delivery format and LoD; inspect the chosen release schema rather than assuming every field exists. The schema is described in the [official attribute reference](https://docs.3dbag.nl/en/schema/attributes/).

Keep these reference systems distinct at every interface:

- **EPSG:28992 — Amersfoort / RD New:** projected horizontal coordinates in metres.
- **EPSG:5709 — NAP height:** Dutch vertical datum, with elevations in metres; these are orthometric heights, not WGS 84 ellipsoidal heights.
- **EPSG:7415 — Amersfoort / RD New + NAP height:** compound horizontal and vertical CRS used by the AHN products and documented 3DBAG API.
- **EPSG:4978 — WGS 84 geocentric:** Earth-centred Cartesian coordinates (X/Y/Z in metres) documented for the published 3DBAG 3D Tiles.

Before any NAP-to-ellipsoid/4978 transformation, verify the available PyProj coordinate operation, its area of use and accuracy, and the availability of every required geoid/grid file. Record the selected operation and grid versions. If the required operation or grid is unavailable, stop; do not silently transform horizontal coordinates alone or relabel NAP Z as ellipsoidal height.

3DBAG documentation states **CC BY 4.0**. Retain the required source attribution and release/version in dataset provenance and derived-product metadata. Confirm the exact license notice on the release actually used.

**Recommended Rotterdam delivery by purpose:** use hosted 3D Tiles for browser visualization; use the 3DBAG 3D API for bounded feature extraction by documented bbox and then apply the exact local EPSG:28992 clip; use only intersecting per-tile GeoPackage or CityJSON files for local processing when a tile download is preferable to an API response. The API is documented as experimental/non-OGC-compliant. Verify its current availability, endpoint/request syntax, supported CRS/axis order, pagination behavior (the documentation notes pagination above ten buildings), and request/service limits before use. Verify the current tile-index release and select only intersecting tiles. No national dataset download is required for this workflow; specifically avoid the national GeoPackage.

### 3.2 AHN

The [official AHN Dataroom](https://www.ahn.nl/dataroom) and [products page](https://www.ahn.nl/producten) are the authoritative discovery points for coverage, tile indexes, download links, formats, and release metadata. AHN versions **AHN1 through AHN6** exist, with incomplete national coverage for newer acquisitions. The current AHN6 “newest” OGC API tile index linked by the Dataroom returns AHN6 2026 LAZ, DTM and DSM entries for all **16 1 km cells** intersecting the 3 km Rotterdam Centrum AOI. Those cells are: `90000_436000`, `91000_436000`, `92000_436000`, `93000_436000`; `90000_437000`, `91000_437000`, `92000_437000`, `93000_437000`; `90000_438000`, `91000_438000`, `92000_438000`, `93000_438000`; and `90000_439000`, `91000_439000`, `92000_439000`, `93000_439000`. The central cell is `92000_437000`; its index entry lists point cloud (LAZ), terrain model (DTM), and surface model (DSM) products. The exact AHN6 index metadata query was checked for the AOI on 2026-12-09. The authorized 0.5 m DTM file for the central tile has since been downloaded and inspected as recorded in Section 7; DSM and LAZ files were not downloaded. AHN6 is therefore the preferred candidate, while AHN5 remains a useful alternative/historical comparison. AHN5's west/Randstad availability is documented in the [AHN5 notice](https://www.ahn.nl/tweede-deel-ahn5-beschikbaar). The [AHN6 first-coverage notice](https://www.ahn.nl/eerste-deel-ahn-6-beschikbaar) is historical and does not describe the current expanded coverage. Before any further acquisition, verify each candidate file's metadata, acquisition date, point classification, license/attribution, completeness, and live download availability. Do not infer these file-level facts from the tile-index entries.

Documented AHN product types include:

- **DTM** (bare-earth terrain) and **DSM** (surface, including above-ground objects) raster products, commonly at 0.5 m and 5 m resolution depending on release/product.
- Original classified point observations distributed as **LAS/LAZ**. AHN3 documentation describes per-map-sheet point-cloud delivery; newer portal delivery and tiling must be checked per version. The current Dataroom exposes downloadable tile indexes/services; use those official links rather than stale copied URLs.
- Raster map services (WMS/WMTS/WCS, availability depending on release) and AHN-specific online viewers/portals. Use a raster service for a small window only if its current capabilities explicitly support the needed layer, resolution, CRS, and subset operation. A map image service is not an elevation download.
- Historical AHN2–AHN5 sheets have commonly used 5 km × 6.25 km sheets; the new 1 km index/grid is available for AHN6 and older data have also been re-tiled in the portal. Use the current tile index; do not use old sheet-size assumptions to construct download URLs.

AHN point clouds carry LAS point dimensions such as XYZ, intensity, classification, and acquisition/flight-line metadata as supported by each source file. AHN classification semantics vary by release. AHN3 documentation identifies ground, buildings, water, structures/engineering objects, and other; AHN2 filtering and AHN4/5/6 class conventions differ. AHN4 onward adds/changes treatment of power lines, and AHN5 roof classification differs from some building-side points. Read the selected file's LAS header, point format, Extra Bytes, class counts, and release-specific classification guide before interpreting classes. Class 2 is not a universal substitute for reading the version's metadata.

The AHN horizontal CRS is **Amersfoort / RD New, EPSG:28992**; the elevation reference is **NAP, EPSG:5709**. The compound horizontal+vertical reference is **EPSG:7415**. Preserve Z values and vertical reference in provenance; do not label NAP elevations as WGS 84 ellipsoidal height. For AHN raster, inspect GeoTIFF CRS, transform, pixel size, nodata, units, and vertical reference tags before reprojection or mosaicking.

AHN rights and attribution are version/product-specific. AHN6 and AHN5 notices require attribution, while older releases have their own open-data notices. Record the exact selected AHN6 file/product license and attribution from its metadata/portal before use. Do not assume the tile index proves a license or that one version's license notice applies to every AHN product.

**Recommended small sample:** use AHN6 as the preferred candidate based on the current index, with AHN5 retained for historical comparison. The first 250 m × 250 m terrain baseline has been executed using the 0.5 m DTM tile wholly containing `92000_437000`; actual file/header results are in Section 7. The LAZ and DSM remain unacquired. Future elevation requests may use a documented bounded WCS operation only after confirming that the service version matches the desired product; otherwise use one approved official tile, not a national mosaic.

## 4. Processing architecture

```text
Official source catalog / metadata
        ↓ select release + intersecting tile(s), record terms and coverage
Download (bounded, resumable, checksummed; no national archives)
        ↓ immutable source under data/raw/<source>/<release>/
Validation (file integrity, schema/header, bounds, CRS, units, datum, classes)
        ↓ reject with diagnostic manifest if any required checks fail
CRS normalization (explicit PyProj operations; preserve source CRS and NAP context)
        ↓ normalized bounded working dataset
Clipping (exact EPSG:28992 AOI polygon; chunk/window processing)
        ↓ data/processed/<source>/<release>/<area>/
Processing (only explicitly specified geometry/raster/point transformations)
        ↓ quality checks + provenance
Export: GeoPackage / COG / optional clipped LAZ → later approved tiling/delivery step
```

### Module responsibilities

- `scripts/python/discovery/`: query/read official catalog metadata, resolve current release and tile footprint; no guessed endpoints.
- `scripts/python/download/`: fetch only approved URLs and bounded tiles; write URL, retrieval time (UTC), ETag/Last-Modified if present, byte size, checksum, license/attribution, and source release to a manifest. Resume only if the server supports safe range requests.
- `scripts/python/validation/`: use GeoPandas/Shapely for vector schema/bounds/validity; Rasterio for raster CRS/transform/resolution/nodata/window metadata; laspy for LAS header, point format, dimensions, bounds, CRS VLR/EVLR, class counts, and chunk-readable status; PyProj for CRS operation availability and transformations.
- `scripts/python/processing/`: deterministic AOI clipping and reprojection. GeoPandas/Shapely for footprints, Rasterio windows/masks for raster clipping, laspy chunk iterator plus spatial filtering for point-cloud clips, lazrs as LAZ backend. Keep raw sources immutable.
- `scripts/python/export/`: write GeoPackage for vector products, COG GeoTIFF for raster products when supported by the installed GDAL/Rasterio build, and LAZ only when a point-cloud subset is explicitly required. Write a sidecar manifest documenting lineage, CRS, vertical reference, AOI, parameters, versions, and attribution.
- `src/services/`: browser-only consumers of documented hosted services or explicitly published derivative tiles. Never duplicate the Python processing pipeline in frontend code.

The listed Python packages can inspect, transform, clip, and serialize common source formats. They do **not** create a production Cesium 3D Tiles tileset from arbitrary building vectors, nor do they alone generate Cesium terrain quantized-mesh. Keep an explicit later delivery decision: continue using the official 3DBAG hosted tiles, or separately approve/evaluate a documented tiler for locally derived products. For AHN elevation, a clipped GeoTIFF/COG is a useful analysis/interchange product but is not automatically a Cesium terrain provider.

### Data formats and coordinate conventions

| Purpose | Recommended working/delivery format | CRS/reference handling |
|---|---|---|
| Building footprints/attributes | GeoPackage (preserve 3D geometry only where verified) | Native EPSG:7415 where compound CRS is supported; otherwise store 2D geometry EPSG:28992 and explicitly record NAP height fields/reference separately |
| Elevation surface | GeoTIFF/COG, clipped by Rasterio window/mask | Preserve native horizontal EPSG:28992 and NAP vertical metadata; do not silently relabel/reproject Z |
| Point-cloud subset | LAZ, read/write in chunks via laspy+lazrs | Preserve source LAS CRS/VLRs and NAP Z semantics; document any output CRS transformation |
| Cesium published buildings | Official 3DBAG 3D Tiles initially | Existing service declares EPSG:4978; consume as a streamed external layer, subject to current service/terms |
| Cesium local terrain/buildings | Decide in later delivery milestone | Must use a verified Cesium-compatible tiling pipeline and explicit vertical-datum transformation |

At file boundaries, record horizontal CRS, vertical CRS/datum, units, axis order, height semantics (ellipsoidal vs NAP), and any operation/pipeline used. Avoid flattening compound EPSG:7415 to EPSG:28992 without preserving Z interpretation.

## 5. Proposed repository layout

```text
data/
  raw/
    3dbag/<release>/<tile-or-area>/       # immutable, small approved source files
    ahn/<release>/<product>/<tile>/        # immutable LAZ/GeoTIFF source tiles
  processed/
    3dbag/<release>/rotterdam-centrum/    # clipped GeoPackage/CityJSON only if approved
    ahn/<release>/<product>/rotterdam-centrum/
  exports/
    rotterdam-centrum/<release>/           # delivery candidates, not committed by default
    manifests/                              # provenance and validation reports
scripts/python/
  discovery/
  download/
  validation/
  processing/
  export/
config/data-sources/                       # non-secret documented source configuration
docs/architecture/phase-2-geospatial-pipeline.md
```

The existing `.gitignore` excludes the AHN raw GeoTIFF and all `data/processed/` products, along with generated tiles, caches, virtual environments, temporary files, and local secrets. The small provenance manifest is stored under `data/exports/manifests/` and is eligible for version control after review. Do not commit source or processed raster data.

## 6. Resource and quality design

The machine has approximately 14 GB RAM and integrated AMD graphics with a reported 2 GB graphics allocation (per prior environment audit). Avoid whole-city/full-AOI point-cloud materialization. At a hypothetical 10 points/m², a 3×3 km AOI contains about 90 million points; uncompressed point records alone can consume multiple GB, before Python object/index overhead. This is an order-of-magnitude planning estimate, not a guarantee of any AHN release's density. Chunk reads, one tile at a time, and the 250 m pilot before any enlargement are mandatory for the first LAZ experiment.

For raster work, use Rasterio block/window reads and avoid mosaicking more than the selected tile. Keep vector inputs to intersecting tiles and needed LoD/layers. Cap concurrent tasks to one heavy geospatial job on this machine. Record elapsed time, input/output bytes, peak working set where available, and points/features processed in every diagnostic run.

Quality gates before processing output is accepted:

1. Source URL and official documentation are recorded; license/attribution and release are known.
2. Checksums/size and format are valid; source metadata covers the AOI.
3. CRS, axis order, units, vertical datum and height semantics are known.
4. Geometry validity, raster nodata/resolution, or point-cloud header/class metadata are checked.
5. AOI clip is bounded and output bounds are within the intended extent (plus explicitly recorded buffer if used).
6. Output is reproducible from a manifest and documented parameters; no raw data were modified.

### First 250 m pilot acceptance criteria

The first acquisition/processing run is limited to the exact 250 m × 250 m diagnostic AOI and the AHN6 central tile candidate `92000_437000`, subject to file metadata/access review:

1. **Download cap:** before acquisition, the project owner explicitly approves a maximum aggregate download size and, if useful, a per-file cap. Record both in the run configuration/manifest. Abort before fetching any file that would exceed an approved cap; no default cap is implied here.
2. **Concurrency:** at most one heavy geospatial acquisition, decompression, validation or processing task runs at a time (`max_heavy_tasks = 1`).
3. **LAZ memory handling:** read and write point-cloud data in bounded chunks; never materialize the complete LAZ tile or the 3 km AOI cloud in memory. Record configured chunk size, points read/written and peak memory where available.
4. **Source immutability:** preserve source files byte-for-byte under `data/raw/`; processing writes only to `data/processed/` or `data/exports/`. Record source checksums before processing and verify they remain unchanged afterward.
5. **Spatial/reference metadata:** record horizontal CRS, vertical reference and height semantics, axis order, exact AOI and output bounds. The unbuffered clipped result must remain within the EPSG:28992 diagnostic AOI (within 0.01 m numeric tolerance); if a buffer is used, record it separately and do not mislabel buffered output as the final clip.
6. **Provenance and attribution:** preserve official source URL, product/release/tile identifier, retrieval date, file metadata, license and required attribution in the output metadata/manifest. Unknown or unverified file metadata blocks processing.
7. **Reproducibility:** produce a machine-readable manifest containing approved size caps, checksums, software/library versions, parameters, AOI/CRS, operation/grid details if transformed, outputs and validation results. A rerun with the same inputs/configuration must produce equivalent bounds, counts and metadata.
8. **Bounded acquisition:** no whole-city or national dataset downloads. Only explicitly approved tile(s) or bounded service responses intersecting the pilot AOI may be acquired.

## 7. First implementation plan and pilot execution

1. **Catalog confirmation — completed for AHN6 DTM:** current tile-index links and the central cell entry were checked; the approved DTM URL, size and HTTP headers are recorded in the manifest.
2. **3DBAG smoke-test design — pending:** prefer official hosted 3D Tiles for browser display; choose a bounded API query or intersecting per-tile GeoPackage/CityJSON only when separately authorized.
3. **AHN raster baseline — completed:** one 0.5 m DTM tile was downloaded under the approved 8 MiB cap, inspected, clipped to the 250 m AOI without resampling/reprojection, reopened, validated and summarized below.
4. **AHN point-cloud diagnostic — not started:** LAZ remains unacquired. Before a future run, verify exact flight metadata, classification, license, availability and an approved size cap; use chunked reads. Do not interpolate terrain in that first point-cloud diagnostic.
5. **Acceptance/review — pilot complete; expansion pending:** review this manifest and small output before any broader AOI, DSM comparison, local tiling or additional acquisition.

### AHN6 DTM 0.5 m pilot record (2026-12-09)

- **Source:** [`AHN6_2026_M_92000_437000.TIF`](../../data/raw/ahn/AHN6_2026/DTM_50cm/AHN6_2026_M_92000_437000.TIF) from the official [AHN6 tile-index entry](https://api.ellipsis-drive.com/v3/ogc/features/0820faae-5240-499b-8486-cf406433cf71); HTTP HEAD and GET both returned 200. Actual payload: **6,076,425 bytes** (within the approved 8,388,608-byte cap). Content type `image/tiff`; ETag and Last-Modified are recorded in the manifest. Last-Modified is storage metadata, not acquisition date.
- **Source integrity:** SHA-256 `1e098b19003fc6d2fea0f968e363d59678282e4bfe91d24ce54723e5e5616453`; an independent post-processing hash matched. The raw source is ignored by Git and unchanged.
- **Source raster:** GeoTIFF, 2000 × 2000, one Float32 band, EPSG:7415 (Amersfoort / RD New + NAP), bounds E 92,000–93,000 m / N 437,000–438,000 m, 0.5 m pixels, NoData −9999 m, DEFLATE compression, tiled 256 × 256 blocks, pixel unit metre, `AREA_OR_POINT=Area`. No CRS assignment or vertical transformation occurred. The actual compound EPSG:7415 metadata supports RD New horizontally and NAP vertically.
- **AOI containment and clipping:** the approved AOI (E 92,313.466–92,563.466; N 437,591.030–437,841.030 m) is fully inside the source tile. Rasterio geometry masking produced a **501 × 501** output at 0.5 m. Pixel-aligned output bounds are E 92,313.0–92,563.5 m / N 437,591.0–437,841.5 m; these slightly exceed the exact AOI to cover it on the source grid. Pixels outside the polygon and source NoData remain masked/NoData. No resampling or CRS change was performed.
- **Output:** [`rotterdam-centrum-250m-dtm-0.5m.tif`](../../data/processed/ahn/AHN6_2026/DTM_50cm/rotterdam-centrum-250m/rotterdam-centrum-250m-dtm-0.5m.tif), 430,450 bytes, SHA-256 `ccdb3674a44adec93060a6e7f92a556bb9d473efc86c093e2704291fc2ba98e2`. It reopens successfully and is smaller than the source tile.
- **Valid-pixel statistics (Float32 metre values):** 160,975 valid pixels; 90,026 NoData/invalid pixels; minimum −2.988500 m; maximum 1.390000 m; mean −0.124800 m; population standard deviation 0.274109 m.
- **License/attribution:** AHN6 documentation identifies CC BY 4.0 and requires AHN source attribution. The tile index itself does not contain a separate per-file license statement; preserve “AHN” attribution and recheck tile terms before redistribution. No tile-specific flight date was available from the retrieved file/index metadata; the `_2026_` filename label is not treated as an exact acquisition date.
- **Manifest:** [`ahn6-dtm-0.5m-92000_437000-rotterdam-centrum-250m.json`](../../data/exports/manifests/ahn/ahn6-dtm-0.5m-92000_437000-rotterdam-centrum-250m.json) records HTTP metadata, source/output profiles and hashes, AOI, software versions, CRS/vertical-reference evidence, clipping parameters, statistics and limitations.
- **Tests:** four Python `unittest` cases passed using synthetic rasters and in-memory streams; they cover cap enforcement/partial cleanup, AOI-to-tile containment, clipping dimensions, CRS/resolution, NoData, readability and output-size behavior.

## 8. Official references

- [3DBAG documentation home](https://docs.3dbag.nl/en/)
- [3DBAG source data and lineage](https://docs.3dbag.nl/en/overview/sources/)
- [3DBAG data schema and attributes](https://docs.3dbag.nl/en/schema/attributes/)
- [3DBAG web services](https://docs.3dbag.nl/en/delivery/webservices/)
- [3DBAG GeoPackage delivery](https://docs.3dbag.nl/en/delivery/gpkg/)
- [3DBAG CityJSON delivery](https://docs.3dbag.nl/en/delivery/cityjson/)
- [3DBAG API documentation entry point](https://api.3dbag.nl/api)
- [AHN Dataroom](https://www.ahn.nl/dataroom)
- [AHN6 current tile index service linked by the Dataroom](https://api.ellipsis-drive.com/v3/ogc/features/0820faae-5240-499b-8486-cf406433cf71)
- [AHN5 tile index service linked by the Dataroom](https://api.ellipsis-drive.com/v3/ogc/features/65945b69-81df-4270-97f0-f029033154c1)
- [AHN products and formats](https://www.ahn.nl/producten)
- [AHN classification guidance](https://www.ahn.nl/4-classificatie)
- [AHN open data and terms](https://www.ahn.nl/open-data)
- [AHN6 first available area, product services, and license notice](https://www.ahn.nl/eerste-deel-ahn-6-beschikbaar)
- [AHN5 west/Randstad availability notice](https://www.ahn.nl/tweede-deel-ahn5-beschikbaar)
- [Current AHN flight areas](https://www.ahn.nl/waar-vliegen-we-nu)
- [AHN point-cloud viewer](https://www.ahn.nl/ahn-puntenwolkenviewer)

## 9. Remaining decisions and risks

- **AHN remaining file-level status:** the central AHN6 DTM has been downloaded and inspected as documented above. LAZ and DSM products remain unacquired; verify their file metadata, acquisition dates, classifications, license/attribution, completeness, size and availability before any future acquisition. AHN5 remains available as a historical comparison candidate.
- **Service/API detail:** 3DBAG API query syntax, response limits, current release ID, AHN service capabilities and tile links must be re-read from live documentation/metadata at implementation time. This document intentionally avoids fabricating request URLs.
- **Vertical transformations:** NAP-to-ellipsoid conversion requires a valid geodetic operation/grid and correct compound CRS. Verify PyProj's available operation and required grid before deriving Cesium-ready heights.
- **Tiling:** the installed stack is suitable for bounded source processing, not final 3D Tiles/terrain encoding. Select and document a compatible encoder only in a later approved milestone.
- **Data license scope:** capture the exact license/attribution attached to each release and preserve it in exports and UI attribution.
- **Performance:** full 3 km LAZ clipping can still be large; start with one tile and smaller core, stream chunks, and measure memory before increasing extent.
