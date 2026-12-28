#!/usr/bin/env bash
set -euo pipefail

PACKAGES=(
  acl
  cron
  ffmpeg
  libreoffice
  p7zip-full
  python3
  python3-venv
  tesseract-ocr
  tesseract-ocr-eng
  tesseract-ocr-swe
  util-linux
)

echo "Updating apt package index..."
sudo apt-get update

echo "Installing host dependencies..."
sudo apt-get install -y "${PACKAGES[@]}"

echo
echo "Installed versions:"
ffmpeg -version | sed -n '1,2p'
echo
echo "== libreoffice =="
libreoffice --version
echo
echo "== 7z =="
7z i | sed -n '1,2p'
echo
echo "== tesseract =="
tesseract --version | sed -n '1,2p'

echo "Done."
