#!/bin/zsh
set -eu
cd -- "${0:A:h}"
export PYTHONDONTWRITEBYTECODE=1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
  echo 'Для запуска нужен Python 3.10 или новее. Установите его с https://www.python.org/downloads/'
  read -r '?Нажмите Enter, чтобы закрыть окно. '
  exit 1
fi
exec python3 server.py --open
