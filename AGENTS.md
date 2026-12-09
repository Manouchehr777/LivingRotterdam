# Living Rotterdam — Development Guidelines

## Language
- All Codex communication, project documentation, code comments, logs, and Git commit messages must be written in English.

## Mission
Build an incremental, browser-based 3D digital twin of Rotterdam using documented, open geospatial data. Start with a small area in Rotterdam Centrum. Do not attempt a city-wide build in the initial phases.

## Permanent engineering principles
1. Work incrementally; keep each milestone small, reviewable, and documented.
2. Preserve existing user data. Never delete or overwrite files without explicit authorization. Before adding a file, check whether it already exists.
3. Do not download large geospatial datasets or install packages unless the task specifically requires and authorizes it. Prefer small-area samples and documented services.
4. Verify providers, licenses, coordinate reference systems, coverage, access terms, and service/API documentation before relying on external data. Never invent endpoints.
5. Keep acquisition and geospatial processing separate from the browser visualization layer. Make transformations reproducible and record provenance.
6. Prefer open formats and tools: GeoPackage/GeoJSON where appropriate, Cloud Optimized GeoTIFF where appropriate, glTF/GLB, and 3D Tiles for streamed 3D content.
7. Design for browser performance: bounded geographic extents, level of detail, streaming, simplified geometry, and measured memory use.
8. Keep modules focused and configuration centralized. Avoid committing secrets, credentials, generated datasets, caches, or machine-specific settings.
9. Document major technical and data decisions, including alternatives and trade-offs, in `docs/`.
10. Report missing tools and environmental limitations explicitly; do not silently assume dependencies are installed.

## Project boundaries and data handling
- `data/raw/`: source snapshots or small authorized samples; do not commit large source data by default.
- `data/processed/`: reproducible intermediate outputs; do not treat these as source of truth.
- `data/exports/`: delivery-ready artifacts such as tilesets; keep generated outputs out of version control unless explicitly needed.
- Python scripts under `scripts/python/` own geospatial acquisition, validation, and processing. Frontend code must not duplicate those pipelines.
- Never place private or licensed-for-restricted-use material in public assets.

## Frontend and visualization
- Use CesiumJS for geospatial scene rendering when frontend implementation begins.
- Keep Cesium viewer setup, layer/data services, UI components, and application configuration separate.
- Make coordinate reference systems, vertical datum, units, and height semantics explicit at system boundaries.
- Treat camera navigation and future walk/fly modes as separate interaction capabilities; preserve accessible standard controls.
- Do not add a framework, package, or abstraction without a concrete need and documented rationale.

## Data and service integration
- Prefer authoritative Dutch sources where suitable (for example 3D BAG, AHN, PDOK) and OpenStreetMap for appropriate infrastructure layers.
- Confirm source terms, attribution, endpoint stability, schemas, CRS, update cadence, and geographic coverage before integration.
- Use the smallest geographic area and resolution that answers the current milestone.
- Track source URL/documentation, retrieval date, license/attribution, bounds, CRS, processing steps, and output format for every durable dataset.
- Handle unavailable services and schema changes explicitly; do not silently substitute fabricated or stale data.

## Quality and change workflow
- Read relevant code and documentation before changing them. Follow existing repository conventions once established.
- Keep changes narrowly scoped, explain non-obvious decisions, and update the README/roadmap when project state changes materially.
- Do not claim validation that was not performed. Run only the checks appropriate to the task and report their results.
- Do not begin Phase 1 implementation until requested by the project owner.
