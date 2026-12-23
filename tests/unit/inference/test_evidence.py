from __future__ import annotations

import subprocess
import sys
from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from inspection_platform.inference.evidence import render_spatial_evidence


def _source() -> bytes:
    stream = BytesIO()
    Image.new("RGB", (8, 6), (40, 80, 120)).save(stream, format="PNG")
    return stream.getvalue()


def test_render_spatial_evidence_produces_distinct_full_size_pngs() -> None:
    anomaly_map = np.arange(12, dtype=np.float32).reshape(3, 4)

    rendered = render_spatial_evidence(_source(), anomaly_map)

    anomaly = Image.open(BytesIO(rendered.anomaly_map_png))
    overlay = Image.open(BytesIO(rendered.overlay_png))
    assert anomaly.format == "PNG"
    assert overlay.format == "PNG"
    assert anomaly.size == (8, 6)
    assert overlay.size == (8, 6)
    assert rendered.anomaly_map_png != rendered.overlay_png
    assert rendered.anomaly_map_sha256 != rendered.overlay_sha256


@pytest.mark.parametrize(
    "anomaly_map",
    [np.ones((2, 2, 2), dtype=np.float32), np.asarray([[float("nan")]], dtype=np.float32)],
)
def test_render_spatial_evidence_rejects_invalid_maps(anomaly_map: np.ndarray) -> None:
    with pytest.raises(ValueError, match="invalid anomaly map"):
        render_spatial_evidence(_source(), anomaly_map)


def _white_source(size: int) -> bytes:
    stream = BytesIO()
    Image.new("RGB", (size, size), "white").save(stream, format="PNG")
    return stream.getvalue()


def test_dinomaly_map_is_placed_inside_the_cropped_border() -> None:
    anomaly_map = np.full((392, 392), 2.0, dtype=np.float32)
    anomaly_map[0, 0] = 3.0
    anomaly_map[391, 200] = 4.0
    original = anomaly_map.copy()

    rendered = render_spatial_evidence(_white_source(448), anomaly_map, model_family="dinomaly")

    expected = np.zeros((448, 448), dtype=np.uint8)
    expected[28, 28] = 127
    expected[419, 228] = 255
    displayed = np.asarray(Image.open(BytesIO(rendered.anomaly_map_png)))
    np.testing.assert_array_equal(displayed, expected)
    np.testing.assert_array_equal(anomaly_map, original)


@pytest.mark.parametrize(
    ("model_family", "side"),
    [("patchcore", 392), ("efficient_ad", 392), (None, 392), ("dinomaly", 448)],
)
def test_uncropped_maps_are_not_padded(model_family: str | None, side: int) -> None:
    anomaly_map = np.zeros((side, side), dtype=np.float32)
    anomaly_map[0, 0] = 1.0

    rendered = render_spatial_evidence(_white_source(side), anomaly_map, model_family=model_family)

    displayed = np.asarray(Image.open(BytesIO(rendered.anomaly_map_png)))
    assert displayed[0, 0] == 255


def test_synthetic_evidence_rendering_does_not_require_ml_extra() -> None:
    code = r"""
import importlib.abc
import sys
from io import BytesIO
from PIL import Image

class BlockNumpy(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "numpy" or fullname.startswith("numpy."):
            raise ModuleNotFoundError("numpy intentionally unavailable")
        return None

sys.meta_path.insert(0, BlockNumpy())
from inspection_platform.inference.evidence import render_spatial_evidence
stream = BytesIO()
Image.new("RGB", (4, 4), "white").save(stream, format="PNG")
result = render_spatial_evidence(stream.getvalue(), Image.new("L", (2, 2), 128))
assert result.anomaly_map_png and result.overlay_png
"""
    completed = subprocess.run(
        [sys.executable, "-c", code],
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
