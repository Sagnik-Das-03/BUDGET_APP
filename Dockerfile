# Multi-stage build: compile the React/Vite frontend, then serve it from the
# same FastAPI process that serves the API - matches how run.bat works locally
# (one process, one port), just containerized. The last stage, `backend`, is
# what `docker build .` and docker-compose.yml make; `dev` is the development
# copy (docker-compose.dev.yml).

FROM node:20-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# The development copy (scripts/docker_dev.py): the backend and the Vite page
# server in one container. The code folders are mounted over the copies made
# here, so what you save shows at once.
FROM python:3.13-slim AS dev
COPY --from=node:20-slim /usr/local/bin/node /usr/local/bin/node
COPY --from=node:20-slim /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx
WORKDIR /app/backend
COPY backend/requirements.txt backend/requirements-nodeps.txt ./
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir --no-deps -r requirements-nodeps.txt
COPY backend/ ./
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
WORKDIR /app/backend
EXPOSE 8000 5173
CMD ["python", "-m", "scripts.dev_container"]

FROM python:3.13-slim AS backend
WORKDIR /app/backend

COPY backend/requirements.txt backend/requirements-nodeps.txt ./
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir --no-deps -r requirements-nodeps.txt

COPY backend/ ./
# main.py resolves the frontend build three directories up from itself
# (backend/app/main.py -> backend/app -> backend -> /app), so it must land at
# /app/frontend/dist to match what FRONTEND_DIST computes at runtime.
COPY --from=frontend-build /app/frontend/dist /app/frontend/dist

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
