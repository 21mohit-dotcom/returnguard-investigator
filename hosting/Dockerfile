# One container for a public demo. See hosting/run.py. Build it from the repository's root:
#   docker build -f hosting/Dockerfile -t returnguard-investigator-demo .
FROM python:3.12-slim
RUN pip install --no-cache-dir "uv==0.11.*"
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
COPY scripts ./scripts
COPY hosting/run.py ./hosting/run.py
RUN uv sync --frozen --no-dev
RUN useradd --create-home --uid 1000 appuser
USER appuser
CMD ["python", "hosting/run.py"]
