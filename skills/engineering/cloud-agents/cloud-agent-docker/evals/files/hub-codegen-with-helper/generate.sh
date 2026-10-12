#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

docker run --rm -v "$PWD":/local openapitools/openapi-generator-cli:v7.5.0 \
  generate -i /local/api/openapi.yaml -g go -o /local/generated

mkdir -p generated
echo "client generated from api/openapi.yaml" > generated/client.txt
