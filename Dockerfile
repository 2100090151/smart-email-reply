FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./
COPY --from=web /web/dist /app/frontend/dist
RUN useradd -m app && mkdir /app/data && chown app /app/data
USER app
EXPOSE 8000
# One process: it also runs the mailbox worker. See docs/SYSTEM_DESIGN.md before adding more.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
