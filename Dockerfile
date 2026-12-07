FROM node:24.23.0-bookworm-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci --ignore-scripts
COPY frontend/ ./
RUN npm run build

FROM python:3.12.16-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STATIC_DIR=/app/static MOBILE_STATIC_DIR=/app/mobile-web
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home soulplex && mkdir /data && chown soulplex:soulplex /data
COPY --chown=soulplex:soulplex backend/app ./app
COPY --from=web --chown=soulplex:soulplex /web/dist ./static
# the phone web app, built in soulplex-mobile with: npm run build:web
COPY --chown=soulplex:soulplex mobile-web ./mobile-web
USER soulplex
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
