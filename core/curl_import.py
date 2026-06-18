"""Parse a curl command (bash OR Windows-cmd `^`-escaped form, as copied from
browser devtools) into an endpoint definition the suite can store.

Smart conversions:
  - absolute URL -> {{baseUrl}} form (strips scheme/host and a leading /api)
  - `Authorization: Bearer <token>` -> auth="bearer", header dropped
    (the runner injects a fresh token from login / manualToken at run time)
  - browser-only noise headers (sec-*, user-agent, origin, ...) are dropped
  - JSON body parsed into an object when possible
"""
import base64
import json
import re
from urllib.parse import urlsplit


def _is_laravel_cipher(s):
    """True if `s` is a base64 Laravel encrypted envelope ({iv,value,mac})."""
    if not isinstance(s, str) or len(s) < 40:
        return False
    try:
        obj = json.loads(base64.b64decode(s))
    except (ValueError, TypeError, json.JSONDecodeError):
        return False
    return isinstance(obj, dict) and {"iv", "value", "mac"} <= set(obj.keys())


def looks_encrypted_body(body):
    """True if the parsed body is an already-encrypted {"payload": "<cipher>"}."""
    if not isinstance(body, dict) or "payload" not in body:
        return False
    val = body["payload"]
    return _is_laravel_cipher(val) or (isinstance(val, str) and len(val) > 60)

# Headers that are pure browser fingerprint / transport noise for an API test.
_NOISE_HEADERS = {
    "accept-language", "accept-encoding", "cache-control", "pragma", "priority",
    "origin", "referer", "user-agent", "connection", "host", "content-length",
    "dnt", "upgrade-insecure-requests",
}
_NOISE_PREFIXES = ("sec-", "sec-ch-")

_DATA_FLAGS = {"-d", "--data", "--data-raw", "--data-ascii", "--data-binary", "--data-urlencode"}
_HEADER_FLAGS = {"-H", "--header"}
_METHOD_FLAGS = {"-X", "--request"}
# Flags we skip whole (no value) or skip with their value.
_SKIP_WITH_VALUE = {"-b", "--cookie", "-A", "--user-agent", "-e", "--referer", "-u", "--user", "--url"}
_SKIP_NO_VALUE = {"--compressed", "-s", "--silent", "-L", "--location", "-k", "--insecure", "-i", "--include"}


def _uncaret(s):
    """Undo Windows-cmd caret escaping: `^X` -> `X` (so `^"`->`"`, `^\\^"`->`\\"`,
    `^^`->`^`, and a caret-before-newline line-continuation collapses to space)."""
    out = []
    i = 0
    while i < len(s):
        if s[i] == "^":
            i += 1
            if i < len(s):
                # caret before a newline = line continuation -> treat as space
                out.append(" " if s[i] in "\r\n" else s[i])
                i += 1
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def _tokenize(s):
    """Shell-ish tokenizer: respects single quotes (literal), double quotes
    (with \\" and \\\\ escapes), and backslash escapes outside quotes."""
    tokens, cur, i, in_tok = [], [], 0, False
    n = len(s)
    while i < n:
        c = s[i]
        if c in " \t\r\n":
            if in_tok:
                tokens.append("".join(cur)); cur = []; in_tok = False
            i += 1
        elif c == "'":
            in_tok = True; i += 1
            while i < n and s[i] != "'":
                cur.append(s[i]); i += 1
            i += 1  # closing quote
        elif c == '"':
            in_tok = True; i += 1
            while i < n and s[i] != '"':
                if s[i] == "\\" and i + 1 < n and s[i + 1] in '"\\':
                    cur.append(s[i + 1]); i += 2
                else:
                    cur.append(s[i]); i += 1
            i += 1  # closing quote
        elif c == "\\" and i + 1 < n:
            in_tok = True; cur.append(s[i + 1]); i += 2
        else:
            in_tok = True; cur.append(c); i += 1
    if in_tok:
        tokens.append("".join(cur))
    return tokens


def _to_base_url(absolute):
    """https://api.veefly.com/api/youtube/x?q=1 -> {{baseUrl}}/youtube/x?q=1"""
    try:
        parts = urlsplit(absolute)
    except ValueError:
        return absolute
    if not parts.scheme:
        return absolute  # already relative / templated
    path = parts.path or "/"
    if path.startswith("/api/"):
        path = path[len("/api"):]
    elif path == "/api":
        path = "/"
    tail = path + (("?" + parts.query) if parts.query else "")
    return "{{baseUrl}}" + tail


def _suggest_name_group(template_url):
    rest = template_url.replace("{{baseUrl}}", "").split("?")[0].strip("/")
    segs = [s for s in rest.split("/") if s]
    group = segs[0] if segs else "general"
    name_src = segs[-2:] if len(segs) >= 2 else segs
    name = " ".join(name_src).replace("-", " ").replace("_", " ").title() or "Endpoint"
    return name, group


def parse_curl(raw):
    """Return an endpoint dict {name, group, method, url, auth, headers, body, docs}.
    Raises ValueError if no URL can be found."""
    if not raw or not raw.strip():
        raise ValueError("Empty curl command.")
    text = raw.strip()
    if "^" in text and '^"' in text:  # Windows-cmd copy
        text = _uncaret(text)
    text = text.replace("\\\n", " ").replace("\n", " ")  # bash line-continuations

    tokens = _tokenize(text)
    if tokens and tokens[0].lower() == "curl":
        tokens = tokens[1:]

    method = None
    url = None
    headers = {}
    body = None
    i = 0
    while i < len(tokens):
        t = tokens[i]  # curl flags are case-sensitive (-H != -h), so match as-is
        if t in _METHOD_FLAGS:
            method = tokens[i + 1].upper() if i + 1 < len(tokens) else method; i += 2
        elif t in _HEADER_FLAGS:
            if i + 1 < len(tokens):
                k, _, v = tokens[i + 1].partition(":")
                headers[k.strip()] = v.strip()
            i += 2
        elif t in _DATA_FLAGS:
            if i + 1 < len(tokens):
                body = tokens[i + 1]
            i += 2
        elif t in _SKIP_WITH_VALUE:
            i += 2
        elif t in _SKIP_NO_VALUE:
            i += 1
        elif t.startswith("-"):
            i += 1  # unknown flag, skip it alone
        else:
            if url is None:
                url = t
            i += 1

    if not url:
        raise ValueError("No URL found in the curl command.")
    if "://" not in url and not url.startswith(("/", "{{")):
        raise ValueError(f"That doesn't look like a curl command (no valid URL; got '{url[:40]}').")

    # Bearer auth -> auth mode, drop the header (token is injected at run time).
    auth = "none"
    for k in list(headers):
        if k.lower() == "authorization":
            if headers[k].lower().startswith("bearer"):
                auth = "bearer"
            del headers[k]

    # Drop browser-noise headers.
    clean = {}
    for k, v in headers.items():
        kl = k.lower()
        if kl in _NOISE_HEADERS or kl.startswith(_NOISE_PREFIXES):
            continue
        clean[k] = v

    # Body: parse JSON when possible.
    parsed_body = None
    if body not in (None, ""):
        try:
            parsed_body = json.loads(body)
        except (ValueError, TypeError):
            parsed_body = body

    if not method:
        method = "POST" if parsed_body is not None else "GET"

    template_url = _to_base_url(url)
    name, group = _suggest_name_group(template_url)

    return {
        "name": name,
        "group": group,
        "method": method,
        "url": template_url,
        "auth": auth,
        "headers": clean,
        "body": parsed_body,
        "docs": "",
    }
