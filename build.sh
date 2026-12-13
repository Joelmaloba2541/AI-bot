#!/usr/bin/env bash
# Render build script: install Python deps, build the React app, collect static files.
set -euo pipefail

echo "==> Installing Python dependencies"
python -m pip install --upgrade pip
pip install -r backend/requirements.txt

echo "==> Building the React frontend"
# Render's Python environment may or may not include Node. If it doesn't (or the
# version is too old for Vite), download a self-contained Node build.
NODE_VERSION="${NODE_VERSION:-22.12.0}"
NODE_MAJOR="$(node -p "process.versions.node.split('.')[0]" 2>/dev/null || echo 0)"
if [ "${NODE_MAJOR}" -lt 22 ]; then
  echo "Node.js >= 22 not found (found major: ${NODE_MAJOR}); downloading v${NODE_VERSION}"
  curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-x64.tar.gz" -o /tmp/node.tar.gz
  mkdir -p /tmp/node
  tar -xzf /tmp/node.tar.gz -C /tmp/node --strip-components=1
  export PATH="/tmp/node/bin:${PATH}"
fi
echo "Using node $(node --version) / npm $(npm --version)"

cd frontend
if [ -f package-lock.json ]; then
  npm ci --no-audit --no-fund
else
  npm install --no-audit --no-fund
fi
npm run build
cd ..

echo "==> Collecting Django static files"
python backend/manage.py collectstatic --noinput

echo "==> Build complete"
