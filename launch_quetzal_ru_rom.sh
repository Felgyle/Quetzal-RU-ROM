#!/usr/bin/env bash
set -euo pipefail

MGBA="/home/felgyle/Рабочий стол/mGBA-0.11.0-appimage-x64.appimage"
ROM="/home/felgyle/Рабочий стол/Quetzal-RU-ROM/Pokemon_Quetzal_RU.gba"

chmod +x "$MGBA"
exec "$MGBA" "$ROM"
