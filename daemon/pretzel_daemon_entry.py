"""Standalone frozen entrypoint for the bundled Pretzel desktop daemon."""
from __future__ import annotations

import multiprocessing
import os
import sys
import types

# MediaPipe's unused drawing_utils imports matplotlib.pyplot at top-level.
# In the frozen desktop bundle we exclude matplotlib (~20MB + font-cache stall)
# and provide a minimal stub so mediapipe.tasks loads cleanly and instantaneously.
if "matplotlib" not in sys.modules:
    try:
        import matplotlib.pyplot  # noqa: F401
    except ImportError:
        _mpl = types.ModuleType("matplotlib")
        _plt = types.ModuleType("matplotlib.pyplot")
        _mpl.pyplot = _plt  # type: ignore[attr-defined]
        sys.modules["matplotlib"] = _mpl
        sys.modules["matplotlib.pyplot"] = _plt

import uvicorn

from unslouch_daemon.main import app


def main() -> None:
    multiprocessing.freeze_support()
    host = os.environ.get("UNSLOUCH_HOST", "127.0.0.1")
    port = int(os.environ.get("UNSLOUCH_PORT", "8765"))
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level="info",
    )


if __name__ == "__main__":
    main()
