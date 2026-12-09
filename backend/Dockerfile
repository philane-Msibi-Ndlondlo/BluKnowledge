FROM python:3.12-slim-bookworm AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    VIRTUAL_ENV=/opt/venv

RUN python -m venv "$VIRTUAL_ENV"
ENV PATH="$VIRTUAL_ENV/bin:$PATH"

WORKDIR /build
COPY requirements.txt ./requirements.txt
RUN pip install --upgrade pip setuptools wheel \
    && pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 \
    && pip install -r requirements.txt \
    && pip install --force-reinstall --no-deps typing-extensions==4.16.0 \
    && pip check \
    && python -c "from typing_extensions import dataclass_transform; import sqlalchemy, torch"
# The CPU wheel index can satisfy torch with an obsolete typing-extensions
# build before the main resolver runs. Force the runtime-compatible wheel and
# validate key imports so a truncated dependency layer cannot be exported.
COPY requirements-runtime.txt ./requirements-runtime.txt
RUN pip install -r requirements-runtime.txt \
    && pip install --force-reinstall --no-deps --index-url https://download.pytorch.org/whl/cpu torchvision==0.29.2+cpu \
    && pip check \
    && python -c "from langchain_text_splitters import RecursiveCharacterTextSplitter; from sentence_transformers import SentenceTransformer; import torchvision"


FROM builder AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    HF_HOME=/app/.cache/huggingface \
    SENTENCE_TRANSFORMERS_HOME=/app/.cache/sentence-transformers

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 tesseract-ocr \
    && rm -rf /var/lib/apt/lists/* \
    && addgroup --system bluknowledge \
    && adduser --system --ingroup bluknowledge --home /app bluknowledge

WORKDIR /app
COPY --chown=bluknowledge:bluknowledge . .
RUN mkdir -p /app/.cache/huggingface /app/.cache/sentence-transformers /app/data/private-objects \
    && chown -R bluknowledge:bluknowledge /app

USER bluknowledge

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health/live', timeout=3)"

CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
