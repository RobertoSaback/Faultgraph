#!/usr/bin/env bash
# Downloads a pinned Terraform into .tools/ (not committed) and verifies its checksum.
# Nothing is installed outside the repository.
set -euo pipefail

VERSION="1.17.3"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p "$ROOT/.tools"
cd "$ROOT/.tools"

ARCHIVE="terraform_${VERSION}_linux_amd64.zip"
BASE="https://releases.hashicorp.com/terraform/${VERSION}"
curl -sSLO "$BASE/$ARCHIVE"
curl -sSL "$BASE/terraform_${VERSION}_SHA256SUMS" | grep "$ARCHIVE" | sha256sum -c -
unzip -oq "$ARCHIVE" terraform
rm "$ARCHIVE"
./terraform version | head -1
