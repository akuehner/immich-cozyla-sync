FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir '.[monitor]'
# State (sync records, cached IoT certificate) lives in a volume
ENV STATE_DIR=/state
VOLUME /state
ENTRYPOINT ["immich-cozyla-sync"]
CMD ["run"]
