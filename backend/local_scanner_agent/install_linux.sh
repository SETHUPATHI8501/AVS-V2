#!/usr/bin/env bash
set -euo pipefail

agent_directory="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" || {
  printf 'Python 3.10 or newer is required.\n' >&2
  exit 1
}
python3 -m venv "$agent_directory/.venv"
"$agent_directory/.venv/bin/python" -m pip install -r "$agent_directory/requirements.txt"

printf 'Local scanner installed for the current user.\n'
printf 'Start it with: bash "%s/start_linux.sh"\n' "$agent_directory"
