#!/usr/bin/env bash
set -euo pipefail

agent_directory="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
backend_directory="$(dirname "$agent_directory")"
python="$agent_directory/.venv/bin/python"

if [[ ! -x "$python" ]]; then
  printf 'Run install_linux.sh before starting the local scanner.\n' >&2
  exit 1
fi

cd "$backend_directory"
exec "$python" -m local_scanner_agent.main
