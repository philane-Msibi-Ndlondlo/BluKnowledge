from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal

from sqlalchemy import func, select

from app.database.connection import SessionLocal
from app.database.models import AIExecution, ConversationMessage, MessageFeedback, ProcessingJob
from app.security.context import AuthContext


def _percentile(values: list[int], percentile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    if lower == upper:
        return float(ordered[lower])
    return float(ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower))


class AnalyticsService:
    def get(self, context: AuthContext) -> dict:
        with SessionLocal() as session:
            executions = session.execute(
                select(AIExecution).where(AIExecution.organization_id == context.organization_id)
            ).scalars().all()
            questions = session.scalar(
                select(func.count(ConversationMessage.id)).where(
                    ConversationMessage.organization_id == context.organization_id,
                    ConversationMessage.role == "user",
                )
            ) or 0
            feedback_rows = session.execute(
                select(MessageFeedback.category, func.count(MessageFeedback.id))
                .where(MessageFeedback.organization_id == context.organization_id)
                .group_by(MessageFeedback.category)
            ).all()
            jobs = session.execute(
                select(ProcessingJob).where(ProcessingJob.organization_id == context.organization_id)
            ).scalars().all()

        statuses = Counter(execution.status for execution in executions)
        durations = [execution.duration_ms for execution in executions]
        known_input = [execution.input_tokens for execution in executions if execution.input_tokens is not None]
        known_output = [execution.output_tokens for execution in executions if execution.output_tokens is not None]
        known_total = [execution.total_tokens for execution in executions if execution.total_tokens is not None]
        known_costs = [execution.estimated_cost_usd for execution in executions if execution.estimated_cost_usd is not None]
        model_counts = Counter(execution.model or "unknown" for execution in executions)

        stage_values: dict[str, list[float]] = defaultdict(list)
        for execution in executions:
            for stage, metrics in (execution.stage_metrics or {}).items():
                duration = metrics.get("duration_ms") if isinstance(metrics, dict) else None
                if isinstance(duration, (int, float)):
                    stage_values[stage].append(float(duration))

        processing_states = Counter(job.state for job in jobs)
        processing_durations = [job.processing_duration_ms for job in jobs if job.processing_duration_ms is not None]
        return {
            "questions": int(questions),
            "executions": len(executions),
            "statuses": {
                "completed": statuses["completed"],
                "insufficient": statuses["insufficient"],
                "citation_failed": statuses["citation_failed"],
                "failed": statuses["failed"],
                "cancelled": statuses["cancelled"],
            },
            "latency_ms": {
                "average": round(sum(durations) / len(durations), 3) if durations else None,
                "median": _percentile(durations, 0.5),
                "p95": _percentile(durations, 0.95),
                "p99": _percentile(durations, 0.99),
            },
            "tokens": {
                "input": sum(known_input) if known_input else None,
                "output": sum(known_output) if known_output else None,
                "total": sum(known_total) if known_total else None,
                "unknown_executions": sum(execution.total_tokens is None for execution in executions),
            },
            "estimated_cost_usd": str(sum(known_costs, Decimal("0"))) if known_costs else None,
            "unknown_cost_executions": sum(execution.estimated_cost_usd is None for execution in executions),
            "models": dict(sorted(model_counts.items())),
            "feedback": {category: count for category, count in feedback_rows},
            "stage_latency_ms": {
                stage: {
                    "average": round(sum(values) / len(values), 3),
                    "p95": _percentile([round(value) for value in values], 0.95),
                }
                for stage, values in sorted(stage_values.items())
            },
            "processing": {
                "jobs": len(jobs),
                "states": dict(sorted(processing_states.items())),
                "average_duration_ms": round(sum(processing_durations) / len(processing_durations), 3) if processing_durations else None,
            },
            "retrieval_evaluation": None,
            "accuracy_claimed": False,
        }
