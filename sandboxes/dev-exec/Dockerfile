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
      bandit==1.9.4 semgrep==1.190.0

# Ship the Semgrep rules inside the image at BUILD time.
# `semgrep scan --config=auto` resolves rulesets over the network on every run, which
# cannot work in a `--network none` container: the SAST check would hang until its
# timeout and the gate would be permanently red (or, worse, skipped). Baking the rules
# makes the scan hermetic and pins them to the image the gate was tested against.
# The path must match studio_evals.checks.SEMGREP_OFFLINE_CONFIG exactly -- a directory
# of rule files, which is the form `--config` accepts for local rulesets.
COPY semgrep-rules/ /opt/semgrep/rules/
# Normalise modes. The copy preserves the build-context modes, and a checkout made
# under a restrictive umask produces 0600 rules that root can read and the sandbox user
# (uid 10001) cannot -- which fails as a PermissionError that looks like a bad ruleset.
# Reading these is the whole point, so make them readable for every user explicitly.
RUN chmod -R a+rX /opt/semgrep/rules
# Fail the build loudly if the offline config cannot parse, instead of shipping an
# image whose SAST check dies at gate time.
# Validate that the rules parse and a scan runs end to end.
# HOME must be writable: semgrep creates ``$HOME/.semgrep`` on each run and dies with
# PermissionError when HOME is root's unwritable home. DockerRunner always exports
# HOME=/tmp, so the check uses the same value the real gate will.
# The scan runs as root here because this image cannot switch users at build time
# (no PAM for ``su``, and ``setpriv`` is denied in the build sandbox). Root would mask a
# permissions bug, so the readable-by-everyone requirement is asserted separately below.
RUN printf 'x = 1\n' > /tmp/probe.py && \
    HOME=/tmp semgrep scan --config=/opt/semgrep/rules --metrics=off \
      --disable-version-check --error /tmp/probe.py >/dev/null 2>&1 || \
    { echo "offline semgrep rules failed to load from /opt/semgrep/rules"; exit 1; }
# The sandbox user (uid 10001) must be able to read the rules; ``a+rX`` above grants
# that, and this fails the build if a later change takes it away. A checkout made under
# a restrictive umask otherwise ships 0600 rules that only root can read.
# Written as "fail when the list of unreadable files is non-empty" so the polarity is
# readable at a glance: an inverted guard here is exactly the bug it is meant to catch.
RUN if [ -n "$(find /opt/semgrep/rules -type f ! -perm -o=r)" ]; then \
      echo "offline semgrep rules are not readable by the sandbox user"; \
      find /opt/semgrep/rules -type f ! -perm -o=r; \
      exit 1; \
    fi

# Node.js 22 for TS repos.
RUN curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g typescript@7.1.2 vitest@5.1.2

# gitleaks (pinned release archive verified by SHA-256)
RUN set -eux; \
    for attempt in 1 2 3; do \
      curl -fsSL --http1.1 --retry 5 --retry-all-errors -o /tmp/gitleaks.tar.gz \
        https://github.com/gitleaks/gitleaks/releases/download/v8.23.1/gitleaks_8.23.1_linux_x64.tar.gz; \
      echo "6fac0fe2602d8aeaf5135b7a957bbac27984b1ad14def0574be0e115e3d73252  /tmp/gitleaks.tar.gz" \
        | sha256sum -c -; \
      if tar -tzf /tmp/gitleaks.tar.gz >/dev/null; then \
        tar -xzf /tmp/gitleaks.tar.gz -C /usr/local/bin gitleaks; \
        rm -f /tmp/gitleaks.tar.gz; \
        break; \
      fi; \
      rm -f /tmp/gitleaks.tar.gz; \
      test "$attempt" -lt 3; \
    done

# Non-root execution user.
RUN groupadd -g 10001 studio && useradd -u 10001 -g 10001 -m -s /bin/bash studio
USER 10001:10001
WORKDIR /work

ENTRYPOINT ["/bin/bash"]
