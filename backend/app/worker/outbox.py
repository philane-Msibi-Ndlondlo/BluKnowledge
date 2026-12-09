from __future__ import annotations

import logging
import os
import signal
from threading import Event

from app.documents.processing import dispatch_outbox_batch, recover_stale_jobs
from app.runtime import validate_production_environment


logger = logging.getLogger(__name__)
stopping = Event()


def _stop(*_args) -> None:
    stopping.set()


def main() -> None:
    validate_production_environment()
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    interval = max(0.25, min(float(os.getenv("OUTBOX_POLL_SECONDS", "2")), 30.0))
    logger.info("Outbox publisher started")
    while not stopping.is_set():
        try:
            dispatch_outbox_batch()
            recover_stale_jobs()
        except Exception:
            logger.exception("Outbox publisher cycle failed")
        stopping.wait(interval)
    logger.info("Outbox publisher stopped")


if __name__ == "__main__":
    main()
