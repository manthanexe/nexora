#!/usr/bin/env bash
set -euo pipefail

# Safe, parameterised remote Docker deployment script for EC2 and VirtualBox Ubuntu targets.
# Usage:
#   remote-deploy.sh <container_name> <image_tag> <host_port> <deploy_env> <deploy_target> <archive_path>

if [[ $# -ne 6 ]]; then
  echo "Usage: $0 <container_name> <image_tag> <host_port> <deploy_env> <deploy_target> <archive_path>" >&2
  exit 2
fi

CONTAINER_NAME="$1"
IMAGE_TAG="$2"
HOST_PORT="$3"
DEPLOY_ENV="$4"
DEPLOY_TARGET="$5"
ARCHIVE_PATH="$6"

if [[ ! "$CONTAINER_NAME" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{1,63}$ ]]; then
  echo "Invalid container name." >&2
  exit 2
fi

if [[ ! "$IMAGE_TAG" =~ ^[a-z0-9][a-z0-9._:/-]{1,127}$ ]] || [[ "$IMAGE_TAG" == "latest" ]] || [[ "$IMAGE_TAG" == *":latest" ]]; then
  echo "Invalid or non-deterministic image tag." >&2
  exit 2
fi

if [[ ! "$HOST_PORT" =~ ^[0-9]+$ ]] || (( HOST_PORT < 1 || HOST_PORT > 65535 )); then
  echo "Invalid host port." >&2
  exit 2
fi

if [[ ! "$DEPLOY_ENV" =~ ^[a-zA-Z0-9_-]{1,32}$ ]]; then
  echo "Invalid deploy_env." >&2
  exit 2
fi

if [[ ! "$DEPLOY_TARGET" =~ ^[a-zA-Z0-9_-]{1,32}$ ]]; then
  echo "Invalid deploy_target." >&2
  exit 2
fi

if [[ "$ARCHIVE_PATH" != /tmp/* ]] || [[ "$ARCHIVE_PATH" == *".."* ]] || [[ ! -f "$ARCHIVE_PATH" ]]; then
  echo "Archive path must be an existing file under /tmp/." >&2
  exit 2
fi

cleanup() {
  rm -f -- "$ARCHIVE_PATH"
}
trap cleanup EXIT

echo "Loading Docker image from $ARCHIVE_PATH..."
if [[ "$ARCHIVE_PATH" == *.gz ]]; then
  gunzip -c -- "$ARCHIVE_PATH" | docker load
else
  docker load -i "$ARCHIVE_PATH"
fi

for legacy_name in "$CONTAINER_NAME" "bridgeops-sample-app"; do
  if docker ps -a --format '{{.Names}}' | grep -Fxq "$legacy_name"; then
    echo "Stopping and removing previous container $legacy_name..."
    docker rm -f "$legacy_name"
  fi
done

echo "Starting container $CONTAINER_NAME on port ${HOST_PORT}:8000 with tag $IMAGE_TAG..."
docker run -d \
  --name "$CONTAINER_NAME" \
  --restart unless-stopped \
  -p "${HOST_PORT}:8000" \
  -e "APP_VERSION=${IMAGE_TAG}" \
  -e "DEPLOY_ENV=${DEPLOY_ENV}" \
  -e "DEPLOY_TARGET=${DEPLOY_TARGET}" \
  "$IMAGE_TAG"

echo "Waiting for local health endpoint http://127.0.0.1:${HOST_PORT}/health..."
for attempt in $(seq 1 15); do
  if curl -fsS --max-time 3 "http://127.0.0.1:${HOST_PORT}/health" | grep -q '"ok"'; then
    echo "Health check passed on attempt $attempt."
    exit 0
  fi
  sleep 2
done

echo "Container health check failed after 15 attempts." >&2
docker logs --tail 30 "$CONTAINER_NAME" >&2 || true
exit 1
