FROM python:3.13-slim@sha256:bb2988715db2cf7ace7b53f38f3cffbef7c7046a656bee66245eb0ed386e2e81
WORKDIR /app
COPY pyproject.toml /app/
COPY observatory /app/observatory
RUN pip install --no-cache-dir ".[embeddings]"
USER 65532:65532
EXPOSE 8080
CMD ["python", "-m", "observatory.server"]
