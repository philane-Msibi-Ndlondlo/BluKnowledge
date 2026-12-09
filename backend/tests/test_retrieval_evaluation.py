import json
from pathlib import Path

import pytest

from app.evaluation.retrieval_metrics import (
    citation_validation_success,
    hit_rate_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    required_evidence_coverage,
)


def test_agreement_evaluation_dataset_contains_required_questions():
    path = Path(__file__).parents[1] / "data" / "evaluation" / "agreement_questions.json"
    questions = json.loads(path.read_text())["questions"]
    assert len(questions) == 8
    assert {item["question"] for item in questions} >= {
        "What is the total agreement value?",
        "What are the four payment milestones?",
        "What information is unavailable in the agreement?",
    }


def test_retrieval_and_citation_metrics_use_actual_ranked_ids():
    expected = [2, 4]
    retrieved = [3, 2, 5, 4]
    assert hit_rate_at_k(expected, retrieved, 3) == 1.0
    assert precision_at_k(expected, retrieved, 3) == pytest.approx(1 / 3)
    assert recall_at_k(expected, retrieved, 3) == 0.5
    assert reciprocal_rank(expected, retrieved) == 0.5
    assert required_evidence_coverage(expected, retrieved[:4]) == 1.0
    assert citation_validation_success(4, 5) == 0.8
