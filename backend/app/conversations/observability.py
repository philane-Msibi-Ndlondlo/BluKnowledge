from __future__ import annotations

import json
import os
from decimal import Decimal, InvalidOperation


def estimate_cost_usd(model: str | None, input_tokens: int | None, output_tokens: int | None) -> Decimal | None:
    """Return configured Decimal pricing; unknown model or usage stays unknown."""
    if not model or input_tokens is None or output_tokens is None:
        return None
    raw = os.getenv("MODEL_PRICING_USD_PER_MILLION_JSON", "{}")
    try:
        pricing = json.loads(raw).get(model)
        if not isinstance(pricing, dict):
            return None
        input_price = Decimal(str(pricing["input"]))
        output_price = Decimal(str(pricing["output"]))
        return ((Decimal(input_tokens) * input_price) + (Decimal(output_tokens) * output_price)) / Decimal(1_000_000)
    except (json.JSONDecodeError, KeyError, TypeError, InvalidOperation):
        return None


class LangSmithObserver:
    """Opt-in, content-free tracing. Local database telemetry is always authoritative."""

    def __init__(self) -> None:
        self.enabled = os.getenv("LANGSMITH_ENABLED", "false").lower() == "true"

    def record(self, state: dict) -> str | None:
        if not self.enabled:
            return None
        api_key = os.getenv("LANGSMITH_API_KEY")
        endpoint = os.getenv("LANGSMITH_ENDPOINT", "https://eu.api.smith.langchain.com").rstrip("/")
        if not api_key:
            raise RuntimeError("LANGSMITH_ENABLED requires LANGSMITH_API_KEY")
        if endpoint not in {"https://api.smith.langchain.com", "https://eu.api.smith.langchain.com"}:
            raise RuntimeError("LANGSMITH_ENDPOINT must use the official US or EU SaaS endpoint")

        from langsmith.run_trees import RunTree

        question = state["question"]
        root = RunTree(
            name="bluknowledge-conversational-rag",
            run_type="chain",
            project_name=os.getenv("LANGSMITH_PROJECT", "bluknowledge"),
            api_url=endpoint,
            api_key=api_key,
            inputs={
                "question_characters": len(question),
                "history_messages": len(state.get("history", [])),
                "content_redacted": True,
            },
        )
        root.post()
        for stage, metrics in state.get("stage_metrics", {}).items():
            child = root.create_child(name=stage, run_type="tool", inputs={"redacted": True})
            child.post()
            child.end(outputs={"duration_ms": metrics.get("duration_ms"), "status": metrics.get("status")})
            child.patch()
        result = state.get("result", {})
        root.end(outputs={
            "status": state.get("status"),
            "source_count": len(result.get("retrieved_sources", [])),
            "citation_count": len(result.get("citations", [])),
        })
        root.patch()
        return str(root.id)
