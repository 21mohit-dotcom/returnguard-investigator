FROM python:3.12-slim
RUN pip install --no-cache-dir "uv==0.11.*"
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app
# Dependencies first, so that changing the code does not reinstall them.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
RUN uv sync --frozen --no-dev
RUN useradd --create-home --uid 1000 appuser
USER appuser
CMD ["uvicorn", "investigator.api:app", "--host", "0.0.0.0", "--port", "8000"]
