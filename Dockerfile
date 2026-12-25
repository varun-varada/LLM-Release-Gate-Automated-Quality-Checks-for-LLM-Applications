FROM node:22-alpine AS frontend
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
RUN npm run build

FROM python:3.12-slim AS base
WORKDIR /app
COPY pyproject.toml README.md ./
COPY release_gate ./release_gate
COPY datasets ./datasets
COPY baselines ./baselines
COPY calibration ./calibration
COPY gate.yaml ./

FROM base AS backend-test
COPY .github ./.github
COPY tests ./tests
RUN pip install --no-cache-dir '.[dev,history]'
CMD ["sh", "-c", "ruff check . && mypy release_gate && pytest -q -p no:cacheprovider"]

FROM base AS runtime
RUN pip install --no-cache-dir '.[history]'
COPY --from=frontend /ui/dist /app/frontend/dist
USER nobody
CMD ["uvicorn", "release_gate.history:create_app", "--factory", "--host", "0.0.0.0", "--port", "8092"]
