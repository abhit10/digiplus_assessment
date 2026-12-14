set -eu
export CELLWATCH_DEMO=1
python -m cellwatch.demo
exec python -m uvicorn cellwatch.api:app --host 0.0.0.0 --port "${PORT:-10000}" --no-server-header
