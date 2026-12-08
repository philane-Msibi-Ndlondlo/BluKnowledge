def reciprocal_rank_fusion(
    rankings: list[list[dict]],
    constant: int = 60
) -> list[dict]:

    scores = {}
    documents = {}

    for ranking in rankings:

        for rank, document in enumerate(
            ranking, start=1
        ):

            document_id = document["id"]

            documents[document_id] = document

            scores[document_id] = (
                scores.get(document_id, 0)
                + 1 / (constant + rank)
            )

    results = [
        {
            **documents[document_id],
            "score": score
        }
        for document_id, score in scores.items()
    ]

    return sorted(
        results,
        key=lambda item: (-item["score"], item["id"])
    )