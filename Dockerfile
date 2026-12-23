# One image that runs the whole app: the API also serves the built frontend.
# docker-compose.yml does not use this file; it runs the two parts separately for development.
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 ENV=production
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist ./static
RUN useradd --create-home app
USER app
EXPOSE 10000
CMD ["sh", "start.sh"]
