"""Start the service: `python -m exposure` with PORT (and optionally DATA_DIR) in the environment."""

import os

from .api import Service
from .server import make_server


def main():
    """Restore stored state, then serve until killed."""
    service = Service(os.environ.get("DATA_DIR", "/data"))
    service.start()
    make_server(int(os.environ["PORT"]), service).serve_forever()


if __name__ == "__main__":
    main()
