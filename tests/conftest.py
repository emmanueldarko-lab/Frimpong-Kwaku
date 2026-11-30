import os
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
import uvicorn

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def upstream_url():
    from fake_upstream import fake

    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(fake, host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)

    yield f"http://127.0.0.1:{port}"

    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture(scope="session")
def client(upstream_url):
    # Bare host on purpose: exercises the /predict fallback.
    os.environ["ULTRALYTICS_API_KEY"] = "test-key"
    os.environ["ULTRALYTICS_PREDICT_URL"] = upstream_url

    from fastapi.testclient import TestClient
    from app import main

    main.API_KEY = "test-key"
    main.PREDICT_URL = upstream_url

    with TestClient(main.app) as c:
        yield c
