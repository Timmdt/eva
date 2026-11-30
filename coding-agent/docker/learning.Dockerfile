ARG BASE=coding-agent-worker:1.64.1
FROM ${BASE}
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends nodejs php-cli default-jdk-headless \
    && rm -rf /var/lib/apt/lists/*
USER 65532:65532
