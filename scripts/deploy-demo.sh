#!/usr/bin/env bash
# Sends a committed revision to the demo host, builds the images there and restarts the stack.
#
#   scripts/deploy-demo.sh deploy@host demo.example.com [revision]
#
# The code travels with `git archive` over SSH, so the host needs no access to the repository.
# The data volume is kept. Uncommitted changes are not deployed.
# Settings that must not be in the repository, such as the language model's key, are read
# from ~/faultgraph.env on the host, if that file exists.
set -euo pipefail

if [ "$#" -lt 2 ]; then
  echo "usage: $0 user@host domain [revision]" >&2
  exit 2
fi

target="$1"
domain="$2"
revision="${3:-HEAD}"
commit="$(git rev-parse --short "$revision")"
compose="docker compose -f deploy/compose.demo.yml --env-file deploy/.env"

echo "Deploying $commit to $target as https://$domain"

ssh "$target" 'rm -rf ~/faultgraph.next && mkdir -p ~/faultgraph.next'
git archive "$revision" | ssh "$target" 'tar -x -C ~/faultgraph.next'
ssh "$target" "set -e
  cd ~/faultgraph.next
  printf 'FAULTGRAPH_DOMAIN=%s\n' '$domain' > deploy/.env
  [ -f ~/faultgraph.env ] && cat ~/faultgraph.env >> deploy/.env
  chmod 600 deploy/.env
  echo '$commit' > .deployed-commit
  $compose build
  cd ~
  rm -rf faultgraph.previous
  [ -d faultgraph ] && mv faultgraph faultgraph.previous
  mv faultgraph.next faultgraph
  cd faultgraph
  # Recreated, not just restarted: the proxy mounts a file from the directory just replaced.
  $compose up -d --wait --force-recreate
  $compose ps --format '{{.Service}} {{.Status}}'
  docker image prune -f >/dev/null"

for attempt in $(seq 1 12); do
  if curl -fsS --max-time 10 "https://$domain/api/v1/health/ready"; then
    echo
    echo "Deployed $commit"
    exit 0
  fi
  sleep 5
done

echo "The stack started but https://$domain/api/v1/health/ready did not answer." >&2
exit 1
