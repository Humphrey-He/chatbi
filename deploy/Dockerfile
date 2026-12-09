FROM python:3.12-slim

ARG PIP_INDEX_URL=https://pypi.org/simple

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATABASE_URL=sqlite:////app/instance/chatbi_demo.sqlite3 \
    ALLOW_SYNTHETIC_SEED=true \
    PIP_INDEX_URL=${PIP_INDEX_URL} \
    LLM_BASE_URL= \
    LLM_API_KEY= \
    LLM_MODEL=

WORKDIR /app

COPY pyproject.toml README.md ./
COPY app ./app
COPY data ./data
COPY portfolio ./portfolio

RUN pip install --no-cache-dir .

RUN useradd --system --uid 10001 --no-create-home chatbi \
    && mkdir -p /app/instance \
    && chown 10001:10001 /app/instance

USER 10001:10001

EXPOSE 8000

CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000"]
