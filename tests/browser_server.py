"""Start the real ASGI server and shut it down cleanly when the temporary stop file appears."""

import sys
import time
from pathlib import Path
from threading import Thread

import uvicorn

server = uvicorn.Server(
    uvicorn.Config("transaudit.api:app", host="127.0.0.1", port=18723, access_log=False)
)


def stop_on_signal() -> None:
    while not Path(sys.argv[1]).exists():
        time.sleep(0.15)
    server.should_exit = True


Thread(target=stop_on_signal, daemon=True).start()
server.run()
