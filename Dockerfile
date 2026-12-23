FROM python:3.12-slim
WORKDIR /srv
ENV DATA_DIR=/data
COPY requirements.txt .
RUN --mount=type=secret,id=build_ca,target=/etc/ssl/certs/ca-certificates.crt PIP_CERT=/etc/ssl/certs/ca-certificates.crt pip install --no-cache-dir -r requirements.txt
RUN --mount=type=bind,source=app,target=/src/app \
    --mount=type=bind,source=vector,target=/src/vector \
    --mount=type=bind,source=data,target=/src/data \
    --mount=type=bind,source=scripts,target=/src/scripts \
    cp -R /src/app /src/vector /src/data . && mkdir scripts && \
    (cd /src/scripts && cp __init__.py review_venues.py migrate_sqlite.py check_model.py notify_launch.py /srv/scripts/) && \
    chmod -R a+rX app vector data scripts && \
    groupadd --gid 10001 vector && useradd --no-create-home --uid 10001 --gid vector vector && \
    mkdir -p /data && chown vector:vector /data
USER vector
VOLUME ["/data"]
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\""]
