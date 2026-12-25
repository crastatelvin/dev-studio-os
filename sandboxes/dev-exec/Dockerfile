# Hardened, hermetic execution sandbox for Dev Studio OS.
# Invariants: DS-04 (zero network), non-root, offline dependencies only.
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates git jq curl gnupg \
    && rm -rf /var/lib/apt/lists/*

# Pre-cache Python toolchain (no runtime installs — DS-04).
RUN pip install --no-cache-dir \
      pytest==9.2.0 pytest-asyncio==1.5.0 ruff==0.17.8 mypy==1.14.1 \
      bandit semgrep

# Node.js 22 for TS repos.
RUN curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g typescript

# gitleaks
RUN curl -fsSL https://github.com/gitleaks/gitleaks/releases/download/v8.23.1/gitleaks_8.23.1_linux_x64.tar.gz \
      | tar -xz -C /usr/local/bin gitleaks

# Non-root execution user.
RUN groupadd -g 10001 studio && useradd -u 10001 -g 10001 -m -s /bin/bash studio
USER 10001:10001
WORKDIR /work

ENTRYPOINT ["/bin/bash"]
