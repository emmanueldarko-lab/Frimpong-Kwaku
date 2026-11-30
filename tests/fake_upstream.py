"""A tiny stand-in for the hosted Ultralytics prediction service (for tests)."""

from fastapi import FastAPI, File, Header, HTTPException, UploadFile

TEST_KEY = "test-key"

fake = FastAPI()


@fake.post("/predict")
async def predict(
    file: UploadFile = File(...),
    authorization: str | None = Header(default=None),
):
    if authorization != f"Bearer {TEST_KEY}":
        raise HTTPException(status_code=401, detail="bad key")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty")

    # Ultralytics-style envelope; three faces, deliberately unsorted.
    return {
        "images": [
            {
                "shape": [480, 640],
                "results": [
                    {"class": 0, "name": "face", "confidence": 0.61,
                     "box": {"x1": 10, "y1": 20, "x2": 110, "y2": 140}},
                    {"class": 0, "name": "face", "confidence": 0.97,
                     "box": {"x1": 200, "y1": 50, "x2": 320, "y2": 200}},
                    {"class": 0, "name": "face", "confidence": 0.33,
                     "box": {"x1": 400, "y1": 60, "x2": 470, "y2": 150}},
                ],
            }
        ]
    }
