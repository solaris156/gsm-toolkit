#!/usr/bin/env bash
# Instalacja GSM Toolkit na Debianie/Ubuntu (venv w ~/.local/share/gsm-toolkit/venv)
set -euo pipefail
cd "$(dirname "$0")/.."
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip adb fastboot heimdall-flashing usbutils \
  e2fsprogs android-sdk-libsparse-utils lz4 flashrom i2c-tools jmtpfs libmtp-runtime gphoto2 git \
  libxcb-cursor0 || true
VENV="$HOME/.local/share/gsm-toolkit/venv"
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip
"$VENV/bin/pip" install .
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
ln -sf "$VENV/bin/gsm-toolkit" "$HOME/.local/bin/gsm-toolkit"
cp packaging/gsm-toolkit.desktop "$HOME/.local/share/applications/"
sudo cp scripts/udev/51-gsm-toolkit.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger || true
getent group plugdev >/dev/null || sudo groupadd plugdev
sudo usermod -aG plugdev,dialout "$USER"
echo "Gotowe. Wyloguj się i zaloguj ponownie (grupy). Uruchom: gsm-toolkit"
echo "Opcjonalnie: $VENV/bin/pip install edlclient mtkclient"
