import hashlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPOSITORY_ROOT / "scripts/python"))

import ahn6_dtm_pilot as pilot  # noqa: E402


class StreamCapTests(unittest.TestCase):
    def test_stream_within_cap_writes_and_hashes(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            destination = Path(temporary_directory) / "source.part"
            byte_count, digest = pilot.stream_response_to_file(
                io.BytesIO(b"approved"), destination, max_bytes=8, expected_bytes=8
            )
            self.assertEqual(byte_count, 8)
            self.assertEqual(digest, hashlib.sha256(b"approved").hexdigest())
            self.assertEqual(destination.read_bytes(), b"approved")

    def test_stream_above_cap_removes_partial_file(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            destination = Path(temporary_directory) / "source.part"
            with self.assertRaises(pilot.DownloadLimitExceeded):
                pilot.stream_response_to_file(io.BytesIO(b"too large"), destination, max_bytes=4)
            self.assertFalse(destination.exists())


class RasterClipTests(unittest.TestCase):
    def test_aoi_coordinates_and_tile_containment(self):
        xmin, ymin, xmax, ymax = pilot.AOI_BOUNDS
        tile_xmin, tile_ymin, tile_xmax, tile_ymax = pilot.EXPECTED_TILE_BOUNDS
        self.assertAlmostEqual(xmax - xmin, 250.0)
        self.assertAlmostEqual(ymax - ymin, 250.0)
        self.assertGreaterEqual(xmin, tile_xmin)
        self.assertLessEqual(xmax, tile_xmax)
        self.assertGreaterEqual(ymin, tile_ymin)
        self.assertLessEqual(ymax, tile_ymax)

    def test_clip_preserves_crs_resolution_nodata_and_valid_values(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            source_path = root / "synthetic-source.tif"
            output_path = root / "synthetic-clip.tif"
            width = height = 800
            transform = from_origin(92200.0, 437900.0, 0.5, 0.5)
            values = np.arange(width * height, dtype=np.float32).reshape(height, width)
            nodata = -9999.0
            # Place one source NoData cell inside the AOI to exercise mask preservation.
            values[400, 400] = nodata
            with rasterio.open(
                source_path,
                "w",
                driver="GTiff",
                width=width,
                height=height,
                count=1,
                dtype="float32",
                crs="EPSG:28992",
                transform=transform,
                nodata=nodata,
                compress="deflate",
            ) as source:
                source.write(values, 1)

            result = pilot.clip_raster(source_path, output_path)
            with rasterio.open(output_path) as clipped:
                self.assertEqual(clipped.crs.to_epsg(), 28992)
                self.assertAlmostEqual(abs(clipped.res[0]), 0.5)
                self.assertAlmostEqual(abs(clipped.res[1]), 0.5)
                self.assertEqual(clipped.nodata, nodata)
                self.assertTrue(clipped.width > 0 and clipped.height > 0)
                self.assertLessEqual(abs(clipped.width - 500), 2)
                self.assertLessEqual(abs(clipped.height - 500), 2)
                self.assertTrue(clipped.bounds.left <= pilot.AOI_BOUNDS[0])
                self.assertTrue(clipped.bounds.bottom <= pilot.AOI_BOUNDS[1])
                self.assertTrue(clipped.bounds.right >= pilot.AOI_BOUNDS[2])
                self.assertTrue(clipped.bounds.top >= pilot.AOI_BOUNDS[3])
                data = clipped.read(1, masked=True)
                self.assertGreater(int(data.count()), 0)
                self.assertGreater(int(np.ma.getmaskarray(data).sum()), 0)

            self.assertTrue(result["crs_unchanged"])
            self.assertTrue(result["resolution_unchanged"])
            self.assertTrue(result["source_nodata_preserved"])
            self.assertGreater(result["statistics"]["valid_pixel_count"], 0)
            self.assertGreater(result["statistics"]["nodata_or_invalid_pixel_count"], 0)
            self.assertTrue(result["output_smaller_than_source"])


if __name__ == "__main__":
    unittest.main()
