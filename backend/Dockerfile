FROM ghcr.io/astral-sh/uv:0.14.0 AS tools
FROM python:3.13-slim
COPY --from=tools /uv /usr/local/bin/
WORKDIR /srv/backend
COPY uv.lock pyproject.toml ./
RUN uv sync --frozen --no-dev --no-install-project && useradd --create-home civic
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./
ENV PATH="/srv/backend/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER civic
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--no-access-log"]
