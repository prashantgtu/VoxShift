#!/usr/bin/env bash
set -e

echo "============================================"
echo " VoxShift Video - Installer (macOS/Linux)"
echo "============================================"
echo

if ! command -v python3 &> /dev/null; then
    echo "python3 was not found. Please install Python 3.10+ first."
    exit 1
fi

echo "Installing required packages..."
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt

echo
echo "============================================"
echo " Install complete!"
echo " Run: python3 main.py"
echo "============================================"
