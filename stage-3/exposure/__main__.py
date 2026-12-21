"""Start the service: `python -m exposure` with PORT (and optionally DATA_DIR) in the environment."""

import gc
import os

from .api import Service
from .server import make_server


GC_YOUNG, GC_MIDDLE, GC_OLD = 50_000, 50, 1_000_000_000


def main():
    """Restore stored state, then serve until killed."""
    service = Service(os.environ.get("DATA_DIR", "/data"))
    service.start()
    # The state is large and holds no reference cycles worth hunting: freeze what start-up
    # built and make full collections too rare to stall a request.
    gc.collect()
    gc.freeze()
    gc.set_threshold(GC_YOUNG, GC_MIDDLE, GC_OLD)
    make_server(int(os.environ["PORT"]), service).serve_forever()


if __name__ == "__main__":
    main()
