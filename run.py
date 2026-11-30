"""
Frimpong Face Detect - one-command launcher.

    python run.py

Starts the FastAPI backend, which also serves the frontend, then opens
http://127.0.0.1:8000 in your browser. Set FACESENSE_OPEN_BROWSER=0 to skip
opening the browser, or FACESENSE_HOST / FACESENSE_PORT to change the address.
"""

from __future__ import annotations

import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
os.chdir(BASE_DIR)
sys.path.insert(0, str(BASE_DIR))

try:
    import uvicorn
    from dotenv import load_dotenv
except ImportError:
    sys.exit(
        "Dependencies are missing. Run:  pip install -r requirements.txt\n"
        "(or just use start.bat, which does it for you)."
    )

load_dotenv(BASE_DIR / ".env")

HOST = os.getenv("FACESENSE_HOST", "127.0.0.1").strip() or "127.0.0.1"
PORT = int(os.getenv("FACESENSE_PORT", "8000"))
OPEN_BROWSER = os.getenv("FACESENSE_OPEN_BROWSER", "1").strip().lower() not in {
    "0", "false", "no"
}


def port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host, port)) == 0


def open_browser_when_ready(url: str) -> None:
    for _ in range(60):
        try:
            with urllib.request.urlopen(f"{url}/api/health", timeout=1):
                webbrowser.open(url)
                return
        except Exception:
            time.sleep(0.5)


def main() -> None:
    if port_in_use(HOST, PORT):
        sys.exit(
            f"Port {PORT} is already in use. Close the other FaceSense window, "
            f"or set FACESENSE_PORT in .env to a different port."
        )

    url = f"http://{HOST}:{PORT}"

    print(f"\n  Frimpong Face Detect  ->  {url}")
    print("  Press CTRL+C to stop.\n")

    if OPEN_BROWSER:
        threading.Thread(
            target=open_browser_when_ready, args=(url,), daemon=True
        ).start()

    uvicorn.run("app.main:app", host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    main()
