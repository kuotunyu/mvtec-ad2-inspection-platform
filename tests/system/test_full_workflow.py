from __future__ import annotations

import hashlib
from io import BytesIO
from types import SimpleNamespace

import numpy as np
from PIL import Image
from pytest import MonkeyPatch

from inspection_platform.contracts.models import BundleFile, ModelBundleManifest
from inspection_platform.db.models import Prediction
from inspection_platform.db.repositories import JobRepository
from inspection_platform.inference.anomalib_runtime import LoadedAnomalibModel
from inspection_platform.inference.runtime import InferenceRuntime
from inspection_platform.registry.repository import ModelRegistry

from .conftest import SystemHarness


def test_readme_demo_keeps_model_and_human_decisions_separate(
    system_harness: SystemHarness,
) -> None:
    expected = {
        "clean-control.png": "PASS",
        "scratch-review.png": "REVIEW",
        "dent-review.png": "REVIEW",
    }
    created = system_harness.upload(*expected)
    assert system_harness.worker.process_once()
    client = system_harness.client
    path = f"/api/v1/jobs/{created['id']}"
    images = client.get(path).json()["images"]
    assert {item["filename"]: item["model_outcome"] for item in images} == expected
    queue = client.get("/api/v1/reviews").json()
    assert queue["total"] == 2
    first, second = queue["items"]
    assert {first["id"], second["id"]} == {
        item["id"] for item in images if item["model_outcome"] == "REVIEW"
    }
    response = client.post(
        f"/api/v1/reviews/{first['id']}",
        json={"decision": "UNCERTAIN", "note": None, "expected_revision": first["revision"]},
    )
    assert response.status_code == 201
    remaining = client.get("/api/v1/reviews").json()
    assert remaining["total"] == 1
    assert [item["id"] for item in remaining["items"]] == [second["id"]]
    report = client.get(f"{path}/report.json")
    assert report.status_code == 200
    records = report.json()["job"]["images"]
    assert len(records) == 3
    assert {row["filename"]: row["model_outcome"] for row in records} == expected
    assert {row["filename"]: row["human_decision"] for row in records} == {
        "clean-control.png": None,
        first["filename"]: "UNCERTAIN",
        second["filename"]: None,
    }


def test_dinomaly_heatmap_restores_crop_and_keeps_raw_map_hash(
    system_harness: SystemHarness, monkeypatch: MonkeyPatch
) -> None:
    raw_map = np.zeros((392, 392), dtype=np.float32)
    raw_map[:40, :40] = 1.0
    manifest = ModelBundleManifest(
        category="can",
        runtime_kind="anomalib",
        model_family="dinomaly",
        files=(BundleFile(path="model.pt", sha256="0" * 64, size=1),),
        preprocessing_sha256="1" * 64,
        threshold=0.5,
    )
    inferencer = SimpleNamespace(
        predict=lambda _image: SimpleNamespace(pred_score=np.asarray([0.9]), anomaly_map=raw_map)
    )
    monkeypatch.setattr(ModelRegistry, "register", lambda *_args: manifest)
    monkeypatch.setattr(
        InferenceRuntime,
        "load",
        staticmethod(lambda *_args, **_kwargs: LoadedAnomalibModel(manifest, inferencer)),
    )
    created = system_harness.upload("scratch-review.png")

    assert system_harness.worker.process_once()

    client = system_harness.client
    image = client.get(f"/api/v1/jobs/{created['id']}").json()["images"][0]
    response = client.get(f"/api/v1/artifacts/{image['id']}/anomaly-map")
    displayed = np.asarray(Image.open(BytesIO(response.content)))
    height, width = displayed.shape
    assert displayed[0, 0] == 0
    assert displayed[height * 48 // 448, width * 48 // 448] == 255
    with client.app.state.sessions() as session:
        payload = session.query(Prediction).one().payload
    assert payload["anomaly_map_raw_sha256"] == hashlib.sha256(raw_map.tobytes()).hexdigest()


def test_batch_partial_success_review_and_report(system_harness: SystemHarness) -> None:
    created = system_harness.upload("clean-control.png", "scratch-review.png", corrupt=True)
    assert system_harness.worker.process_once()
    detail = system_harness.client.get(f"/api/v1/jobs/{created['id']}").json()
    assert detail["status"] == "COMPLETED_WITH_ERRORS"
    assert detail["completed_count"] == 2
    assert detail["error_count"] == 1
    assert {item["model_outcome"] for item in detail["images"] if not item["error"]} == {
        "PASS",
        "REVIEW",
    }
    completed = next(item for item in detail["images"] if not item["error"])
    assert completed["anomaly_map_url"] != completed["source_url"]
    assert completed["overlay_url"] != completed["source_url"]
    assert len(completed["anomaly_map_sha256"]) == 64
    assert len(completed["overlay_sha256"]) == 64
    anomaly_response = system_harness.client.get(completed["anomaly_map_url"])
    overlay_response = system_harness.client.get(completed["overlay_url"])
    assert anomaly_response.status_code == 200
    assert overlay_response.status_code == 200
    assert anomaly_response.headers["content-type"] == "image/png"
    assert overlay_response.headers["content-type"] == "image/png"
    assert anomaly_response.content != overlay_response.content
    system_status = system_harness.client.get("/api/v1/system/status").json()
    assert system_status["worker_status"] == "current"
    assert system_status["active_queue"] == 0
    assert system_status["review_backlog"] == 1
    review_item = next(item for item in detail["images"] if item["model_outcome"] == "REVIEW")
    reviewed = system_harness.client.post(
        f"/api/v1/reviews/{review_item['id']}",
        json={"decision": "ACCEPT", "note": "synthetic test", "expected_revision": 0},
    )
    assert reviewed.status_code == 201
    assert reviewed.json()["revision"] == 1
    report = system_harness.client.get(f"/api/v1/jobs/{created['id']}/report.json")
    assert report.status_code == 200
    assert report.json()["job"]["id"] == created["id"]
    assert len(report.headers["x-content-sha256"]) == 64


def test_upload_does_not_publish_a_claimable_job_before_images_commit(
    system_harness: SystemHarness, monkeypatch: MonkeyPatch
) -> None:
    original_create = JobRepository.create
    premature_claims: list[bool] = []

    def create_then_poll(repository: JobRepository, *, category: str, image_count: int) -> object:
        job = original_create(repository, category=category, image_count=image_count)
        premature_claims.append(system_harness.worker.process_once())
        return job

    monkeypatch.setattr(JobRepository, "create", create_then_poll)
    created = system_harness.upload("clean-control.png")
    detail = system_harness.client.get(f"/api/v1/jobs/{created['id']}").json()

    assert premature_claims == []
    assert detail["status"] == "QUEUED"
    assert len(detail["images"]) == 1
