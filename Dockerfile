FROM node:22-alpine AS admin
WORKDIR /admin
COPY admin/package*.json ./
RUN npm ci
COPY admin/ .
RUN npm run build

FROM node:22-alpine AS widget
WORKDIR /widget
COPY widget/package*.json ./
RUN npm ci
COPY widget/ .
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev && useradd -u 10001 -m tandoor && mkdir -p static/menu && chown tandoor:tandoor static/menu
COPY alembic.ini ./
COPY alembic alembic
COPY app app
COPY scripts scripts
COPY data/*.docx data/Urban_Tandoor_Complete_Menu_Catalog.xlsx data/
COPY widget/demo widget/demo
COPY --from=widget /widget/dist widget/dist
COPY --from=admin /admin/dist admin/dist
RUN chmod -R a+rX app scripts alembic data widget admin && chmod a+r alembic.ini
LABEL com.kanwalkumar.project=tandoor
USER tandoor
HEALTHCHECK --interval=10s --timeout=4s --start-period=30s --retries=4 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--workers","1","--proxy-headers","--forwarded-allow-ips=*"]
