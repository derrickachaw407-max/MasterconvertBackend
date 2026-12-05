"""7.0: guards for what people send to the server.

The owner, 28 Nov 2026: "security (very important, it should be absolutely free from any external attack)".
What was found on the live server that day (made-up attack files, tests/test_sec70.py keeps them):
  - a web page, a Markdown file, a Word or an OpenDocument file with LINKED pictures or style sheets made LibreOffice
    fetch whatever address the file named (the server could be made to call other machines);
  - every helper program (LibreOffice, ffmpeg, tesseract, poppler, the PDF reader) was started with the server's whole
    environment, keys included;
  - an archive that unpacks to gigabytes (.docx, .pptx, .xlsx, .odt, .epub are archives) was opened as it came.

What this module gives the rest of the server:
  child_env()            what a helper program is told of the server's surroundings: nothing secret, and no way out
  lo_args(profile)       LibreOffice's command line with a profile that loads no outside links and runs no macros
  below(cmd)             the command, run so that the system ends IT first when memory runs out (never the server)
  prepare_for_lo(path)   a web page (under any name) made safe before LibreOffice sees it
  clean_html(text)       a web page with nothing in it that calls out
  zip_problem(stream)    why an archive may not be opened (None: it may)
  public_url(url)        an https address on the public internet, or None
  fetch_public(url)      its bytes (redirects followed by hand, each one checked), or None
"""
import base64
import io
import ipaddress
import os
import re
import socket
import time
import zipfile

# ------------------------------------------------------------------ helper programs: their surroundings
# Names a helper may see. Everything else of the server's environment (the database's address, the keys of the payment,
# e-mail and writing services, the secret that signs sign-ins) stays with the server.
_ENV_KEEP = {"PATH", "HOME", "LANG", "LANGUAGE", "LC_ALL", "LC_CTYPE", "LC_NUMERIC", "TZ", "TMPDIR", "TEMP", "TMP", "USER", "LOGNAME", "SHELL",
             "FONTCONFIG_PATH", "FONTCONFIG_FILE", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "LD_LIBRARY_PATH",
             "TESSDATA_PREFIX", "OMP_THREAD_LIMIT", "OMP_NUM_THREADS", "PYTHONIOENCODING", "PYTHONUTF8", "SOFFICE_AT_ONCE"}
_ENV_PREFIX = ("P2W_", "SAL_", "URE_", "OOO_")
# A proxy nobody listens at: a helper that tries to call out (it never should) reaches nothing.
DEAD_PROXY = "http://127.0.0.1:9"


def child_env(extra=None):
    """The environment for a helper program: the few plain settings it needs, the dead proxy, and extra (a dict)."""
    env = {k: v for k, v in os.environ.items() if k in _ENV_KEEP or k.startswith(_ENV_PREFIX)}
    env.setdefault("PATH", "/usr/local/bin:/usr/bin:/bin")
    env.setdefault("HOME", os.environ.get("HOME") or "/tmp")
    for k in ("http_proxy", "https_proxy", "ftp_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "FTP_PROXY", "ALL_PROXY"):
        env[k] = DEAD_PROXY
    env["no_proxy"] = env["NO_PROXY"] = ""
    if extra:
        env.update({str(k): str(v) for k, v in extra.items()})
    return env


class procs:
    """subprocess, for helper programs: the same calls, but a helper is given child_env() (nothing secret, no way
    out) unless the caller hands it another environment. The server's modules use this in place of subprocess."""
    import subprocess as _sp
    PIPE, DEVNULL, STDOUT = _sp.PIPE, _sp.DEVNULL, _sp.STDOUT
    TimeoutExpired, CalledProcessError, SubprocessError = _sp.TimeoutExpired, _sp.CalledProcessError, _sp.SubprocessError

    @staticmethod
    def run(*a, **k):
        k.setdefault("env", child_env())
        return procs._sp.run(*a, **k)

    @staticmethod
    def Popen(*a, **k):
        k.setdefault("env", child_env())
        return procs._sp.Popen(*a, **k)

    @staticmethod
    def check_output(*a, **k):
        k.setdefault("env", child_env())
        return procs._sp.check_output(*a, **k)

    @staticmethod
    def call(*a, **k):
        k.setdefault("env", child_env())
        return procs._sp.call(*a, **k)


def below(cmd):
    """cmd, started so that when the machine runs out of memory the system ends this helper and not the server."""
    return ["/bin/sh", "-c", 'echo 1000 > /proc/$$/oom_score_adj 2>/dev/null; exec "$@"', "sh"] + list(cmd)


# ------------------------------------------------------------------ LibreOffice: a profile that stays inside
_LO_ITEMS = (
    # nothing a document LINKS to is loaded (pictures, other documents, objects): only what is inside the file itself
    ("/org.openoffice.Office.Common/Security/Scripting", "BlockUntrustedRefererLinks", "true"),
    # no macro runs, whatever the file says
    ("/org.openoffice.Office.Common/Security/Scripting", "MacroSecurityLevel", "3"),
    ("/org.openoffice.Office.Common/Security/Scripting", "DisableMacrosExecution", "true"),
    # links are never brought up to date on opening (Writer: 0 = never; Calc: 2 = never)
    ("/org.openoffice.Office.Writer/Content/Update", "Link", "0"),
    ("/org.openoffice.Office.Calc/Content/Update", "Link", "2"),
    # and the network goes through a proxy nobody listens at
    ("/org.openoffice.Inet/Settings", "ooInetProxyType", "2"),
    ("/org.openoffice.Inet/Settings", "ooInetHTTPProxyName", "127.0.0.1"),
    ("/org.openoffice.Inet/Settings", "ooInetHTTPProxyPort", "9"),
    ("/org.openoffice.Inet/Settings", "ooInetHTTPSProxyName", "127.0.0.1"),
    ("/org.openoffice.Inet/Settings", "ooInetHTTPSProxyPort", "9"),
    ("/org.openoffice.Inet/Settings", "ooInetNoProxy", ""),
)
_LO_MARK = "locked70"


class LoProfileError(RuntimeError):
    """7.9: the locked settings couldn't be written (a full disk, no memory left for /tmp): LibreOffice is NOT started then.
    (Before 7.9 the failure was passed over and LibreOffice ran with its ordinary settings: found 5 Dec 2026, a profile made
    while a crowd of made-up people filled the memory had LibreOffice's own settings and no lock.)"""


def lo_seed(profile_dir):
    """Makes profile_dir a LibreOffice profile with the settings above (once; LibreOffice keeps them from then on). Raises
    LoProfileError when they can't be written: LibreOffice must never run with a profile that isn't locked."""
    try:
        user = os.path.join(profile_dir, "user")
        mark = os.path.join(profile_dir, "." + _LO_MARK)
        if os.path.exists(mark):
            return profile_dir
        os.makedirs(user, exist_ok=True)
        body = ('<?xml version="1.0" encoding="UTF-8"?>\n<oor:items xmlns:oor="http://openoffice.org/2001/registry" '
                'xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n'
                + "".join('<item oor:path="%s"><prop oor:name="%s" oor:op="fuse"><value>%s</value></prop></item>\n' % it for it in _LO_ITEMS)
                + "</oor:items>\n")
        tmp = os.path.join(user, "registrymodifications.xcu.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(body)
        os.replace(tmp, os.path.join(user, "registrymodifications.xcu"))
        with open(mark, "w") as fh:
            fh.write("1")
    except OSError as e:
        raise LoProfileError("LibreOffice's locked settings couldn't be written") from e
    return profile_dir


def lo_args(profile_dir):
    """The start of every LibreOffice command: headless, with its own locked profile."""
    lo_seed(profile_dir)
    return ["soffice", "--headless", "--nologo", "--nofirststartwizard", "--norestore", "--nolockcheck",
            f"-env:UserInstallation=file://{profile_dir}"]


# ------------------------------------------------------------------ archives that unpack to far more than they are
ZIP_TOTAL_MAX = 600 * 1024 * 1024       # everything in it, unpacked
ZIP_ONE_MAX = 300 * 1024 * 1024         # one part of it, unpacked
ZIP_PARTS_MAX = 20000
ZIP_RATIO_MAX = 200                     # one part may not grow more than this (ordinary XML grows 10 to 30 times)
ZIP_RATIO_FLOOR = 20 * 1024 * 1024      # …a part smaller than this, unpacked, is not judged by how much it grows


def zip_problem(stream_or_path):
    """None when the file is not an archive or is one that may be opened; otherwise why not (for the log) as a short
    word: parts, total, part, grows, damaged. The stream is left where it was."""
    f = stream_or_path
    pos = None
    try:
        if hasattr(f, "read"):
            pos = f.tell()
            head = f.read(4)
            f.seek(pos)
            if head[:2] != b"PK":
                return None
            z = zipfile.ZipFile(f)
        else:
            with open(f, "rb") as fh:
                if fh.read(2) != b"PK":
                    return None
            z = zipfile.ZipFile(f)
    except zipfile.BadZipFile:
        return None                      # not an archive after all: whatever opens it next says so in its own words
    except Exception:
        return None
    try:
        infos = z.infolist()
        if len(infos) > ZIP_PARTS_MAX:
            return "parts"
        total = 0
        for it in infos:
            total += it.file_size
            if it.file_size > ZIP_ONE_MAX:
                return "part"
            if it.file_size > ZIP_RATIO_FLOOR and it.file_size > ZIP_RATIO_MAX * max(1, it.compress_size):
                return "grows"
            if total > ZIP_TOTAL_MAX:
                return "total"
        return None
    except Exception:
        return "damaged"
    finally:
        try:
            if pos is not None:
                f.seek(pos)
            else:
                z.close()
        except Exception:
            pass


ZIP_SAYS = "This file unpacks to far more than its size (it may be damaged, or made to overload a server), so it wasn’t opened."


# ------------------------------------------------------------------ a public address, and nothing else
def _public_ip(a):
    try:
        ip = ipaddress.ip_address(str(a).split("%")[0])
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return bool(ip.is_global) and not ip.is_multicast


def public_url(url):
    """The address when it is https, on its usual port, with no name and password in it, and its host has a name
    whose every address is a public one. None otherwise."""
    try:
        from urllib.parse import urlparse
        u = urlparse(str(url or "").strip())
        if u.scheme != "https" or not u.hostname or u.username or u.password or u.port not in (None, 443):
            return None
        host = u.hostname.strip(".").lower()
        if (not host or "." not in host or len(host) > 253 or host == "localhost"
                or host.endswith((".local", ".localhost", ".internal", ".intranet", ".lan", ".home", ".corp", ".test", ".onion"))):
            return None
        try:
            ipaddress.ip_address(host)
            return None
        except ValueError:
            pass
        addrs = {i[4][0] for i in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
        if not addrs or not all(_public_ip(a) for a in addrs):
            return None
        return u.geturl()
    except Exception:
        return None


def fetch_public(url, max_bytes=5 * 1024 * 1024, until=None, accept="image/*"):
    """(bytes, content type) of a public https address, or None. Redirects are followed by hand, each one checked;
    the answer's own address is checked too; nothing of the server's proxy settings is used."""
    try:
        import requests
    except Exception:
        return None
    until = until or (time.time() + 8)
    url = str(url or "").strip()
    sess = requests.Session()
    sess.trust_env = False
    try:
        for _hop in range(4):
            if url[:7].lower() == "http://":
                url = "https://" + url[7:]
            ok = public_url(url)
            left = until - time.time()
            if not ok or left < 0.6:
                return None
            try:
                r = sess.get(ok, headers={"User-Agent": "Academic-Home/7.0 (file conversion)", "Accept": accept}, stream=True,
                             allow_redirects=False, timeout=(min(3, left), min(5, left)))
            except Exception:
                return None
            try:
                if r.status_code in (301, 302, 303, 307, 308):
                    url = requests.compat.urljoin(ok, str(r.headers.get("Location") or ""))
                    continue
                if r.status_code != 200:
                    return None
                try:
                    conn = getattr(r.raw, "_connection", None) or getattr(r.raw, "connection", None)
                    sock = getattr(conn, "sock", None)
                    peer = sock.getpeername()[0] if sock else None
                    if peer and not _public_ip(peer):
                        return None
                except Exception:
                    pass
                size = str(r.headers.get("Content-Length") or "")
                if size.isdigit() and int(size) > max_bytes:
                    return None
                got = b""
                for chunk in r.iter_content(65536):
                    got += chunk
                    if len(got) > max_bytes or time.time() > until:
                        return None
                return got, str(r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            finally:
                r.close()
        return None
    except Exception:
        return None
    finally:
        sess.close()


# ------------------------------------------------------------------ a web page with nothing in it that calls out
_DROP_TAGS = ("script", "iframe", "frame", "frameset", "noframes", "object", "embed", "applet", "link", "base", "video", "audio", "source",
              "track", "portal", "meta", "bgsound", "layer", "ilayer", "xml")
_URL_ATTRS = ("background", "poster", "data", "longdesc", "lowsrc", "dynsrc", "srcset", "codebase", "classid", "archive", "usemap", "ping",
              "formaction", "action", "manifest", "profile", "cite", "icon", "xlink:href")
_CSS_URL = re.compile(r"url\(\s*(['\"]?)(?!data:image/)(.*?)\1\s*\)", re.I | re.S)
_CSS_IMPORT = re.compile(r"@import\b[^;]*;?", re.I)
_CSS_EXPR = re.compile(r"expression\s*\(|behavior\s*:|-moz-binding\s*:", re.I)
_IMG_TYPES = {"image/png": "png", "image/jpeg": "jpeg", "image/jpg": "jpeg", "image/gif": "gif", "image/webp": "webp", "image/bmp": "bmp"}
HTML_PICS_MAX = 40                      # linked pictures brought in from the web, a page
HTML_PICS_SECONDS = 20                  # …all of them together
HTML_PICS_BYTES = 20 * 1024 * 1024


def _css_safe(css):
    css = _CSS_IMPORT.sub("", str(css or ""))
    css = _CSS_URL.sub("none", css)
    return _CSS_EXPR.sub("x-none(", css)


def _img_kind(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:2] == b"BM":
        return "bmp"
    return None


def looks_html(head):
    """Whether a file's first bytes are a web page's (whatever the file is called)."""
    t = head[:4096].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if t.startswith(b"<?xml"):
        t = t.split(b"?>", 1)[-1].lstrip()
    if t.startswith((b"<!doctype html", b"<html", b"<head", b"<body", b"<meta", b"<title", b"<table", b"<div", b"<p>", b"<p ", b"<center", b"<font")):
        return True
    return t.startswith(b"<!--") and b"<html" in t


def clean_html(text, fetch=True, left_out=None):
    """The page with everything taken out that makes whoever opens it call another address or run something:
    scripts, frames, objects, forms, style sheets from elsewhere, @import and url(…) in styles, linked media.
    A picture linked from the public web is brought in (https only, a public address, its size and the time limited)
    and put into the page itself; one that can't be is left out, its describing words kept. left_out: a list that
    gets one word for each kind of thing left out ("pictures", "frames", "styles")."""
    from bs4 import BeautifulSoup
    from bs4.element import Comment, ProcessingInstruction, Declaration, Doctype
    left_out = left_out if left_out is not None else []

    def note(kind):
        if kind not in left_out:
            left_out.append(kind)

    soup = BeautifulSoup(str(text or ""), "html.parser")
    for node in soup.find_all(string=lambda s: isinstance(s, (ProcessingInstruction, Declaration)) and not isinstance(s, Doctype)):
        node.extract()
    for node in soup.find_all(string=lambda s: isinstance(s, Comment)):
        if re.search(r"\[if |<!\[|#include|#exec", str(node), re.I):      # conditional comments and server includes
            node.extract()
    for t in soup.find_all(_DROP_TAGS):
        name = t.name.lower()
        if name == "meta":
            if t.get("http-equiv") and str(t.get("http-equiv")).strip().lower() not in ("content-type", "content-language"):
                t.decompose()
            continue
        if name in ("iframe", "frame", "frameset", "object", "embed", "applet", "portal"):
            note("frames")
        if name == "link" and "stylesheet" in " ".join(t.get("rel") or []).lower():
            note("styles")
        if name == "noframes":
            t.unwrap()                                    # its words stay
        else:
            t.decompose()
    for t in soup.find_all("input"):
        if str(t.get("type") or "").strip().lower() == "image":
            t.decompose()
    for st in soup.find_all("style"):
        raw = st.string if st.string is not None else st.get_text()
        safe = _css_safe(raw)
        if safe != raw:
            note("styles")
        st.string = safe
    started = time.time()
    got_bytes, got_n, cache = 0, 0, {}
    for t in soup.find_all(True):
        attrs = dict(t.attrs)
        is_pic = t.name.lower() in ("img", "image")
        pic_src = str(attrs.get("src") or attrs.get("href") or attrs.get("xlink:href") or "").strip() if is_pic else ""
        for k in list(attrs):
            lk = k.lower()
            v = attrs[k]
            sv = " ".join(v) if isinstance(v, list) else str(v)
            if lk == "xlink:href" and sv.strip().startswith("#"):
                continue                                   # (a drawing's own part, inside the page)
            if lk.startswith("on") or lk in _URL_ATTRS or (lk == "src" and not is_pic):
                del t.attrs[k]
            elif lk == "style":
                safe = _css_safe(sv)
                if safe != sv:
                    note("styles")
                t.attrs[k] = safe
            elif lk == "href":
                if t.name.lower() == "a":
                    if not re.match(r"\s*(https?:|mailto:|tel:|#)", sv, re.I):
                        del t.attrs[k]
                elif not sv.strip().startswith("#"):
                    del t.attrs[k]                         # (svg <image>/<use>, <area>, anything else that points away)
        if is_pic:
            src = pic_src
            keep = None
            if re.match(r"data:image/(png|jpe?g|gif|webp|bmp);base64,", src, re.I):
                keep = src
            elif fetch and re.match(r"https?://", src, re.I) and got_n < HTML_PICS_MAX and time.time() - started < HTML_PICS_SECONDS:
                if src in cache:
                    keep = cache[src]
                else:
                    got_n += 1
                    res = fetch_public(src, until=min(time.time() + 6, started + HTML_PICS_SECONDS))
                    kind = _img_kind(res[0]) if res else None
                    if res and kind and got_bytes + len(res[0]) <= HTML_PICS_BYTES:
                        got_bytes += len(res[0])
                        keep = "data:image/%s;base64,%s" % (kind, base64.b64encode(res[0]).decode("ascii"))
                    cache[src] = keep
            if keep:
                t.attrs["href" if t.name.lower() == "image" else "src"] = keep
            else:
                if src:
                    note("pictures")
                alt = str(t.attrs.get("alt") or "").strip()
                if alt:
                    t.replace_with(soup.new_string(alt))
                else:
                    t.decompose()
    return str(soup)


LEFT_OUT_SAYS = {"pictures": "pictures linked from other places", "frames": "pages shown inside the page", "styles": "styles kept on another site"}


def left_out_note(left_out):
    """One plain line for the person about what a web page lost on the way (None: nothing)."""
    parts = [LEFT_OUT_SAYS[k] for k in ("pictures", "frames", "styles") if k in (left_out or [])]
    if not parts:
        return None
    if len(parts) > 1:
        parts = parts[:-2] + [parts[-2] + " and " + parts[-1]]
    return "Left out, because the page only pointed to them: " + ", ".join(parts) + "."


_TEXT_EXTS = (".txt", ".text", ".log", ".md", ".markdown", ".json")
_HTML_EXTS = (".html", ".htm", ".xhtml", ".xht")
LO_HTML = "HTML (StarWriter)"
LO_TEXT = "Text (encoded):UTF8"


def prepare_for_lo(src_path, work_dir, infilter=None, left_out=None):
    """(path, infilter): the file LibreOffice should open, and how. A web page (whatever its name says) is cleaned
    first and opened as a web page; a text file is opened as text (never guessed to be a page); any other file is
    opened as it is: the locked profile keeps its links unloaded. infilter: what the caller already decided."""
    ext = os.path.splitext(src_path)[1].lower()
    if infilter and "HTML" not in infilter:
        return src_path, infilter
    try:
        with open(src_path, "rb") as fh:
            head = fh.read(4096)
    except OSError:
        return src_path, infilter
    is_page = bool(infilter) or ext in _HTML_EXTS
    if not is_page:
        if ext in _TEXT_EXTS:
            return src_path, LO_TEXT
        if not looks_html(head):
            return src_path, None
    with open(src_path, "rb") as fh:
        raw = fh.read(30 * 1024 * 1024)
    text = None
    m = re.search(rb"charset\s*=\s*[\"']?\s*([A-Za-z0-9_\-]+)", raw[:4096])
    for enc in ([m.group(1).decode("ascii", "ignore")] if m else []) + ["utf-8", "cp1252"]:
        try:
            text = raw.decode(enc)
            break
        except (LookupError, UnicodeDecodeError):
            continue
    if text is None:
        text = raw.decode("utf-8", "replace")
    text = re.sub(r"(<meta[^>]*charset\s*=\s*[\"']?)\s*[A-Za-z0-9_\-]+", r"\1utf-8", text, count=1, flags=re.I)
    os.makedirs(work_dir, exist_ok=True)
    out = os.path.join(work_dir, os.path.splitext(os.path.basename(src_path))[0] + ".html")
    if os.path.abspath(out) == os.path.abspath(src_path):
        os.makedirs(os.path.join(work_dir, "_page"), exist_ok=True)
        out = os.path.join(work_dir, "_page", os.path.basename(out))
    try:
        cleaned = clean_html(text, left_out=left_out)
    except Exception:
        # the page can't be taken apart: its words only (nothing of it is handed on as a page)
        import html as _h
        words = re.sub(r"(?is)<(script|style)\b.*?</\1\s*>", " ", text)
        cleaned = "<html><body><pre>" + _h.escape(_h.unescape(re.sub(r"<[^>]*>", " ", words))) + "</pre></body></html>"
    if not re.search(r"<meta[^>]*charset", cleaned[:4096], re.I):
        cleaned = '<meta charset="utf-8">' + cleaned
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(cleaned)
    return out, LO_HTML
