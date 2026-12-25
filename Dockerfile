FROM python:3.12-slim-bookworm AS assets
WORKDIR /build
COPY src/glaslab/downloader.py src/glaslab/models.json ./
RUN python -m pip install --no-cache-dir certifi && python -c "from downloader import MANIFEST,ensure_model,Path; [ensure_model(name,Path('/opt/voices')) for name in sorted({e['path'].split('/')[0] for e in MANIFEST})]"

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 GLASLAB_CACHE_DIR=/opt/voices
WORKDIR /app
COPY cloud-requirements.txt ./
RUN python -m pip install --no-cache-dir -r cloud-requirements.txt
COPY pyproject.toml README.md ./
COPY src/ src/
RUN python -m pip install --no-cache-dir -c cloud-requirements.txt '.[server]' && python -m pip check
COPY --from=assets /opt/voices /opt/voices
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "glaslab.cloud"]
