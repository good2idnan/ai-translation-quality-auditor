"""Run the native app with a temporary CPU-only Ollama process and existing local weights."""

import argparse
import os
import shutil
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import uvicorn
from transaudit.api import create_app
from transaudit.config import Settings
from transaudit.judges import picker_available


def model_directory() -> Path:
    configured = os.environ.get("OLLAMA_MODELS")
    if configured and Path(configured).is_dir():
        return Path(configured)
    default = Path.home() / ".ollama" / "models"
    if not default.is_dir():
        raise SystemExit("No installed Ollama model directory found. Check OLLAMA_MODELS.")
    if configured:
        print("Configured model directory unavailable. Using this user's default Ollama folder.")
    return default


@contextmanager
def cpu_ollama():
    binary = shutil.which("ollama")
    if not binary:
        raise SystemExit("Install Ollama first or run the auditor without -OllamaCpu.")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host = f"127.0.0.1:{sock.getsockname()[1]}"
    env = dict(
        os.environ,
        OLLAMA_MODELS=str(model_directory()),
        OLLAMA_HOST=host,
        OLLAMA_NO_CLOUD="1",
        CUDA_VISIBLE_DEVICES="-1",
        GGML_VK_VISIBLE_DEVICES="-1",
        OLLAMA_VULKAN="false",
        OLLAMA_NUM_PARALLEL="1",
    )
    url = "http://" + host
    with subprocess.Popen(
        [binary, "serve"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as server:
        try:
            with httpx.Client(base_url=url, timeout=1, trust_env=False) as client:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline and server.poll() is None:
                    try:
                        if client.get("/api/version").is_success:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.25)
                else:
                    raise SystemExit("Ollama did not start. Check your installation and model folder.")
            yield url
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()


def main(port: int = 8000):
    settings = Settings()
    if not picker_available(settings):
        raise SystemExit("Local model selection is disabled. Check the server settings.")
    with cpu_ollama() as url:
        settings.judge_url = url
        uvicorn.run(
            create_app(settings), host="127.0.0.1", port=port, access_log=False, proxy_headers=False
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    main(parser.parse_args().port)
