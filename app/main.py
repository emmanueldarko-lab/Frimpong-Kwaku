from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles


# =========================================================
# 1. PROJECT PATHS AND ENVIRONMENT CONFIGURATION
# =========================================================

BASE_DIR = Path(__file__).resolve().parent.parent

FRONTEND_FILE = BASE_DIR / "index.html"
ASSETS_DIR = BASE_DIR / "assets"

# Support both possible .env locations.
ENV_FILE = BASE_DIR / ".env"

if not ENV_FILE.is_file():
    ENV_FILE = BASE_DIR / "backend" / ".env"

load_dotenv(dotenv_path=ENV_FILE)

APP_NAME = "Frimpong Face Detect"
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "15")) * 1024 * 1024

ALLOWED_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp"
}

API_KEY = os.getenv("ULTRALYTICS_API_KEY", "").strip()
PREDICT_URL = os.getenv("ULTRALYTICS_PREDICT_URL", "").strip()

AUTH_HEADER = os.getenv(
    "ULTRALYTICS_AUTH_HEADER",
    "Authorization"
).strip()

AUTH_SCHEME = os.getenv(
    "ULTRALYTICS_AUTH_SCHEME",
    "Bearer"
).strip()

FILE_FIELD = os.getenv(
    "ULTRALYTICS_FILE_FIELD",
    "file"
).strip() or "file"

MODEL_NAME = os.getenv(
    "FACESENSE_MODEL_NAME",
    "Frimpong Face Detector"
).strip()

DEBUG_RAW = os.getenv("FACESENSE_DEBUG_RAW", "").strip().lower() in {
    "1", "true", "yes"
}


# =========================================================
# 2. FASTAPI APPLICATION
# =========================================================

app = FastAPI(
    title=APP_NAME,
    description="Frimpong Face Detect face detection application.",
    version="1.0.0"
)


# =========================================================
# 3. FRONTEND INTEGRATION
# =========================================================

if not FRONTEND_FILE.is_file():
    raise RuntimeError(
        f"Frontend index.html was not found: {FRONTEND_FILE}"
    )

if not ASSETS_DIR.is_dir():
    raise RuntimeError(
        f"Frontend assets directory was not found: {ASSETS_DIR}"
    )

# Serve frontend CSS, JavaScript and other assets.
app.mount(
    "/assets",
    StaticFiles(directory=str(ASSETS_DIR)),
    name="assets"
)


# =========================================================
# 4. CORS CONFIGURATION
# =========================================================

origins = [
    item.strip()
    for item in os.getenv(
        "CORS_ORIGINS",
        (
            "http://127.0.0.1:5501,"
            "http://localhost:5501,"
            "http://127.0.0.1:5500,"
            "http://localhost:5500"
        )
    ).split(",")
    if item.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


# =========================================================
# 5. MODEL CONFIGURATION HELPERS
# =========================================================

def is_configured() -> bool:
    return bool(API_KEY and PREDICT_URL)


def make_headers() -> dict[str, str]:
    value = (
        f"{AUTH_SCHEME} {API_KEY}".strip()
        if AUTH_SCHEME
        else API_KEY
    )

    return {
        AUTH_HEADER: value
    }


# =========================================================
# 5b. UPLOAD + UPSTREAM HELPERS
# =========================================================

def sniff_image_type(data: bytes) -> str | None:

    """Detect the real image type from magic bytes (not from the browser)."""

    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"

    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"

    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"

    return None


def predict_url_candidates() -> list[str]:

    """
    The configured URL first. If it is a bare host (no path) the hosted
    service usually exposes the model at /predict, so try that as a fallback.
    """

    url = PREDICT_URL.rstrip("/")

    candidates = [PREDICT_URL]

    if urlsplit(url).path in ("", "/"):
        candidates.append(url + "/predict")

    return candidates


# =========================================================
# 6. PREDICTION RESPONSE HELPERS
# =========================================================

def first_dict(value: Any) -> dict[str, Any]:

    if isinstance(value, list):
        return (
            value[0]
            if value and isinstance(value[0], dict)
            else {}
        )

    return value if isinstance(value, dict) else {}


def to_float(
    value: Any,
    default: float | None = None
) -> float | None:

    try:
        return float(value)

    except (TypeError, ValueError):
        return default


# =========================================================
# 7. BOUNDING BOX NORMALISATION
# =========================================================

def normalise_box(
    item: dict[str, Any],
    image_width: float | None,
    image_height: float | None
) -> dict[str, Any] | None:

    """
    Convert common bounding-box formats into:

    x1, y1, x2, y2
    """

    box = (
        item.get("box")
        or item.get("bbox")
        or item
    )

    if not isinstance(box, dict):
        return None

    x1 = to_float(
        box.get("x1", box.get("left"))
    )

    y1 = to_float(
        box.get("y1", box.get("top"))
    )

    x2 = to_float(
        box.get("x2", box.get("right"))
    )

    y2 = to_float(
        box.get("y2", box.get("bottom"))
    )

    if None in (x1, y1, x2, y2):

        x = to_float(box.get("x"))
        y = to_float(box.get("y"))

        width = to_float(
            box.get("width", box.get("w"))
        )

        height = to_float(
            box.get("height", box.get("h"))
        )

        if None in (x, y, width, height):

            coords = box.get("xyxy")

            if isinstance(coords, (list, tuple)) and len(coords) >= 4:

                x1, y1, x2, y2 = map(
                    float,
                    coords[:4]
                )

            else:
                return None

        else:

            # x and y represent the centre.
            x1 = x - width / 2
            y1 = y - height / 2

            x2 = x + width / 2
            y2 = y + height / 2

    return {
        "x1": x1,
        "y1": y1,
        "x2": x2,
        "y2": y2
    }


# =========================================================
# 8. EXTRACT RAW MODEL PREDICTIONS
# =========================================================

def extract_raw_predictions(
    payload: Any
) -> tuple[list[Any], dict[str, Any]]:

    """Extract predictions from common Ultralytics responses."""

    prediction_keys = (
        "predictions",
        "results",
        "detections",
        "boxes",
        "objects"
    )

    if isinstance(payload, list):

        if payload and isinstance(payload[0], dict):

            first = payload[0]

            for key in prediction_keys:

                if isinstance(first.get(key), list):
                    return first[key], first

        return payload, {}

    if not isinstance(payload, dict):
        return [], {}

    # Check top-level predictions.
    for key in (
        "detections",
        "predictions",
        "boxes",
        "results",
        "objects"
    ):

        value = payload.get(key)

        if isinstance(value, list):

            if len(value) == 1 and isinstance(value[0], dict):

                nested = value[0]

                for nested_key in prediction_keys:

                    if isinstance(nested.get(nested_key), list):
                        return nested[nested_key], nested

            return value, payload

    # Check predictions inside images.
    images = payload.get("images")

    if isinstance(images, list) and images:

        image_result = first_dict(images)

        for key in prediction_keys:

            value = image_result.get(key)

            if isinstance(value, list):
                return value, image_result

    # Check nested response envelopes.
    for key in ("data", "result"):

        nested = payload.get(key)

        if isinstance(nested, (dict, list)):

            predictions, metadata = extract_raw_predictions(
                nested
            )

            if predictions:
                return predictions, metadata

    return [], payload


# =========================================================
# 9. STANDARDISE MODEL PREDICTIONS
# =========================================================

def standardise_predictions(
    payload: Any
) -> tuple[list[dict[str, Any]], dict[str, Any]]:

    raw, metadata = extract_raw_predictions(payload)

    image_width = to_float(
        metadata.get("width")
        or metadata.get("image_width")
    )

    image_height = to_float(
        metadata.get("height")
        or metadata.get("image_height")
    )

    detections: list[dict[str, Any]] = []

    for item in raw:

        if not isinstance(item, dict):
            continue

        # Extract class name.
        label = (
            item.get("class_name")
            or item.get("label")
            or item.get("name")
            or item.get("className")
        )

        if label is None:

            class_value = item.get("class")

            if isinstance(class_value, dict):
                label = class_value.get("name")

            elif class_value is not None:
                label = class_value

        if label is None:
            label = "Person"

        # Extract confidence.
        confidence = to_float(
            item.get(
                "confidence",
                item.get(
                    "conf",
                    item.get("score")
                )
            )
        )

        # Extract bounding box.
        coords = normalise_box(
            item,
            image_width,
            image_height
        )

        if not coords:
            continue

        detections.append({

            "class_name": str(label),

            "label": str(label),

            "confidence": confidence,

            **coords

        })

    return detections, metadata


# =========================================================
# 10. SELECT PRIMARY DETECTION
# =========================================================

def choose_primary(
    detections: list[dict[str, Any]]
) -> dict[str, Any] | None:

    if not detections:
        return None

    generic = {
        "person",
        "face",
        "human",
        "unknown"
    }

    named = [
        detection
        for detection in detections
        if detection["class_name"].strip().lower() not in generic
    ]

    candidates = named or detections

    return max(
        candidates,
        key=lambda detection: detection.get("confidence") or 0
    )


# =========================================================
# 11. FRONTEND HOME PAGE
# =========================================================

@app.get("/")
async def root():

    """
    Serve the Frimpong Face Detect frontend.

    The frontend and backend now share one address.
    """

    return FileResponse(
        FRONTEND_FILE,
        media_type="text/html"
    )


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():

    return Response(status_code=204)


# =========================================================
# 12. HEALTH CHECK
# =========================================================

@app.get("/api/health")
async def health():

    return {

        "success": True,

        "status": (
            "ready"
            if is_configured()
            else "configuration_required"
        ),

        "configured": is_configured(),

        "model": MODEL_NAME,

        "max_upload_mb": MAX_UPLOAD_BYTES // (1024 * 1024),

        "provider": "Ultralytics hosted inference"

    }


# =========================================================
# 13. FACE DETECTION API
# =========================================================

@app.post("/api/detect")
async def detect(file: UploadFile = File(...)):

    # Check API configuration.
    if not is_configured():

        raise HTTPException(
            status_code=503,
            detail=(
                "Ultralytics is not configured. "
                "Check your .env configuration."
            )
        )

    # Read at most the configured limit plus one byte.
    image_bytes = await file.read(
        MAX_UPLOAD_BYTES + 1
    )

    if not image_bytes:

        raise HTTPException(
            status_code=400,
            detail="The uploaded image is empty."
        )

    # Check upload size.
    if len(image_bytes) > MAX_UPLOAD_BYTES:

        raise HTTPException(
            status_code=413,
            detail="Image exceeds the configured upload limit."
        )

    # Validate image type from the real file content.
    content_type = sniff_image_type(image_bytes)

    if content_type not in ALLOWED_TYPES:

        raise HTTPException(
            status_code=415,
            detail=(
                "Unsupported image type. "
                "Upload JPG, PNG or WEBP."
            )
        )

    # Prepare upstream request.
    headers = make_headers()

    files = {

        FILE_FIELD: (

            file.filename or "image.jpg",

            image_bytes,

            content_type

        )

    }

    timeout = httpx.Timeout(
        float(
            os.getenv(
                "INFERENCE_TIMEOUT_SECONDS",
                "90"
            )
        )
    )

    # Send image to Ultralytics.
    try:

        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True
        ) as client:

            upstream = None

            for url in predict_url_candidates():

                upstream = await client.post(

                    url,

                    headers=headers,

                    files=files

                )

                # Only fall through to the next candidate on "not found".
                if upstream.status_code not in (404, 405):
                    break

    except httpx.TimeoutException:

        raise HTTPException(
            status_code=504,
            detail=(
                "The hosted model did not respond "
                "before the timeout."
            )
        )

    except httpx.RequestError as exc:

        raise HTTPException(
            status_code=502,
            detail=(
                "Could not reach hosted prediction service: "
                f"{exc.__class__.__name__}."
            )
        )

    # Check upstream response.
    if upstream.status_code >= 400:

        hint = ""

        if upstream.status_code in (401, 403):
            hint = " Check ULTRALYTICS_API_KEY and the auth header settings in .env."

        elif upstream.status_code in (404, 405):
            hint = " Check ULTRALYTICS_PREDICT_URL in .env (it may need a /predict path)."

        raise HTTPException(
            status_code=502,
            detail=(
                "Ultralytics prediction service returned "
                f"HTTP {upstream.status_code}.{hint}"
            )
        )

    # Parse JSON response.
    try:

        upstream_payload = upstream.json()

    except ValueError:

        raise HTTPException(
            status_code=502,
            detail=(
                "The hosted prediction service "
                "returned a non-JSON response."
            )
        )

    # Optional raw-response logging (set FACESENSE_DEBUG_RAW=1).
    if DEBUG_RAW:

        print(
            "\n========== ULTRALYTICS RAW RESPONSE =========="
        )

        print(
            json.dumps(
                upstream_payload,
                indent=2,
                ensure_ascii=False
            )[:6000]
        )

        print(
            "========== END RAW RESPONSE ==========\n"
        )

    # Standardise predictions.
    detections, metadata = standardise_predictions(
        upstream_payload
    )

    primary = choose_primary(detections)

    # Return frontend-compatible response.
    return {

        "success": True,

        "model": MODEL_NAME,

        "detection_count": len(detections),

        "primary_subject": (

            {

                "name": primary["class_name"],

                "confidence": primary["confidence"]

            }

            if primary else None

        ),

        "primary_index": (
            detections.index(primary)
            if primary else None
        ),

        "detections": detections,

        "upstream": {

            "status_code": upstream.status_code,

            "image_width": (
                metadata.get("width")
                or metadata.get("image_width")
            ),

            "image_height": (
                metadata.get("height")
                or metadata.get("image_height")
            )

        }

    }
