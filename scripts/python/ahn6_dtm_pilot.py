"""Download, inspect, and clip the approved AHN6 Rotterdam DTM pilot tile."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np
import pyproj
import rasterio
from rasterio.mask import mask
from shapely.geometry import box, mapping


PROJECT_ROOT = Path(__file__).resolve().parents[2]
SOURCE_URL = (
    "https://fsn1.your-objectstorage.com/hwh-ahn/AHN6/02a_DTM_50cm/"
    "AHN6_2026_M_92000_437000.TIF"
)
SOURCE_NAME = "AHN6_2026_M_92000_437000.TIF"
TILE_ID = "92000_437000"
AOI_CRS = "EPSG:28992"
AOI_BOUNDS = (92313.466, 437591.030, 92563.466, 437841.030)
AOI_CENTER = (92438.466, 437716.030)
EXPECTED_TILE_BOUNDS = (92000.0, 437000.0, 93000.0, 438000.0)
EXPECTED_RESOLUTION_M = 0.5
EXPECTED_CONTENT_LENGTH = 6_076_425
MAX_DOWNLOAD_BYTES = 8 * 1024 * 1024
CHUNK_SIZE_BYTES = 64 * 1024
METADATA_URL = "https://www.ahn.nl/dataroom"
LICENSE_URL = "https://www.ahn.nl/eerste-deel-ahn-6-beschikbaar"
ATTRIBUTION = "AHN"

SOURCE_PATH = (
    PROJECT_ROOT
    / "data/raw/ahn/AHN6_2026/DTM_50cm"
    / SOURCE_NAME
)
OUTPUT_PATH = (
    PROJECT_ROOT
    / "data/processed/ahn/AHN6_2026/DTM_50cm/rotterdam-centrum-250m"
    / "rotterdam-centrum-250m-dtm-0.5m.tif"
)
MANIFEST_PATH = (
    PROJECT_ROOT
    / "data/exports/manifests/ahn"
    / "ahn6-dtm-0.5m-92000_437000-rotterdam-centrum-250m.json"
)


class DownloadLimitExceeded(RuntimeError):
    """Raised when a response would exceed the approved source byte cap."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(CHUNK_SIZE_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def _http_status(response: object) -> int:
    status = getattr(response, "status", None)
    if status is None:
        status = response.getcode()  # type: ignore[attr-defined]
    return int(status)


def _headers(response: object) -> object:
    return getattr(response, "headers", {})


def _header(response: object, key: str) -> str | None:
    value = _headers(response).get(key)  # type: ignore[union-attr]
    return str(value) if value is not None else None


def fetch_head_metadata(url: str = SOURCE_URL) -> dict[str, object]:
    """Read response headers only; no source body is requested."""
    request = Request(
        url,
        method="HEAD",
        headers={"User-Agent": "LivingRotterdam-AHN6-DTM-pilot/1.0"},
    )
    try:
        with urlopen(request, timeout=30) as response:
            status = _http_status(response)
            headers = _headers(response)
            content_length_raw = headers.get("Content-Length")
            content_length = int(content_length_raw) if content_length_raw else None
            metadata = {
                "status": status,
                "url": response.geturl(),
                "content_length": content_length,
                "content_type": _header(response, "Content-Type"),
                "last_modified": _header(response, "Last-Modified"),
                "etag": _header(response, "ETag"),
                "accept_ranges": _header(response, "Accept-Ranges"),
                "checked_utc": utc_now(),
            }
    except HTTPError as error:
        raise RuntimeError(f"HTTP HEAD failed with status {error.code} for {url}") from error
    except URLError as error:
        raise RuntimeError(f"Could not inspect source headers for {url}: {error}") from error

    if status != 200:
        raise RuntimeError(f"Expected HTTP 200 for source HEAD, received {status}")
    if content_length is None:
        raise RuntimeError("Source HEAD response did not provide Content-Length; refusing download")
    if content_length > MAX_DOWNLOAD_BYTES:
        raise DownloadLimitExceeded(
            f"HEAD Content-Length {content_length} exceeds approved cap {MAX_DOWNLOAD_BYTES}"
        )
    content_type = (metadata["content_type"] or "").lower()
    if "tiff" not in content_type:
        raise RuntimeError(f"Unexpected source Content-Type: {content_type or '(missing)'}")
    return metadata


def stream_response_to_file(
    response: BinaryIO,
    temporary_path: Path,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
    expected_bytes: int | None = None,
) -> tuple[int, str]:
    """Stream a response to an exclusive temporary path and enforce its byte cap."""
    if expected_bytes is not None and expected_bytes > max_bytes:
        raise DownloadLimitExceeded(
            f"Expected payload {expected_bytes} exceeds approved cap {max_bytes}"
        )
    digest = hashlib.sha256()
    total = 0
    try:
        with temporary_path.open("xb") as output:
            while chunk := response.read(CHUNK_SIZE_BYTES):
                next_total = total + len(chunk)
                if next_total > max_bytes:
                    raise DownloadLimitExceeded(
                        f"Stream would exceed approved cap {max_bytes} bytes"
                    )
                output.write(chunk)
                digest.update(chunk)
                total = next_total
        if expected_bytes is not None and total != expected_bytes:
            raise RuntimeError(
                f"Downloaded {total} bytes, but HEAD advertised {expected_bytes}"
            )
        if total == 0:
            raise RuntimeError("Source response body was empty")
        return total, digest.hexdigest()
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise


def download_source(
    target_path: Path = SOURCE_PATH,
    url: str = SOURCE_URL,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
) -> dict[str, object]:
    """Perform guarded HEAD + streamed GET; never overwrite an existing target."""
    if target_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing source: {target_path}")

    head = fetch_head_metadata(url)
    content_length = int(head["content_length"])
    if content_length > max_bytes:
        raise DownloadLimitExceeded(
            f"HEAD Content-Length {content_length} exceeds approved cap {max_bytes}"
        )

    target_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = target_path.with_name(f".{target_path.name}.{os.getpid()}.part")
    if temporary_path.exists():
        raise FileExistsError(f"Refusing to reuse existing partial file: {temporary_path}")

    started_utc = utc_now()
    request = Request(url, headers={"User-Agent": "LivingRotterdam-AHN6-DTM-pilot/1.0"})
    try:
        with urlopen(request, timeout=60) as response:
            get_status = _http_status(response)
            if get_status != 200:
                raise RuntimeError(f"Expected HTTP 200 for source GET, received {get_status}")
            get_length_header = _header(response, "Content-Length")
            get_length = int(get_length_header) if get_length_header else None
            if get_length is not None and get_length > max_bytes:
                raise DownloadLimitExceeded(
                    f"GET Content-Length {get_length} exceeds approved cap {max_bytes}"
                )
            if get_length is not None and get_length != content_length:
                raise RuntimeError(
                    f"GET Content-Length {get_length} differs from HEAD {content_length}"
                )
            actual_bytes, digest = stream_response_to_file(
                response,
                temporary_path,
                max_bytes=max_bytes,
                expected_bytes=content_length,
            )

        if target_path.exists():
            raise FileExistsError(f"Source appeared during download; preserving it: {target_path}")
        os.rename(temporary_path, target_path)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise

    return {
        "head": head,
        "get_status": get_status,
        "get_content_length": get_length,
        "download_started_utc": started_utc,
        "download_completed_utc": utc_now(),
        "actual_bytes": actual_bytes,
        "sha256": digest,
        "expected_size_match": actual_bytes == EXPECTED_CONTENT_LENGTH,
    }


def _bounds_tuple(bounds: object) -> tuple[float, float, float, float]:
    return (float(bounds.left), float(bounds.bottom), float(bounds.right), float(bounds.top))  # type: ignore[attr-defined]


def inspect_raster(path: Path) -> dict[str, object]:
    """Return source/output GeoTIFF characteristics without changing the file."""
    with rasterio.open(path) as dataset:
        if dataset.crs is None:
            raise ValueError(f"Raster has no CRS: {path}")
        epsg = dataset.crs.to_epsg()
        if epsg not in (28992, 7415):
            raise ValueError(
                f"Expected RD New EPSG:28992 or compound EPSG:7415, got {dataset.crs}"
            )
        resolution = tuple(abs(float(value)) for value in dataset.res)
        if any(abs(value - EXPECTED_RESOLUTION_M) > 0.001 for value in resolution):
            raise ValueError(f"Expected 0.5 m pixel resolution, got {resolution}")

        source_bounds = _bounds_tuple(dataset.bounds)
        min_x, min_y, max_x, max_y = AOI_BOUNDS
        tolerance = 0.01
        if not (
            source_bounds[0] <= min_x + tolerance
            and source_bounds[1] <= min_y + tolerance
            and source_bounds[2] >= max_x - tolerance
            and source_bounds[3] >= max_y - tolerance
        ):
            raise ValueError(f"Raster bounds do not contain the approved AOI: {source_bounds}")

        return {
            "driver": dataset.driver,
            "width": dataset.width,
            "height": dataset.height,
            "band_count": dataset.count,
            "data_types": list(dataset.dtypes),
            "crs": dataset.crs.to_string(),
            "crs_epsg": epsg,
            "bounds": list(source_bounds),
            "transform": [float(value) for value in tuple(dataset.transform)],
            "resolution_m": list(resolution),
            "nodata": dataset.nodata,
            "compression": dataset.compression.value if dataset.compression else None,
            "tiled": bool(dataset.profile.get("tiled", False)),
            "block_shapes": [list(shape) for shape in dataset.block_shapes],
            "dataset_tags": dataset.tags(),
            "band_1_tags": dataset.tags(1),
            "band_1_description": dataset.descriptions[0],
            "band_1_unit": dataset.units[0],
            "band_1_scale": float(dataset.scales[0]),
            "band_1_offset": float(dataset.offsets[0]),
            "vertical_reference": {
                "value": "NAP (EPSG:5709)",
                "verification": (
                    "AHN Dataroom states AHN products use RD New + NAP (EPSG:7415; "
                    "NAP EPSG:5709). Raster vertical CRS/tags are recorded above; "
                    "no vertical transformation was performed."
                ),
                "source": METADATA_URL,
            },
        }


def calculate_statistics(path: Path) -> dict[str, int | float]:
    """Calculate population statistics over valid pixels using raster blocks."""
    count = 0
    invalid_count = 0
    mean = 0.0
    sum_squared_deviations = 0.0
    minimum = math.inf
    maximum = -math.inf

    with rasterio.open(path) as dataset:
        if dataset.count < 1:
            raise ValueError("Raster has no bands")
        for _, window in dataset.block_windows(1):
            values = dataset.read(1, window=window, masked=True)
            data = np.asarray(values.data)
            valid_mask = ~np.ma.getmaskarray(values) & np.isfinite(data)
            valid = np.asarray(data[valid_mask], dtype=np.float64)
            batch_count = int(valid.size)
            invalid_count += int(data.size - batch_count)
            if batch_count == 0:
                continue

            batch_mean = float(valid.mean(dtype=np.float64))
            batch_m2 = float(np.square(valid - batch_mean, dtype=np.float64).sum(dtype=np.float64))
            if count == 0:
                mean = batch_mean
                sum_squared_deviations = batch_m2
            else:
                delta = batch_mean - mean
                combined_count = count + batch_count
                sum_squared_deviations += batch_m2 + delta * delta * count * batch_count / combined_count
                mean += delta * batch_count / combined_count
            count += batch_count
            minimum = min(minimum, float(valid.min()))
            maximum = max(maximum, float(valid.max()))

    if count == 0:
        raise ValueError("Clipped raster has no valid elevation pixels")
    return {
        "valid_pixel_count": count,
        "nodata_or_invalid_pixel_count": invalid_count,
        "minimum": minimum,
        "maximum": maximum,
        "mean": mean,
        "standard_deviation_population": math.sqrt(sum_squared_deviations / count),
    }


def clip_raster(source_path: Path, output_path: Path) -> dict[str, object]:
    """Mask the 250 m AOI without resampling or changing source CRS/resolution."""
    if output_path.exists():
        raise FileExistsError(f"Refusing to overwrite existing processed raster: {output_path}")
    source_metadata = inspect_raster(source_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_name(f".{output_path.name}.{os.getpid()}.tmp")
    if temporary_path.exists():
        raise FileExistsError(f"Refusing to reuse existing temporary output: {temporary_path}")

    geometry = mapping(box(*AOI_BOUNDS))
    try:
        with rasterio.open(source_path) as source:
            source_nodata = source.nodata
            clipped, output_transform = mask(
                source,
                [geometry],
                crop=True,
                all_touched=False,
                filled=False,
            )
            profile = source.profile.copy()
            profile.update(
                width=clipped.shape[2],
                height=clipped.shape[1],
                transform=output_transform,
            )
            if source_nodata is None:
                profile.pop("nodata", None)

            with rasterio.Env(GDAL_TIFF_INTERNAL_MASK=True):
                with rasterio.open(temporary_path, "w", **profile) as output:
                    if source_nodata is None:
                        output.write(clipped.data)
                        output.write_mask((~np.ma.getmaskarray(clipped)[0]).astype("uint8") * 255)
                    else:
                        output.write(clipped.filled(source_nodata))
                    output.update_tags(**source.tags())
                    output.update_tags(1, **source.tags(1))
                    if source.descriptions[0]:
                        output.set_band_description(1, source.descriptions[0])
                    if source.units[0]:
                        output.set_band_unit(1, source.units[0])
                    output.scales = source.scales
                    output.offsets = source.offsets

        output_metadata = inspect_raster(temporary_path)
        stats = calculate_statistics(temporary_path)
        pixel_width = float(output_metadata["resolution_m"][0])  # type: ignore[index]
        pixel_height = float(output_metadata["resolution_m"][1])  # type: ignore[index]
        output_width = int(output_metadata["width"])
        output_height = int(output_metadata["height"])
        if abs(output_width - 500) > 2 or abs(output_height - 500) > 2:
            raise ValueError(
                f"Clipped raster dimensions are unexpectedly far from 500x500: "
                f"{output_width}x{output_height}"
            )
        if output_metadata["crs"] != source_metadata["crs"]:
            raise ValueError("Clipped raster CRS differs from source; no reprojection is permitted")
        if abs(pixel_width - EXPECTED_RESOLUTION_M) > 0.001 or abs(pixel_height - EXPECTED_RESOLUTION_M) > 0.001:
            raise ValueError("Clipped raster resolution changed unexpectedly")

        out_bounds = output_metadata["bounds"]
        min_x, min_y, max_x, max_y = AOI_BOUNDS
        tolerance = 0.01
        if not (
            out_bounds[0] <= min_x + tolerance
            and out_bounds[1] <= min_y + tolerance
            and out_bounds[2] >= max_x - tolerance
            and out_bounds[3] >= max_y - tolerance
        ):
            raise ValueError(f"Pixel-aligned output bounds do not cover AOI: {out_bounds}")

        if output_path.exists():
            raise FileExistsError(f"Output appeared during clipping; preserving it: {output_path}")
        os.rename(temporary_path, output_path)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise

    # Reopen the final path independently after the atomic rename.
    final_metadata = inspect_raster(output_path)
    final_stats = calculate_statistics(output_path)
    return {
        "source": source_metadata,
        "output": final_metadata,
        "statistics": final_stats,
        "output_bytes": output_path.stat().st_size,
        "source_bytes": source_path.stat().st_size,
        "output_sha256": sha256_file(output_path),
        "output_smaller_than_source": output_path.stat().st_size < source_path.stat().st_size,
        "bounds_cover_aoi": True,
        "crs_unchanged": final_metadata["crs"] == source_metadata["crs"],
        "resolution_unchanged": final_metadata["resolution_m"] == source_metadata["resolution_m"],
        "source_nodata_preserved": final_metadata["nodata"] == source_metadata["nodata"],
    }


def write_manifest(path: Path, manifest: dict[str, object]) -> None:
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing provenance manifest: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary_path.open("x", encoding="utf-8", newline="\n") as output:
            json.dump(manifest, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")
        if path.exists():
            raise FileExistsError(f"Manifest appeared during write; preserving it: {path}")
        os.rename(temporary_path, path)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise


def _manifest(download: dict[str, object], clipped: dict[str, object]) -> dict[str, object]:
    head = download.get("head")
    if not isinstance(head, dict):
        head = {}
    source_metadata = clipped["source"]
    output_metadata = clipped["output"]
    return {
        "dataset": "Actueel Hoogtebestand Nederland (AHN)",
        "product": "Digital Terrain Model (DTM), nominal 0.5 m",
        "ahn_version": "AHN6_2026",
        "tile_id": TILE_ID,
        "source": {
            "filename": SOURCE_NAME,
            "url": SOURCE_URL,
            "download_started_utc": download.get("download_started_utc"),
            "download_completed_utc": download.get("download_completed_utc"),
            "actual_bytes": download.get("actual_bytes"),
            "sha256": download.get("sha256"),
            "http_head_status": head.get("status"),
            "http_get_status": download.get("get_status"),
            "content_length": head.get("content_length"),
            "content_type": head.get("content_type"),
            "etag": head.get("etag"),
            "last_modified": head.get("last_modified"),
            "last_modified_is_acquisition_date": False,
            "expected_known_size_bytes": EXPECTED_CONTENT_LENGTH,
            "expected_size_match": download.get("expected_size_match"),
        },
        "acquisition": {
            "period": "Unverified at tile level; filename is labelled AHN6_2026.",
            "note": "HTTP Last-Modified is storage metadata, not LiDAR acquisition date.",
        },
        "aoi": {
            "crs": AOI_CRS,
            "bounds": {
                "xmin": AOI_BOUNDS[0],
                "ymin": AOI_BOUNDS[1],
                "xmax": AOI_BOUNDS[2],
                "ymax": AOI_BOUNDS[3],
            },
            "center": {"easting": AOI_CENTER[0], "northing": AOI_CENTER[1]},
            "width_m": 250,
            "height_m": 250,
            "contained_by_tile": {
                "tile_id": TILE_ID,
                "bounds_epsg28992": list(EXPECTED_TILE_BOUNDS),
            },
        },
        "reference_systems": {
            "horizontal": {
                "expected": "EPSG:28992 (Amersfoort / RD New)",
                "observed_source_crs": source_metadata.get("crs"),
                "source_crs_epsg": source_metadata.get("crs_epsg"),
                "verification": "Rasterio inspection; no CRS assignment or reprojection performed.",
            },
            "vertical": {
                "expected": "NAP height (EPSG:5709); compound RD New + NAP is EPSG:7415",
                "verification": (
                    "AHN official Dataroom product-level documentation states AHN products "
                    "use RD New + NAP. Raster-specific vertical CRS/tags are reported in "
                    "the raster metadata; no vertical transformation was performed."
                ),
                "documentation_url": METADATA_URL,
            },
        },
        "license_and_attribution": {
            "license": "CC BY 4.0 per official AHN6 notice",
            "license_url": LICENSE_URL,
            "attribution": ATTRIBUTION,
            "verification_scope": "AHN6 dataset-level notice; retain source credit; tile-specific terms should be rechecked before redistribution.",
        },
        "source_raster": source_metadata,
        "output_raster": output_metadata,
        "processing": {
            "method": "Rasterio geometry mask with crop=True; source grid retained; no resampling or CRS transformation.",
            "all_touched": False,
            "nodata_behavior": "Source NoData preserved; AOI-exterior pixels masked as NoData.",
            "source_immutable": True,
            "maximum_approved_download_bytes": MAX_DOWNLOAD_BYTES,
        },
        "validation": clipped,
        "software": {
            "python": sys.version,
            "rasterio": rasterio.__version__,
            "gdal": rasterio.__gdal_version__,
            "pyproj": pyproj.__version__,
            "proj": pyproj.proj_version_str,
        },
        "limitations": [
            "HTTP Last-Modified is not an acquisition date.",
            "Tile-level flight date is not reported by the index entry and was not inferred.",
            "NAP vertical reference is supported by official AHN product documentation; no NAP-to-ellipsoid conversion was performed.",
        ],
    }


def run_pilot() -> dict[str, object]:
    for path in (OUTPUT_PATH, MANIFEST_PATH):
        if path.exists():
            raise FileExistsError(f"Refusing to overwrite existing task output: {path}")

    download = download_source()
    source_metadata = inspect_raster(SOURCE_PATH)
    result = clip_raster(SOURCE_PATH, OUTPUT_PATH)
    manifest = _manifest(download, result)
    write_manifest(MANIFEST_PATH, manifest)
    return {
        "source_path": str(SOURCE_PATH),
        "output_path": str(OUTPUT_PATH),
        "manifest_path": str(MANIFEST_PATH),
        "source_metadata": source_metadata,
        "output_metadata": result["output"],
        "statistics": result["statistics"],
        "source_bytes": result["source_bytes"],
        "output_bytes": result["output_bytes"],
        "source_sha256": download["sha256"],
        "output_sha256": result["output_sha256"],
        "output_smaller_than_source": result["output_smaller_than_source"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--head-only",
        action="store_true",
        help="Check the approved source response headers without downloading the raster.",
    )
    args = parser.parse_args()
    try:
        if args.head_only:
            print(json.dumps(fetch_head_metadata(), indent=2, ensure_ascii=False))
        else:
            print(json.dumps(run_pilot(), indent=2, ensure_ascii=False))
    except Exception as error:
        print(f"AHN6 DTM pilot failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
