def precision_at_k(expected_ids, retrieved_ids, k):

    retrieved = set(retrieved_ids[:k])
    expected = set(expected_ids)

    return len(retrieved & expected) / k


def hit_rate_at_k(expected_ids, retrieved_ids, k):
    if not expected_ids:
        return 1.0 if not retrieved_ids[:k] else 0.0
    return float(bool(set(expected_ids) & set(retrieved_ids[:k])))


def recall_at_k(expected_ids, retrieved_ids, k):

    retrieved = set(retrieved_ids[:k])
    expected = set(expected_ids)

    if not expected:
        raise ValueError("Expected documents required")

    return len(retrieved & expected) / len(expected)


def reciprocal_rank(expected_ids, retrieved_ids):

    expected = set(expected_ids)

    for rank, document_id in enumerate(
        retrieved_ids, start=1
    ):
        if document_id in expected:
            return 1 / rank

    return 0.0


def required_evidence_coverage(expected_ids, selected_ids):
    expected = set(expected_ids)
    if not expected:
        return 1.0
    return len(expected & set(selected_ids)) / len(expected)


def citation_validation_success(accepted_citations, submitted_citations):
    if submitted_citations < 0 or accepted_citations < 0:
        raise ValueError("Citation counts cannot be negative")
    if accepted_citations > submitted_citations:
        raise ValueError("Accepted citations cannot exceed submitted citations")
    if submitted_citations == 0:
        return 0.0
    return accepted_citations / submitted_citations
