# The steward's image: two users, so every agent session, check and review runs as `agent` and never sees the
# steward's tokens. Build it from this repository with the packages your repository's checks need, for example:
#   docker build --file deploy/Dockerfile --build-arg PRODUCT_PACKAGES="ffmpeg openjdk-21-jre-headless" .
FROM node:22.23.5-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS node

# the owner's console: an A2UI page that the steward serves from its package
FROM node AS console
WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY web/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.0@sha256:cdc6093146eb3ff6a40107b38f008b789e050e77ad87865e381d9917da55a168 AS uv

FROM python:3.12-slim@sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704
ARG PRODUCT_PACKAGES
ENV PYTHONUNBUFFERED=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
RUN test -n "${PRODUCT_PACKAGES+set}" || { echo "pass --build-arg PRODUCT_PACKAGES, empty when none"; exit 1; } \
    && apt-get update \
    && apt-get install --yes --no-install-recommends git ca-certificates curl openssh-client procps sudo unzip ${PRODUCT_PACKAGES} \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home maintainer \
    && useradd --uid 10002 --create-home agent
COPY --from=uv /uv /uvx /bin/
COPY --from=ghcr.io/gitleaks/gitleaks:v8.30.1 /usr/bin/gitleaks /usr/local/bin/
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && npm install --global --no-fund --no-audit @openai/codex@0.172.0
WORKDIR /app
COPY . /src
COPY --from=console /build/src/repo_steward/console/static /src/src/repo_steward/console/static
RUN uv venv /app/.venv \
    && uv pip install --python /app/.venv /src \
    && install --mode=0440 /src/deploy/sandbox/sudoers /etc/sudoers.d/steward \
    && visudo --check --file=/etc/sudoers.d/steward \
    && install --mode=0755 /src/deploy/sandbox/claude-as-agent /src/deploy/sandbox/codex-as-agent /usr/local/bin/ \
    && rm -rf /src
ENV UV_CACHE_DIR=/workspace/agent/cache/uv UV_LOCK_TIMEOUT=3000 npm_config_cache=/workspace/agent/cache/npm \
    PATH="/app/.venv/bin:${PATH}"
USER maintainer
# the console and the producer API; a reverse proxy terminates TLS on the console's vhost
EXPOSE 8000
CMD ["repo-steward", "inbox"]
