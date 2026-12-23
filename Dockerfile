FROM python:3.12-slim
WORKDIR /srv
ENV DATA_DIR=/data
COPY requirements.txt .
RUN --mount=type=secret,id=build_ca,target=/etc/ssl/certs/ca-certificates.crt PIP_CERT=/etc/ssl/certs/ca-certificates.crt pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY vector ./vector
COPY scripts/__init__.py scripts/review_venues.py scripts/migrate_sqlite.py scripts/check_model.py ./scripts/
COPY data ./data
RUN chmod -R a+rX app vector data scripts && groupadd --gid 10001 vector && useradd --no-create-home --uid 10001 --gid vector vector && mkdir -p /data && chown vector:vector /data
USER vector
VOLUME ["/data"]
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\""]
