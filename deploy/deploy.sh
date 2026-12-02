#!/usr/bin/env bash
# Puts the current project on the server (run in Git Bash from the project folder):
#   BEACON_HOST=root@<server address> deploy/deploy.sh
# Builds the website, uploads the files that git tracks (as they are on disk now) plus frontend/dist,
# then runs deploy/install.sh on the server. Secrets are not uploaded here: backend/.env is copied once by hand.
set -euo pipefail
host="${BEACON_HOST:?set BEACON_HOST, for example root@203.0.113.10}"
ssh_opts=(-i "${BEACON_SSH_KEY:-$HOME/.ssh/id_ed25519}" -o StrictHostKeyChecking=accept-new)

cd "$(dirname "$0")/.."
echo "1/3 building the website"
(cd frontend && npm run build >/dev/null)

echo "2/3 uploading"
archive="$(mktemp)"
git ls-files -z | tar --null -T - -czf "$archive" frontend/dist
scp -q "${ssh_opts[@]}" "$archive" "$host:/tmp/daily-beacon.tar.gz"
rm -f "$archive"

echo "3/3 installing on the server"
ssh "${ssh_opts[@]}" "$host" 'set -e
    mkdir -p /opt/daily-beacon && rm -rf /opt/daily-beacon/frontend/dist
    tar -xzf /tmp/daily-beacon.tar.gz -C /opt/daily-beacon && rm /tmp/daily-beacon.tar.gz
    bash /opt/daily-beacon/deploy/install.sh'
