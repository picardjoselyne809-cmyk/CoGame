FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY package*.json ./
RUN npm ci
COPY tsconfig.json vite.config.ts vite.legacy.config.ts index.html ./
COPY src ./src
RUN npm run build

FROM python:3.13-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 libatomic1 ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=frontend /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY co ./co
COPY model ./model
COPY examples ./examples
COPY fixtures ./fixtures
COPY web ./web
COPY hosted.py ./
COPY scripts/export_usage.py ./scripts/export_usage.py
COPY --from=frontend /build/dist ./dist
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 10000
CMD ["python", "hosted.py"]
