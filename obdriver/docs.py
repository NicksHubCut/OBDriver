"""Eigene Unterlagen: Text gewinnen (PDF über pdftotext, HTML, Markdown/Text) und
passende Abschnitte zur Frage für den KI-Kontext auswählen (einfache Stichwortsuche)."""
import html.parser
import os
import re
import shutil
import subprocess
import urllib.request

TEXT_TYPES = (".md", ".txt", ".csv", ".log", ".json")
STOP = set("""der die das und oder ein eine einer eines einem einen ist sind war wird werden mit von zu im in am an
auf für bei aus nach vor über unter wie was wer wo wenn dann auch nicht noch nur sich es er sie ich du wir ihr man
kann soll muss mir mich dir dein mein bitte the and for with this that""".split())


class _Strip(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "nav", "footer", "header"):
            self.skip += 1
        if tag in ("p", "br", "li", "h1", "h2", "h3", "h4", "tr", "div"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "nav", "footer", "header") and self.skip:
            self.skip -= 1

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)


def html_to_text(s):
    p = _Strip()
    p.feed(s)
    return re.sub(r"\n\s*\n+", "\n\n", "".join(p.out)).strip()


def extract(path, mime=""):
    """-> (text, hinweis)"""
    ext = os.path.splitext(path)[1].lower()
    if ext in TEXT_TYPES or mime.startswith("text/plain") or mime == "text/markdown":
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read(), ""
    if ext in (".html", ".htm") or "html" in mime:
        with open(path, encoding="utf-8", errors="replace") as f:
            return html_to_text(f.read()), ""
    if ext == ".pdf" or mime == "application/pdf":
        if not shutil.which("pdftotext"):
            return "", "PDF gespeichert, aber kein Text gewonnen: 'pdftotext' fehlt (sudo apt install poppler-utils)."
        try:
            r = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"], capture_output=True, timeout=60)
            text = r.stdout.decode("utf-8", "replace")
            if not text.strip():
                return "", "PDF enthält keinen Text (eingescannt?). Für die KI nur der Titel nutzbar."
            return text, ""
        except (subprocess.SubprocessError, OSError) as e:
            return "", f"PDF-Text konnte nicht gelesen werden: {e}"
    return "", "Dateityp ohne Textauswertung (wird nur aufbewahrt)."


def fetch_url(url, timeout=15):
    """Öffentliche Webseite laden und als Text speichern (nur auf ausdrücklichen Wunsch des Nutzers)."""
    if not re.match(r"^https?://", url):
        raise ValueError("Nur http(s)-Adressen")
    req = urllib.request.Request(url, headers={"User-Agent": "OBDriver/0.2 (Diagnose-Notizen)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ctype = r.headers.get("Content-Type", "")
        data = r.read(5_000_000)
    charset = re.search(r"charset=([\w-]+)", ctype)
    text = data.decode(charset.group(1) if charset else "utf-8", "replace")
    title = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
    return (html_to_text(text) if "html" in ctype else text), (html_to_text(title.group(1)) if title else url)


def _words(s):
    return [w for w in re.findall(r"[a-zäöüß0-9]{3,}", s.lower()) if w not in STOP]


def chunks(text, size=900):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    paras = re.split(r"\n\s*\n", text)
    out, cur = [], ""
    for p in paras:
        p = p.strip()
        if not p:
            continue
        if len(cur) + len(p) > size and cur:
            out.append(cur)
            cur = ""
        cur = (cur + "\n\n" + p).strip()
        while len(cur) > size * 2:
            out.append(cur[:size * 2])
            cur = cur[size * 2:]
    if cur:
        out.append(cur)
    return out


def select(docs, query, budget=4000, prefer=None):
    """Wählt die passendsten Abschnitte aller Unterlagen für `query` (Frage + Fehlercodes + Messwerte)."""
    q = _words(query)
    codes = set(re.findall(r"\b(?:[PCBU]\d{4}|\d{5})\b", query))
    if not q and not codes:
        return []
    qset = set(q)
    scored = []
    for d in docs:
        title_words = set(_words(d.get("title", "")))
        for i, c in enumerate(chunks(d.get("text") or "")):
            plain = re.sub(r"\]\(https?://[^)]+\)", "]", c)
            cw = _words(plain)
            if not cw or (c.count("http") >= 3 and len(cw) < 80):  # reine Linklisten überspringen
                continue
            hits = sum(1 for w in cw if w in qset)
            score = hits / (len(cw) ** 0.5) + 0.5 * len(qset & title_words)
            score += 3 * sum(1 for code in codes if code in c)
            if prefer and d.get("vehicle_id") == prefer and hits:
                score *= 1.6  # fahrzeugeigene Unterlagen bevorzugen
            if score > 0.2:
                scored.append((score, d["title"], d.get("source") or d.get("filename") or "", i, c))
    scored.sort(key=lambda x: -x[0])
    out, used, per_doc = [], 0, {}
    for s in scored:
        if used + len(s[4]) > budget or per_doc.get(s[1], 0) >= 2:  # höchstens 2 Auszüge je Unterlage
            continue
        per_doc[s[1]] = per_doc.get(s[1], 0) + 1
        out.append({"title": s[1], "source": s[2], "text": s[4], "score": round(s[0], 2)})
        used += len(s[4])
        if used > budget * 0.9:
            break
    return out
