set -euo pipefail
root="$(cd -- "$(dirname -- "$0")" && pwd -P)"
exec "${PYTHON:-python3}" -B "$root/evaluate.py" "$@"
