#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

version="$(cat VERSION)"
revision="$(git rev-parse HEAD)"
build_date="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
image="${TEST_IMAGE:-xelavie-burner:local-test}"

python3 -m compileall -q app scripts tests
python3 -m unittest discover -s tests -v
node --check app/static/app.js
python3 -c "import xml.etree.ElementTree as ET; ET.parse('unraid/my-xelavie-burner.xml')"

docker build --target test \
  --build-arg "VERSION=$version" \
  --build-arg "BUILD_DATE=$build_date" \
  --build-arg "VCS_REF=$revision" \
  --tag "$image-tests" .
docker build --target runtime \
  --build-arg "VERSION=$version" \
  --build-arg "BUILD_DATE=$build_date" \
  --build-arg "VCS_REF=$revision" \
  --tag "$image" .
docker run --rm --network none \
  --entrypoint python "$image" /opt/burner/scripts/container_smoke.py
