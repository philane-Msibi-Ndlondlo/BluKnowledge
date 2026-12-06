import numpy as np


def cosine_similarity(
    vector_a: np.ndarray,
    vector_b: np.ndarray
) -> float:

    magnitude_a = np.linalg.norm(vector_a)
    magnitude_b = np.linalg.norm(vector_b)

    if magnitude_a == 0 or magnitude_b == 0:
        raise ValueError("Vectors cannot have zero magnitude")

    dot = np.dot(vector_a, vector_b)

    return float(dot / (magnitude_a * magnitude_b))


def dot_product(
    vector_a: np.ndarray,
    vector_b: np.ndarray
) -> float:

    return float(np.dot(vector_a, vector_b))


def euclidean_distance(
    vector_a: np.ndarray,
    vector_b: np.ndarray
) -> float:

    return float(np.linalg.norm(vector_a - vector_b))