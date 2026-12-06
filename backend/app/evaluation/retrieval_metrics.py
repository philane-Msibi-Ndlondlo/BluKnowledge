def precision_at_k(expected_ids, retrieved_ids, k):

    retrieved = set(retrieved_ids[:k])
    expected = set(expected_ids)

    return len(retrieved & expected) / k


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