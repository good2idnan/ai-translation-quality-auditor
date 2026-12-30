FROM node:24.12.0-bookworm-slim AS ui
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY README.md pyproject.toml constraints.txt LICENSE ./
COPY backend/ backend/
RUN pip install --no-cache-dir -c constraints.txt -e . && useradd -m -u 10001 auditor && mkdir data && chown auditor data
COPY --from=ui /build/dist frontend/dist
COPY examples/sample.csv examples/sample.xlsx examples/synthetic-labels.json examples/
USER auditor
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=8s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"
CMD ["python","-m","uvicorn","transaudit.api:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"]
