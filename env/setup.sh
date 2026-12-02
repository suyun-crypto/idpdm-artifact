#!/usr/bin/env bash
# 세션마다 한 번 실행: 실행 환경을 세션 홈에 다시 만든다 (약 1~2분).
#   bash $HOME/mnt/01.idpdm_1114/env/setup.sh
# 이후 각 명령 앞에:  . $HOME/venv/bin/activate
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export UV_LINK_MODE=copy
uv python install 3.12
[ -d "$HOME/venv" ] || uv venv --python 3.12 "$HOME/venv"
. "$HOME/venv/bin/activate"
uv pip install -r "$HERE/requirements.txt"
python -c "import duckdb,pandas,numpy,ortools,z3;print('env ok', duckdb.__version__, pandas.__version__, numpy.__version__)"
