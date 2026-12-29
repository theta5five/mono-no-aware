import os
import sys

import uvicorn

from .api import create_app


def load_env(path=".env"):
    """Read simple NAME=value lines. Variables that are already set win."""
    if os.path.isfile(path):
        for line in open(path, encoding="utf-8"):
            name, eq, value = line.strip().partition("=")
            if eq and not name.startswith("#"):
                os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


if __name__ == "__main__":
    load_env()
    if sys.argv[1:2] == ["layout"]:
        from .layout import show
        show(int(sys.argv[2]))
        sys.exit()
    if sys.argv[1:2] == ["service"]:
        from .service import command
        sys.exit(command(sys.argv[2:]))
    uvicorn.run(create_app(), host=os.getenv("MNA_BIND", "127.0.0.1"), port=int(os.getenv("MNA_PORT", "8420")))
