set -eu
python -m pip install -r requirements.txt
npm --prefix frontend ci --include=dev --no-audit
VITE_DEMO=1 npm --prefix frontend run build
