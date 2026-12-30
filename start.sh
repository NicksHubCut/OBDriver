#!/usr/bin/env bash
# OBDriver starten: öffnet das Dashboard im Browser.
cd "$(dirname "$(readlink -f "$0")")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "python3 fehlt. Installieren mit: sudo apt install python3"
  read -r -p "Enter zum Schließen" _
  exit 1
fi
exec python3 -m obdriver "$@"
