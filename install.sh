#!/usr/bin/env bash
# Einmalige Einrichtung (optional): Rechte für das USB-Kabel, Startmenü-Eintrag, Desktop-Symbol.
# Aufruf:  ./install.sh            Einrichten
#          ./install.sh --remove   Startmenü-Eintrag und udev-Regel wieder entfernen
set -u
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
APPS="$HOME/.local/share/applications"
RULE=/etc/udev/rules.d/99-obdriver.rules
ask() { read -r -p "$1 [J/n] " a; [[ -z "$a" || "$a" =~ ^[JjYy] ]]; }

if [[ "${1:-}" == "--remove" ]]; then
  rm -f "$APPS/obdriver.desktop"
  DESK="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
  rm -f "$DESK/obdriver.desktop"
  [[ -f "$RULE" ]] && sudo rm -f "$RULE" && sudo udevadm control --reload-rules
  echo "Entfernt. Der Programmordner und ./data (deine Aufnahmen) bleiben erhalten."
  exit 0
fi

echo "== OBDriver einrichten =="
if ! command -v python3 >/dev/null; then
  echo "python3 fehlt -> sudo apt install python3"; exit 1
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' || { echo "Python 3.8 oder neuer nötig."; exit 1; }
echo "✓ $(python3 --version)"

# 1) Zugriff auf /dev/ttyUSB* (Gruppe dialout)
if id -nG "$USER" | grep -qw dialout; then
  echo "✓ Benutzer ist in der Gruppe 'dialout'"
else
  echo "Für den Zugriff auf das USB-Kabel muss dein Benutzer in die Gruppe 'dialout'."
  if ask "Jetzt hinzufügen (sudo)?"; then
    sudo usermod -aG dialout "$USER" && echo "✓ hinzugefügt – bitte einmal ab- und wieder anmelden (oder neu starten)."
  fi
fi

# 2) ModemManager vom Diagnosekabel fernhalten (stört sonst die K-Line)
if [[ ! -f "$RULE" ]]; then
  if ask "udev-Regel anlegen, damit ModemManager das Diagnosekabel in Ruhe lässt (sudo)?"; then
    sudo tee "$RULE" >/dev/null <<'R'
# OBDriver: Diagnosekabel nicht von ModemManager prüfen lassen
ATTRS{idVendor}=="0403", ATTRS{idProduct}=="6001", ENV{ID_MM_DEVICE_IGNORE}="1", MODE="0660", GROUP="dialout"
ATTRS{idVendor}=="0403", ATTRS{idProduct}=="6015", ENV{ID_MM_DEVICE_IGNORE}="1", MODE="0660", GROUP="dialout"
ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="7523", ENV{ID_MM_DEVICE_IGNORE}="1", MODE="0660", GROUP="dialout"
ATTRS{idVendor}=="10c4", ATTRS{idProduct}=="ea60", ENV{ID_MM_DEVICE_IGNORE}="1", MODE="0660", GROUP="dialout"
ATTRS{idVendor}=="067b", ATTRS{idProduct}=="2303", ENV{ID_MM_DEVICE_IGNORE}="1", MODE="0660", GROUP="dialout"
R
    sudo udevadm control --reload-rules && sudo udevadm trigger
    echo "✓ udev-Regel angelegt"
  fi
else
  echo "✓ udev-Regel vorhanden"
fi

# 3) brltty (Braille-Dienst) schnappt sich gern CH340-Adapter
if systemctl list-unit-files 2>/dev/null | grep -q '^brltty-udev'; then
  if ! systemctl is-enabled brltty-udev.service 2>/dev/null | grep -q masked; then
    echo "Hinweis: brltty ist installiert und kann CH340-Kabel blockieren (kein /dev/ttyUSB0)."
    if ask "brltty-udev deaktivieren (sudo)? Nur nötig, wenn du keine Braillezeile nutzt."; then
      sudo systemctl mask brltty-udev.service && sudo systemctl stop brltty-udev.service brltty.service 2>/dev/null
      echo "✓ brltty-udev deaktiviert"
    fi
  fi
fi

# 4) Startmenü-Eintrag + Desktop-Symbol
chmod +x "$DIR/start.sh"
mkdir -p "$APPS"
cat > "$APPS/obdriver.desktop" <<D
[Desktop Entry]
Type=Application
Name=OBDriver
Comment=Fahrzeugdiagnose mit Dashboard und KI
Exec="$DIR/start.sh"
Icon=$DIR/obdriver/web/icon.svg
Terminal=true
Categories=Utility;
D
DESK="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
if [[ -d "$DESK" ]]; then
  cp "$APPS/obdriver.desktop" "$DESK/obdriver.desktop"
  chmod +x "$DESK/obdriver.desktop"
  gio set "$DESK/obdriver.desktop" metadata::trusted true 2>/dev/null || true
  echo "✓ Desktop-Symbol angelegt"
fi
echo "✓ Startmenü-Eintrag 'OBDriver' angelegt"
echo
echo "Fertig. Starten: Symbol 'OBDriver' oder ./start.sh"
