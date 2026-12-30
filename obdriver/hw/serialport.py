"""Serielle Schnittstelle nur mit der Python-Standardbibliothek (Linux).

- Beliebige Baudraten (z. B. 10400 Baud für K-Line) über termios2/BOTHER
- Break-Steuerung für die 5-Baud-Reizung
- DTR/RTS-Steuerung (manche KKL-Kabel brauchen das)
"""
import errno
import fcntl
import os
import select
import struct
import termios
import time

TCGETS2 = 0x802C542A
TCSETS2 = 0x402C542B
BOTHER = 0o010000
CBAUD = 0o010017
IBSHIFT = 16
TIOCSBRK = 0x5427
TIOCCBRK = 0x5428
TIOCMBIS = 0x5416
TIOCMBIC = 0x5417
TIOCM_DTR = 0x002
TIOCM_RTS = 0x004
_T2 = "IIIIB19sII"


class SerialError(Exception):
    pass


class SerialPort:
    def __init__(self, path, baud=10400, dtr=True, rts=False, trace=None):
        self.path = path
        self.trace = trace  # callable(direction, bytes) für das Kommunikations-Log
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except PermissionError:
            raise SerialError(
                f"Keine Berechtigung für {path}. Einmal ./install.sh ausführen "
                "(fügt dich der Gruppe 'dialout' hinzu) und danach neu anmelden.")
        except FileNotFoundError:
            raise SerialError(f"{path} existiert nicht. Ist das Kabel eingesteckt?")
        except OSError as e:
            if e.errno == errno.EBUSY:
                raise SerialError(f"{path} ist belegt (anderes Programm? ModemManager/brltty?).")
            raise SerialError(f"{path}: {e}")
        self.baud = None
        self._raw()
        self.set_baud(baud)
        self.set_lines(dtr=dtr, rts=rts)

    # ------------------------------------------------------------ setup
    def _raw(self):
        a = termios.tcgetattr(self.fd)
        a[0] = termios.IGNBRK | termios.IGNPAR  # iflag: Breaks/Framefehler ignorieren
        a[1] = 0                                # oflag
        cflag = a[2]
        cflag &= ~(termios.CSIZE | termios.PARENB | termios.CSTOPB | termios.CRTSCTS)
        cflag |= termios.CS8 | termios.CREAD | termios.CLOCAL
        a[2] = cflag
        a[3] = 0                                # lflag
        a[6][termios.VMIN] = 0
        a[6][termios.VTIME] = 0
        termios.tcsetattr(self.fd, termios.TCSANOW, a)

    def set_baud(self, baud):
        buf = bytearray(struct.calcsize(_T2))
        fcntl.ioctl(self.fd, TCGETS2, buf, True)
        i, o, c, l, line, cc, _isp, _osp = struct.unpack(_T2, buf)
        c &= ~(CBAUD | (CBAUD << IBSHIFT))
        c |= BOTHER | (BOTHER << IBSHIFT)
        fcntl.ioctl(self.fd, TCSETS2, struct.pack(_T2, i, o, c, l, line, cc, baud, baud))
        self.baud = baud

    def set_lines(self, dtr=None, rts=None):
        for flag, on in ((TIOCM_DTR, dtr), (TIOCM_RTS, rts)):
            if on is None:
                continue
            fcntl.ioctl(self.fd, TIOCMBIS if on else TIOCMBIC, struct.pack("I", flag))

    def set_break(self, on):
        fcntl.ioctl(self.fd, TIOCSBRK if on else TIOCCBRK, 0)

    # ------------------------------------------------------------ io
    def flush_input(self):
        termios.tcflush(self.fd, termios.TCIFLUSH)

    def write(self, data):
        data = bytes(data)
        view = memoryview(data)
        while view:
            _, w, _ = select.select([], [self.fd], [], 1.0)
            if not w:
                raise SerialError("Schreib-Timeout")
            n = os.write(self.fd, view)
            view = view[n:]
        termios.tcdrain(self.fd)
        if self.trace:
            self.trace(">", data)

    def read(self, n, timeout):
        """Liest bis zu n Bytes, wartet höchstens `timeout` Sekunden insgesamt."""
        out = bytearray()
        end = time.monotonic() + timeout
        while len(out) < n:
            left = end - time.monotonic()
            if left <= 0:
                break
            r, _, _ = select.select([self.fd], [], [], left)
            if not r:
                break
            try:
                chunk = os.read(self.fd, n - len(out))
            except BlockingIOError:
                continue
            if not chunk:
                raise SerialError("Gerät getrennt")
            out += chunk
        if out and self.trace:
            self.trace("<", bytes(out))
        return bytes(out)

    def read_byte(self, timeout):
        b = self.read(1, timeout)
        return b[0] if b else None

    def read_until_idle(self, gap, timeout, maxlen=512):
        """Liest, bis `gap` Sekunden lang nichts mehr kommt (oder timeout)."""
        out = bytearray()
        end = time.monotonic() + timeout
        while len(out) < maxlen:
            remaining = end - time.monotonic()
            if remaining <= 0:
                break
            wait = min(gap, remaining) if out else remaining
            r, _, _ = select.select([self.fd], [], [], wait)
            if not r:
                break
            try:
                chunk = os.read(self.fd, maxlen - len(out))
            except BlockingIOError:
                continue
            if not chunk:
                raise SerialError("Gerät getrennt")
            out += chunk
        if out and self.trace:
            self.trace("<", bytes(out))
        return bytes(out)

    def close(self):
        try:
            self.set_break(False)
        except OSError:
            pass
        try:
            os.close(self.fd)
        except OSError:
            pass
