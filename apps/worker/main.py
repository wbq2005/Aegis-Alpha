from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def main() -> None:
    """Phase 1 worker seam; intentionally does not run live or scheduled jobs."""
    logger.info("AegisAlpha worker skeleton ready; no jobs configured")


if __name__ == "__main__":
    main()
