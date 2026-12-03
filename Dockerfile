# One image for both interfaces (Streamlit and FastAPI); secrets come from .env at runtime.
FROM python:3.13-slim-bookworm
# Pin uv: pyproject.toml requires uv >= 0.13.5, and the floating uv+python tags were older.
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    HF_HOME=/app/.hf-cache \
    PATH="/app/.venv/bin:$PATH"

# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock .python-version README.md ./
RUN uv sync --locked --no-dev --no-install-project

COPY src ./src
COPY app.py ./
COPY assets/polaris-logo.svg assets/polaris-avatar.svg assets/polaris-talking.svg ./assets/
COPY pages ./pages
COPY data/raw ./data/raw
COPY data/evaluation ./data/evaluation
RUN uv sync --locked --no-dev \
    && python -m company_assistant.database \
    # Bake the embedding model into the image, so the container needs no download at start.
    && python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"

EXPOSE 8501 8000
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501"]
