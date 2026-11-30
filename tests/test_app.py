import re
import struct
import zlib

from app import main


def make_png() -> bytes:
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    raw = b"\x00\xff\x00\x00"  # 1x1 red pixel
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def test_health_ready(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["configured"] is True
    assert body["status"] == "ready"


def test_frontend_is_served_from_same_origin(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Frimpong Face Detect" in r.text

    for asset, marker in (("/assets/app.js", "checkHealth"), ("/assets/styles.css", ".sidebar")):
        a = client.get(asset)
        assert a.status_code == 200, asset
        assert marker in a.text


def test_app_js_has_no_markdown_fences(client):
    js = client.get("/assets/app.js").text
    assert not re.search(r"^\s*```", js, re.M)


def test_favicon_is_quiet(client):
    assert client.get("/favicon.ico").status_code == 204


def test_detect_end_to_end(client):
    r = client.post("/api/detect", files={"file": ("p.png", make_png(), "image/png")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is True
    assert body["detection_count"] == 3
    # primary subject = highest confidence
    assert body["primary_subject"]["confidence"] == 0.97
    first = body["detections"][0]
    assert {"x1", "y1", "x2", "y2", "label", "confidence"} <= first.keys()


def test_detect_trusts_file_bytes_not_browser_mime(client):
    # Browser says octet-stream (happens on some Windows setups) but it is a real PNG.
    r = client.post("/api/detect", files={"file": ("p.png", make_png(), "application/octet-stream")})
    assert r.status_code == 200


def test_detect_rejects_non_image(client):
    r = client.post("/api/detect", files={"file": ("x.png", b"not an image", "image/png")})
    assert r.status_code == 415


def test_detect_rejects_empty(client):
    r = client.post("/api/detect", files={"file": ("x.png", b"", "image/png")})
    assert r.status_code == 400


def test_detect_rejects_oversize(client, monkeypatch):
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 10)
    r = client.post("/api/detect", files={"file": ("p.png", make_png(), "image/png")})
    assert r.status_code == 413


def test_wrong_api_key_gives_helpful_error(client, monkeypatch):
    monkeypatch.setattr(main, "API_KEY", "wrong")
    r = client.post("/api/detect", files={"file": ("p.png", make_png(), "image/png")})
    assert r.status_code == 502
    assert "API_KEY" in r.json()["detail"]


def test_unconfigured_returns_503(client, monkeypatch):
    monkeypatch.setattr(main, "API_KEY", "")
    r = client.post("/api/detect", files={"file": ("p.png", make_png(), "image/png")})
    assert r.status_code == 503
    assert client.get("/api/health").json()["configured"] is False


def test_standardise_handles_other_box_shapes():
    payload = {"predictions": [
        {"class_name": "face", "confidence": 0.9, "x": 50, "y": 50, "width": 20, "height": 40},
        {"label": "face", "score": 0.5, "bbox": {"left": 1, "top": 2, "right": 3, "bottom": 4}},
        {"name": "face", "conf": 0.4, "box": {"xyxy": [5, 6, 7, 8]}},
    ]}
    dets, _ = main.standardise_predictions(payload)
    assert len(dets) == 3
    assert (dets[0]["x1"], dets[0]["y1"], dets[0]["x2"], dets[0]["y2"]) == (40, 30, 60, 70)


def test_primary_index_points_at_most_confident_detection(client):
    body = client.post("/api/detect", files={"file": ("p.png", make_png(), "image/png")}).json()
    idx = body["primary_index"]
    assert body["detections"][idx]["confidence"] == 0.97


def test_health_reports_upload_limit(client):
    assert client.get("/api/health").json()["max_upload_mb"] == main.MAX_UPLOAD_BYTES // (1024 * 1024)
