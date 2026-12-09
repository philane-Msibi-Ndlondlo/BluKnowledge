from __future__ import annotations

import os

from openai import OpenAI


def create_openai_client() -> OpenAI:
    """Create a bounded client without automatic retries of ambiguous paid calls."""
    return OpenAI(
        timeout=max(1.0, min(float(os.getenv("OPENAI_TIMEOUT_SECONDS", "60")), 300.0)),
        max_retries=0,
    )

