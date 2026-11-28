# Clinical Rules Engine runtime image (ECS Fargate scheduled task / AWS Batch / local).
# Licensed value sets are NOT baked in: mount them or sync from S3 at start (see docs/ARCHITECTURE.md).
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# RDS CA bundle for TLS to the read replica
ADD https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem /etc/ssl/certs/rds-global-bundle.pem
ENV CRE_DB_SSL_CA=/etc/ssl/certs/rds-global-bundle.pem

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install ".[replica,claude]"

COPY rules ./rules
COPY profiles ./profiles
COPY sql ./sql
COPY valuesets/domo ./valuesets/domo

RUN useradd --create-home --uid 10001 cre && mkdir -p /app/runs /app/valuesets/generated && chown -R cre /app
USER cre

ENTRYPOINT ["cre"]
CMD ["--help"]
