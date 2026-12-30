"""Erkennt USB-Seriell-Adapter und typische Linux-Stolpersteine."""
import glob
import os

KNOWN = {
    ("0403", "6001"): "FTDI FT232R (typisch für KKL 409.1)",
    ("0403", "6015"): "FTDI FT230X",
    ("0403", "6010"): "FTDI FT2232",
    ("1a86", "7523"): "CH340 (billiger Klon-Chip)",
    ("10c4", "ea60"): "Silabs CP210x",
    ("067b", "2303"): "Prolific PL2303",
    ("0403", "6011"): "FTDI FT4232",
}


def _read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""


def _usb_info(tty):
    dev = os.path.realpath(f"/sys/class/tty/{tty}/device")
    info = {"driver": os.path.basename(os.path.realpath(os.path.join(dev, "driver")))}
    d = dev
    for _ in range(6):
        if os.path.exists(os.path.join(d, "idVendor")):
            info.update(vid=_read(os.path.join(d, "idVendor")), pid=_read(os.path.join(d, "idProduct")),
                        product=_read(os.path.join(d, "product")),
                        manufacturer=_read(os.path.join(d, "manufacturer")),
                        serial=_read(os.path.join(d, "serial")))
            break
        d = os.path.dirname(d)
    return info


def _running(name):
    for p in glob.glob("/proc/[0-9]*/comm"):
        if _read(p) == name:
            return True
    return False


def list_ports():
    ports = []
    for path in sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*")):
        tty = os.path.basename(path)
        info = _usb_info(tty)
        chip = KNOWN.get((info.get("vid", ""), info.get("pid", "")), "")
        warnings = []
        if not os.access(path, os.R_OK | os.W_OK):
            warnings.append("Keine Schreib-/Leserechte: ./install.sh ausführen und neu anmelden.")
        if info.get("vid") == "1a86":
            warnings.append("CH340-Chip: läuft oft, die 5-Baud-Reizung ist aber manchmal unzuverlässig.")
        label = " ".join(x for x in (info.get("manufacturer"), info.get("product")) if x) or chip or "USB-Seriell"
        guess = "elm327" if "elm" in label.lower() or "obdlink" in label.lower() or tty.startswith("ttyACM") else "kkl"
        ports.append({"path": path, "label": label, "chip": chip, "driver": info.get("driver", ""),
                      "vid": info.get("vid", ""), "pid": info.get("pid", ""), "guess": guess,
                      "warnings": warnings})
    general = []
    if _running("brltty"):
        general.append("brltty (Braille-Dienst) läuft und schnappt sich gern USB-Seriell-Adapter. "
                       "Falls kein /dev/ttyUSB0 erscheint: ./install.sh oder 'sudo apt remove brltty'.")
    return {"ports": ports, "warnings": general}
