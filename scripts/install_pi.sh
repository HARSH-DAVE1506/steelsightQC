#!/usr/bin/env bash
# Raspberry Pi 5, 64-bit Raspberry Pi OS. Run from the project folder. Needs internet ONCE, for setup only.
set -euo pipefail
cd "$(dirname "$0")/.."
[ "$(uname -m)" = "aarch64" ] || { echo "This needs 64-bit (aarch64) Raspberry Pi OS"; exit 1; }
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip python3-picamera2 libgl1
python3 -m venv --system-site-packages .venv        # system packages give access to picamera2
. .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
if [ "${1:-}" != "--no-training" ]; then pip install -r requirements-train.txt; fi
echo "Done. Start with: .venv/bin/python run.py   then open http://127.0.0.1:8000"
