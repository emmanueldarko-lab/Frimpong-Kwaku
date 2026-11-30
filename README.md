# Frimpong Face Detect

FastAPI backend + web frontend in one project. **One command** starts both
(the backend serves the frontend on the same address, so there is no CORS or
second server to manage). The Ultralytics API key stays on the server.

## Run it

Windows (creates `.venv`, installs dependencies, starts the app, opens the browser):

```powershell
.\start.bat
```

Or manually, from the project folder:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py
```

Then open <http://127.0.0.1:8000> (it opens automatically).
API docs: <http://127.0.0.1:8000/docs> - health: <http://127.0.0.1:8000/api/health>

## Configure

Copy `.env.example` to `.env` and set:

| Variable | Meaning |
| --- | --- |
| `ULTRALYTICS_API_KEY` | your key (never put it in frontend code or share `.env`) |
| `ULTRALYTICS_PREDICT_URL` | your deployed prediction URL. If it has no path, `/predict` is tried automatically |
| `FACESENSE_PORT` / `FACESENSE_HOST` | change the address (default `127.0.0.1:8000`) |
| `FACESENSE_OPEN_BROWSER` | `0` to stop the browser opening |
| `FACESENSE_DEBUG_RAW` | `1` to print the raw model response in the terminal |

## Test

```powershell
pip install -r requirements-dev.txt
python -m pytest -q
```

The tests start a fake prediction service, so they run offline and never use your real key.

## Endpoints

- `GET /` - the frontend
- `GET /api/health` - `configured: true` when key + URL are set
- `POST /api/detect` - multipart field `file` (JPG/PNG/WEBP, up to `MAX_UPLOAD_MB`);
  returns `detections`, `primary_subject` and `primary_index` (the highest-confidence named detection)

The backend can only show a person's name if the deployed model returns it as a class label.

## Deploy: GitHub + Vercel

1. Push to GitHub (`.env` and `.venv` are git-ignored, so your key is never uploaded):

   ```powershell
   git init
   git add .
   git status        # confirm .env is NOT listed
   git commit -m "Frimpong Face Detect"
   git branch -M main
   git remote add origin https://github.com/<your-username>/<repo-name>.git
   git push -u origin main
   ```

2. In Vercel: **Add New -> Project -> Import** the GitHub repo. Leave Framework as detected
   (FastAPI) and do not set a build command.
3. Before deploying, add **Environment Variables**:

   | Name | Value |
   | --- | --- |
   | `ULTRALYTICS_API_KEY` | your key |
   | `ULTRALYTICS_PREDICT_URL` | your deployed prediction URL |
   | `MAX_UPLOAD_MB` | `4` (Vercel rejects request bodies over ~4.5 MB) |
   | `INFERENCE_TIMEOUT_SECONDS` | `50` |

4. Deploy, then open `https://<your-project>.vercel.app/api/health` - it should show `"configured": true`.

`python run.py` / `start.bat` are for running locally only and are not used on Vercel.
