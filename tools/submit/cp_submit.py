import json
import os
import re
import sys
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

VERDICT_PORT = 12346
VERDICT_DAEMON_IDLE_TIMEOUT = 1800
DAEMON_PROTOCOL_VERSION = 4
WS_PING_INTERVAL = 20.0
CONFIG_FILE = os.path.join(SCRIPT_DIR, "config.json")
WS_MAGIC_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _get_submit_helpers():
    mod = globals().get("submit_helpers")
    if mod is None:
        if SCRIPT_DIR not in sys.path:
            sys.path.insert(0, SCRIPT_DIR)
        import submit_helpers as mod  # noqa: E402

        globals()["submit_helpers"] = mod
    return mod


def _get_update_log():
    mod = globals().get("update_log")
    if mod is None:
        if SCRIPT_DIR not in sys.path:
            sys.path.insert(0, SCRIPT_DIR)
        import update_log as mod  # noqa: E402

        globals()["update_log"] = mod
    return mod


def load_config():
    if not os.path.exists(CONFIG_FILE):
        print(f"❌ Error: Could not find config file: {CONFIG_FILE}")
        sys.exit(1)
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


# --- Platform Handlers ---


class PlatformHandler:
    name = "unknown"
    is_generic = False

    def can_handle(self, url):
        return False

    def parse_url(self, url):
        return {}

    def get_browser_url(self, url_data):
        return ""


class CodeforcesHandler(PlatformHandler):
    name = "codeforces"

    def can_handle(self, url):
        return "codeforces.com" in url.lower()

    def parse_url(self, url):
        match = re.search(
            r"codeforces\.com/(?:(contest|gym)/(\d+)/problem/([A-Z0-9]+)|problemset/problem/(\d+)/([A-Z0-9]+))",
            url,
            re.IGNORECASE,
        )
        if match:
            is_gym = bool(match.group(1) and match.group(1).lower() == "gym")
            contest_id = match.group(2) or match.group(4)
            problem_index = (match.group(3) or match.group(5)).upper()
            data = {"contest_id": contest_id, "problem_index": problem_index}
            if is_gym:
                data["is_gym"] = True
            return data
        return None

    def get_browser_url(self, url_data):
        kind = "gym" if url_data.get("is_gym") else "contest"
        return f"https://codeforces.com/{kind}/{url_data['contest_id']}/my?cli_submit=true"


class CsesHandler(PlatformHandler):
    name = "cses"

    def can_handle(self, url):
        return "cses.fi" in url.lower()

    def parse_url(self, url):
        match = re.search(r"cses\.fi/problemset/task/(\d+)", url, re.IGNORECASE)
        if match:
            return {"task_id": match.group(1)}
        return None

    def get_browser_url(self, url_data):
        return f"https://cses.fi/problemset/submit/{url_data['task_id']}?cli_submit=true"


class TophHandler(PlatformHandler):
    name = "toph"

    def can_handle(self, url):
        return "toph.co" in url.lower()

    def parse_url(self, url):
        match = re.search(r"toph\.co/p/([a-zA-Z0-9-]+)", url, re.IGNORECASE)
        if match:
            return {"problem_slug": match.group(1)}
        return None

    def get_browser_url(self, url_data):
        return f"https://toph.co/p/{url_data['problem_slug']}?cli_submit=true"


class VjudgeHandler(PlatformHandler):
    name = "vjudge"

    def can_handle(self, url):
        return "vjudge.net" in url.lower()

    def parse_url(self, url):
        match_contest = re.search(r"vjudge\.net/contest/(\d+)/?#problem/([a-zA-Z0-9_-]+)", url, re.IGNORECASE)
        if match_contest:
            return {
                "type": "contest",
                "contest_id": match_contest.group(1),
                "problem_index": match_contest.group(2).upper(),
            }
        match_problem = re.search(r"vjudge\.net/problem/([a-zA-Z0-9_-]+)", url, re.IGNORECASE)
        if match_problem:
            return {"type": "problem", "id": match_problem.group(1)}
        return None

    def get_browser_url(self, url_data):
        if url_data["type"] == "contest":
            return f"https://vjudge.net/contest/{url_data['contest_id']}?cli_submit=true#problem/{url_data['problem_index']}"
        return f"https://vjudge.net/problem/{url_data['id']}?cli_submit=true"


class LightojHandler(PlatformHandler):
    name = "lightoj"

    def can_handle(self, url):
        return "lightoj.com" in url.lower()

    def parse_url(self, url):
        match = re.search(r"lightoj\.com/problem/([a-zA-Z0-9_-]+)", url, re.IGNORECASE)
        if match:
            return {"problem_slug": match.group(1)}
        return None

    def get_browser_url(self, url_data):
        return f"https://lightoj.com/problem/{url_data['problem_slug']}?cli_submit=true"


class AtcoderHandler(PlatformHandler):
    name = "atcoder"

    def can_handle(self, url):
        return "atcoder.jp" in url.lower()

    def parse_url(self, url):
        match = re.search(r"atcoder\.jp/contests/([a-zA-Z0-9_-]+)/tasks/([a-zA-Z0-9_-]+)", url, re.IGNORECASE)
        if match:
            return {"contest_id": match.group(1), "task_id": match.group(2)}
        return None

    def get_browser_url(self, url_data):
        return (
            f"https://atcoder.jp/contests/{url_data['contest_id']}"
            f"/submit?taskScreenName={url_data['task_id']}&cli_submit=true"
        )


class DmojHandler(PlatformHandler):
    name = "dmoj"

    def can_handle(self, url):
        return "dmoj.ca" in url.lower()

    def parse_url(self, url):
        match = re.search(r"dmoj\.ca/problem/([a-zA-Z0-9_-]+)", url, re.IGNORECASE)
        if match:
            return {"problem_code": match.group(1)}
        return None

    def get_browser_url(self, url_data):
        return f"https://dmoj.ca/problem/{url_data['problem_code']}/submit?cli_submit=true"


class SpojHandler(PlatformHandler):
    name = "spoj"

    def can_handle(self, url):
        return "spoj.com" in url.lower()

    def parse_url(self, url):
        match = re.search(r"spoj\.com/(?:[a-zA-Z0-9_-]+/)?problems/([a-zA-Z0-9_-]+)", url, re.IGNORECASE)
        if match:
            return {"problem_code": match.group(1).upper()}
        return None

    def get_browser_url(self, url_data):
        return f"https://www.spoj.com/submit/{url_data['problem_code']}/?cli_submit=true"


_KNOWN_SITE_NAMES = (
    ("kattis.com", "Kattis"),
    ("codechef.com", "CodeChef"),
    ("leetcode.com", "LeetCode"),
    ("usaco.org", "USACO"),
    ("qoj.ac", "QOJ"),
    ("uoj.ac", "UOJ"),
    ("loj.ac", "LibreOJ"),
    ("acm.timus.ru", "Timus"),
    ("eolymp.com", "EOlymp"),
    ("luogu.com.cn", "Luogu"),
    ("hackerrank.com", "HackerRank"),
    ("hackerearth.com", "HackerEarth"),
    ("onlinejudge.org", "UVa"),
    ("poj.org", "POJ"),
    ("hdu.edu.cn", "HDU"),
    ("yukicoder.me", "yukicoder"),
    ("beecrowd.com.br", "beecrowd"),
    ("beecrowd.com", "beecrowd"),
    ("omegaup.com", "omegaUp"),
    ("csacademy.com", "CS Academy"),
    ("tlx.toki.id", "TLX"),
    ("judge.yosupo.jp", "Library Checker"),
    ("lightoj.com", "LightOJ"),
    ("atcoder.jp", "AtCoder"),
    ("dmoj.ca", "DMOJ"),
    ("spoj.com", "SPOJ"),
)


def _site_name_for_host(host):
    h = str(host or "").lower()
    for domain, label in _KNOWN_SITE_NAMES:
        if h == domain or h.endswith("." + domain):
            return label
    return h


class GenericHandler(PlatformHandler):
    name = "generic"
    is_generic = True

    def can_handle(self, url):
        return bool(re.match(r"^https?://[^/\s]+", str(url or "").strip(), re.IGNORECASE))

    def parse_url(self, url):
        import urllib.parse

        raw = str(url or "").strip()
        if not raw:
            return None
        parts = urllib.parse.urlsplit(raw)
        if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
            return None
        host = parts.netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        site = _site_name_for_host(host)

        segs = [s for s in parts.path.split("/") if s]
        generic_names = {"problem", "problems", "task", "tasks", "submit", "p", "view", "index.php", "index.html", "description", "en", "problem.aspx"}
        last_low = segs[-1].lower() if segs else ""
        is_generic_page = not segs or last_low in generic_names or last_low.endswith((".php", ".aspx", ".jsp", ".cgi", ".html"))
        if not is_generic_page:
            problem_id = segs[-1]
        elif len(segs) >= 2 and segs[-2].lower() not in generic_names:
            problem_id = segs[-2]
        elif parts.query:
            q_items = urllib.parse.parse_qsl(parts.query)
            q_dict = {k.lower(): v for k, v in q_items if v}
            problem_id = (
                q_dict.get("cpid")
                or q_dict.get("problem")
                or q_dict.get("num")
                or q_dict.get("pid")
                or q_dict.get("id")
                or (segs[-1] if segs else "")
            )
        else:
            problem_id = segs[-1] if segs else ""

        return {"url": raw, "host": host, "site": site, "problem_id": problem_id}

    def get_browser_url(self, url_data):
        raw_url = str(url_data.get("url") or "")
        cc_match = re.search(
            r"codechef\.com/(?:([^/]+)/)?problems/([A-Za-z0-9_]+)",
            raw_url,
            re.IGNORECASE,
        )
        if cc_match:
            contest = cc_match.group(1)
            code = cc_match.group(2)
            if contest and contest.lower() not in ("practice", "problems", "submit"):
                return f"https://www.codechef.com/{contest}/submit/{code}"
            return f"https://www.codechef.com/submit/{code}"
        return raw_url


NATIVE_PLATFORMS = [
    CodeforcesHandler(),
    CsesHandler(),
    TophHandler(),
    VjudgeHandler(),
    LightojHandler(),
    AtcoderHandler(),
    DmojHandler(),
    SpojHandler(),
]
GENERIC_HANDLER = GenericHandler()
PLATFORMS = NATIVE_PLATFORMS + [GENERIC_HANDLER]


def get_platform_handler(url):
    for handler in NATIVE_PLATFORMS:
        if handler.can_handle(url) and handler.parse_url(url):
            return handler
    if GENERIC_HANDLER.can_handle(url) and GENERIC_HANDLER.parse_url(url):
        return GENERIC_HANDLER
    return None


# --- Problem Discovery & Silent Browser Launch ---


def _collect_cph_dirs(start_dir):
    """Collect upwards .cph directories plus the global CPH cache directory."""
    dirs = []
    current_dir = start_dir

    while True:
        potential_cph = os.path.join(current_dir, ".cph")
        if os.path.isdir(potential_cph):
            dirs.append(potential_cph)

        parent_dir = os.path.dirname(current_dir)
        if parent_dir == current_dir:
            break
        current_dir = parent_dir

    cache_cph = os.path.expanduser(os.path.join("~", ".cache", "cph"))
    if os.path.isdir(cache_cph) and cache_cph not in dirs:
        dirs.append(cache_cph)
    return dirs


def _read_header_url_fallback(abs_target):
    """Scan the first 20 lines of a source file for `// Problem: https://...` or `// URL: https://...`."""
    try:
        with open(abs_target, "r", encoding="utf-8", errors="replace") as f:
            for _ in range(20):
                line = f.readline()
                if not line:
                    break
                m = re.search(r"//\s*(?:problem|url)\s*:\s*(https?://\S+)", line, re.IGNORECASE)
                if m:
                    return m.group(1).rstrip(").,;>")
    except OSError:
        pass
    return ""


def read_problem_metadata(target_file_path):
    """Locate .cph/*.prob metadata for the source file (or `// Problem: <url>` header fallback)."""
    import hashlib

    abs_target = os.path.abspath(target_file_path)
    cph_dirs = _collect_cph_dirs(os.path.dirname(abs_target))

    def _fallback_or_exit(err_msg):
        header_url = _read_header_url_fallback(abs_target)
        if header_url:
            return {
                "url": header_url,
                "name": "",
                "group": "",
                "time_limit_ms": None,
                "memory_limit_mb": None,
                "interactive": False,
                "test_type": "",
                "prob_ctime_epoch": None,
            }
        print(err_msg)
        sys.exit(1)

    if not cph_dirs:
        return _fallback_or_exit(
            f"❌ Error: Could not find a .cph folder above {target_file_path} or in ~/.cache/cph"
        )

    filename = os.path.basename(abs_target)
    target_hash = hashlib.md5(abs_target.encode("utf-8")).hexdigest()
    expected_name = f".{filename}_{target_hash}.prob"
    is_win = os.name == "nt"
    fn_prefix = f".{filename}_".lower() if is_win else f".{filename}_"
    exp_cmp = expected_name.lower() if is_win else expected_name

    exact_matches = []
    fallback_matches = []
    for cph_dir in cph_dirs:
        for f in os.listdir(cph_dir):
            f_cmp = f.lower() if is_win else f
            if not (f_cmp.startswith(fn_prefix) and f_cmp.endswith(".prob")):
                continue
            full_path = os.path.join(cph_dir, f)
            fallback_matches.append(full_path)
            if f_cmp == exp_cmp:
                exact_matches.append(full_path)

    candidates = exact_matches or fallback_matches
    if not candidates:
        return _fallback_or_exit(
            f"❌ Error: Could not find a corresponding .prob file for {filename} in {', '.join(cph_dirs)}"
        )

    latest_prob_file = max(candidates, key=os.path.getmtime)
    try:
        with open(latest_prob_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"❌ Error: Could not read CPH metadata file {latest_prob_file}: {exc}")
        sys.exit(1)

    try:
        st = os.stat(latest_prob_file)
        prob_epoch = min(st.st_mtime, st.st_ctime)
    except OSError:
        prob_epoch = None

    return {
        "url": data.get("url", ""),
        "name": str(data.get("name") or "").strip(),
        "group": str(data.get("group") or "").strip(),
        "time_limit_ms": data.get("timeLimit"),
        "memory_limit_mb": data.get("memoryLimit"),
        "interactive": bool(data.get("interactive")),
        "test_type": str(data.get("testType") or "").strip(),
        "prob_ctime_epoch": prob_epoch,
    }


def append_url_query_params(url, params):
    """Safely add query params before any URL fragment (#...), preserving existing params."""
    import urllib.parse

    parts = urllib.parse.urlsplit(url)
    existing = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    for k, v in params.items():
        if v is None or v == "":
            continue
        existing = [(ek, ev) for ek, ev in existing if ek != k]
        existing.append((k, str(v)))
    new_query = urllib.parse.urlencode(existing)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))


def open_browser_silently(target_url):
    """Launch default browser URL without inheriting terminal stdout/stderr."""
    if os.environ.get("CP_SUBMIT_NO_BROWSER") == "1":
        return
    import shutil
    import subprocess

    popen_kwargs = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        try:
            # ShellExecuteW directly — avoids cmd.exe splitting query strings on '&'
            os.startfile(target_url)
            return
        except Exception:
            pass
    else:
        popen_kwargs["start_new_session"] = True
        launcher = shutil.which("xdg-open") or (shutil.which("open") if sys.platform == "darwin" else None)
        if launcher:
            try:
                subprocess.Popen([launcher, target_url], **popen_kwargs)
                return
            except Exception:
                pass
    import webbrowser

    webbrowser.open(target_url)


# --- Stdlib RFC 6455 WebSocket Transport (Zero External Dependencies) ---


def _ws_read_exact(sock, nbytes):
    buf = bytearray()
    while len(buf) < nbytes:
        chunk = sock.recv(nbytes - len(buf))
        if not chunk:
            raise EOFError("WebSocket connection closed")
        buf.extend(chunk)
    return bytes(buf)


def _ws_encode_frame(opcode, payload_bytes):
    import struct

    header = bytearray([0x80 | (opcode & 0x0F)])
    length = len(payload_bytes)
    if length < 126:
        header.append(length)
    elif length < 65536:
        header.append(126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", length))
    return bytes(header) + payload_bytes


class WebSocketClient:
    """Thread-safe RFC 6455 WebSocket connection wrapper for browser extension background SW."""

    def __init__(self, conn):
        import threading

        self.conn = conn
        self._send_lock = threading.Lock()
        self.closed = False

    def send_frame(self, opcode, payload_bytes=b""):
        if self.closed:
            return False
        frame = _ws_encode_frame(opcode, payload_bytes)
        with self._send_lock:
            if self.closed:
                return False
            try:
                self.conn.sendall(frame)
                return True
            except OSError:
                self.closed = True
                return False

    def send_json(self, obj):
        raw = json.dumps(obj).encode("utf-8")
        return self.send_frame(0x1, raw)

    def send_ping(self, payload=b""):
        return self.send_frame(0x9, payload)

    def send_pong(self, payload=b""):
        return self.send_frame(0xA, payload)

    def close(self):
        if not self.closed:
            try:
                self.send_frame(0x8, b"")
            except Exception:
                pass
            self.closed = True
            try:
                self.conn.close()
            except OSError:
                pass

    def serve(self, on_json_message):
        import struct

        self.conn.settimeout(None)
        frag_opcode = None
        frag_buf = bytearray()
        try:
            while not self.closed:
                hdr = _ws_read_exact(self.conn, 2)
                b1, b2 = hdr[0], hdr[1]
                fin = bool(b1 & 0x80)
                opcode = b1 & 0x0F
                masked = bool(b2 & 0x80)
                length = b2 & 0x7F

                if length == 126:
                    length = struct.unpack("!H", _ws_read_exact(self.conn, 2))[0]
                elif length == 127:
                    length = struct.unpack("!Q", _ws_read_exact(self.conn, 8))[0]

                if length > 4 * 1024 * 1024:
                    break

                mask_key = _ws_read_exact(self.conn, 4) if masked else b""
                payload = _ws_read_exact(self.conn, length) if length else b""
                if masked and length:
                    payload = bytes(payload[i] ^ mask_key[i & 3] for i in range(length))

                if opcode == 0x8:  # Close
                    break
                if opcode == 0x9:  # Ping
                    self.send_pong(payload)
                    continue
                if opcode == 0xA:  # Pong
                    continue

                if opcode in (0x1, 0x2):
                    if fin:
                        if opcode == 0x1:
                            self._dispatch_text(payload, on_json_message)
                    else:
                        frag_opcode = opcode
                        frag_buf = bytearray(payload)
                elif opcode == 0x0 and frag_opcode is not None:
                    frag_buf.extend(payload)
                    if len(frag_buf) > 4 * 1024 * 1024:
                        break
                    if fin:
                        if frag_opcode == 0x1:
                            self._dispatch_text(bytes(frag_buf), on_json_message)
                        frag_opcode = None
                        frag_buf.clear()
        except (EOFError, OSError, ConnectionResetError):
            pass
        finally:
            self.closed = True
            try:
                self.conn.close()
            except OSError:
                pass

    @staticmethod
    def _dispatch_text(raw_bytes, callback):
        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except Exception:
            return
        if isinstance(data, dict):
            callback(data)


# --- Local Verdict & Dispatch Daemon ---


def _init_server_classes():
    g = globals()
    if "VerdictRequestHandler" in g and "VerdictHTTPServer" in g:
        return g["VerdictRequestHandler"], g["VerdictHTTPServer"]

    import base64
    import hashlib
    import http.server
    import threading
    import urllib.parse

    submit_helpers = _get_submit_helpers()
    update_log = _get_update_log()

    class VerdictRequestHandler(http.server.BaseHTTPRequestHandler):
        def _send_cors_headers(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Private-Network", "true")

        def _send_json(self, status, body):
            raw = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, {"ok": False, "error": "invalid_content_length"})
                return None

            if length < 0 or length > 2 * 1024 * 1024:
                self._send_json(400, {"ok": False, "error": "invalid_payload_size"})
                return None

            if length == 0:
                return {}

            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(400, {"ok": False, "error": "invalid_json"})
                return None

            if not isinstance(data, dict):
                self._send_json(400, {"ok": False, "error": "expected_json_object"})
                return None
            return data

        def do_OPTIONS(self):
            self.send_response(204)
            self._send_cors_headers()
            self.end_headers()

        def _handle_websocket_upgrade(self):
            ws_key = (self.headers.get("Sec-WebSocket-Key") or "").strip()
            upgrade = (self.headers.get("Upgrade") or "").strip().lower()
            if upgrade != "websocket" or not ws_key:
                self._send_json(400, {"ok": False, "error": "invalid_websocket_headers"})
                return

            accept_raw = hashlib.sha1((ws_key + WS_MAGIC_GUID).encode("ascii")).digest()
            accept_b64 = base64.b64encode(accept_raw).decode("ascii")

            response = (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept_b64}\r\n"
                "\r\n"
            ).encode("ascii")
            self.wfile.write(response)
            self.wfile.flush()

            self.close_connection = True
            client = WebSocketClient(self.connection)
            self.server.register_ws_client(client)
            try:
                client.serve(self.server.handle_ws_message)
            finally:
                self.server.unregister_ws_client(client)

        def do_GET(self):
            self.server.touch_activity()
            parsed = urllib.parse.urlparse(self.path)
            route = parsed.path.rstrip("/")

            if route == "/ws":
                self._handle_websocket_upgrade()
                return

            if route == "/health":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "service": "cp-submit-verdict",
                        "protocol": DAEMON_PROTOCOL_VERSION,
                        "pid": os.getpid(),
                        "ws_clients": self.server.ws_client_count(),
                    },
                )
                return

            if route == "/status":
                params = urllib.parse.parse_qs(parsed.query)
                sid = (params.get("id") or [""])[0]
                if not sid:
                    self._send_json(400, {"ok": False, "error": "missing_id"})
                    return
                try:
                    since = int((params.get("since") or ["0"])[0])
                except ValueError:
                    since = 0
                try:
                    wait_sec = max(0.0, min(5.0, float((params.get("wait") or ["0.8"])[0])))
                except ValueError:
                    wait_sec = 0.8

                state = self.server.wait_for_status(sid, since=since, timeout=wait_sec)
                payload = {"ok": True, "found": bool(state)}
                if state:
                    payload.update(state)
                self._send_json(200, payload)
                return

            if route == "/job":
                params = urllib.parse.parse_qs(parsed.query)
                sid = (params.get("id") or [""])[0].strip() or None
                peek = (params.get("peek") or ["0"])[0].lower() in ("1", "true", "yes")
                job = self.server.get_pending_job(submission_id=sid, ack=(not peek))
                if not job:
                    self._send_json(404, {"ok": False, "error": "job_not_found"})
                    return
                self._send_json(200, {"ok": True, "payload": job})
                return

            self._send_json(404, {"ok": False, "error": "not_found"})

        def do_POST(self):
            self.server.touch_activity()
            route = urllib.parse.urlparse(self.path).path.rstrip("/")

            if route in ("/shutdown", "/dispatch", "/cancel"):
                origin = str(self.headers.get("Origin") or "").strip().lower()
                if origin.startswith(("http://", "https://")):
                    self._send_json(403, {"ok": False, "error": "cross_origin_forbidden"})
                    return

            if route == "/shutdown":
                self._send_json(200, {"ok": True})
                self.server.close_all_ws()
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return

            data = self._read_json_body()
            if data is None:
                return

            if route == "/dispatch":
                sid = str(data.get("submission_id") or "").strip()
                target_url = str(data.get("target_url") or "").strip()
                payload = data.get("payload")
                if not sid or not target_url or not isinstance(payload, dict):
                    self._send_json(400, {"ok": False, "error": "missing_dispatch_fields"})
                    return

                meta = {
                    "source_file": str(data.get("source_file") or "").strip(),
                    "workspace_root": str(data.get("workspace_root") or "").strip(),
                    "auto_archive": bool(data.get("auto_archive", False)),
                    "log_path": str(data.get("log_path") or "").strip() or None,
                    "log_entry": data.get("log_entry") if isinstance(data.get("log_entry"), dict) else None,
                }
                self.server.store_pending_job(sid, target_url, payload, meta=meta)
                ws_ok = self.server.dispatch_via_ws(sid, target_url, payload, timeout=1.5)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "mode": "ws_background" if ws_ok else "fallback_open",
                    },
                )
                return

            if route == "/cancel":
                sid = str(data.get("submission_id") or "").strip()
                if not sid:
                    self._send_json(400, {"ok": False, "error": "missing_submission_id"})
                    return
                cancelled = self.server.cancel_pending_job(sid)
                self._send_json(200, {"ok": True, "cancelled": cancelled})
                return

            if route == "/job/ack":
                sid = str(data.get("submission_id") or "").strip()
                acked = self.server.ack_pending_job(sid) if sid else False
                self._send_json(200, {"ok": True, "acked": acked})
                return

            if route == "/status":
                sid = str(data.get("submission_id") or "").strip()
                status_text = str(data.get("status_text") or "").strip()
                compiler_label = str(data.get("compiler_label") or "").strip()
                sub_url = str(data.get("submission_url") or "").strip()
                remote_id = str(data.get("remote_run_id") or "").strip()
                if not sid or (not status_text and not compiler_label and not remote_id and not sub_url):
                    self._send_json(400, {"ok": False, "error": "missing_fields"})
                    return

                action_req = data.get("action_required")
                if action_req is not None:
                    action_req = bool(action_req)

                is_submitted = bool(
                    data.get("submitted")
                    or remote_id
                    or submit_helpers.is_real_submission_url(sub_url)
                )
                if is_submitted:
                    self.server.ensure_logged_submitted(
                        sid,
                        submission_url=sub_url,
                        remote_run_id=remote_id,
                        compiler_label=compiler_label,
                    )

                self.server.update_status(
                    sid,
                    is_final=False,
                    status_text=status_text,
                    compiler_label=compiler_label,
                    action_required=action_req,
                    submitted=True if is_submitted else None,
                    detail=str(data.get("detail") or "").strip(),
                    submission_url=sub_url,
                    remote_run_id=remote_id,
                )
                self._send_json(200, {"ok": True})
                return

            if route != "/verdict":
                self._send_json(404, {"ok": False, "error": "not_found"})
                return

            raw_verdict = str(data.get("verdict") or "").strip()
            if not raw_verdict:
                self._send_json(400, {"ok": False, "error": "missing_verdict"})
                return
            if bool(data.get("is_ac")) and not update_log.is_pretest_verdict(raw_verdict):
                raw_verdict = "AC"

            sid = str(data.get("submission_id") or "").strip()
            sub_url = str(data.get("submission_url") or "").strip()
            remote_id = str(data.get("remote_run_id") or "").strip()
            runtime = str(data.get("runtime") or "").strip()
            memory = str(data.get("memory") or "").strip()
            compiler_label = str(data.get("compiler_label") or "").strip()
            detail = str(data.get("detail") or "").strip()
            keep_open = bool(data.get("keep_open"))
            has_remote_ref = bool(remote_id or submit_helpers.is_real_submission_url(sub_url))
            pre_submit = bool(data.get("pre_submit")) or (
                update_log.is_pre_submit_failure_verdict(raw_verdict) and not has_remote_ref
            )

            job_meta = self.server.get_job_meta(sid) if sid else {}
            job_payload = self.server.get_pending_job(submission_id=sid, ack=True) if sid else None
            effective_log_path = job_meta.get("log_path") or self.server.log_path
            code_hash = (job_payload or {}).get("code_hash") or str(data.get("code_hash") or "").strip() or None

            result = None
            if not pre_submit:
                base_entry = job_meta.get("log_entry")
                if isinstance(base_entry, dict) and base_entry.get("submission_id"):
                    result = update_log.upsert_submission_entry(
                        base_entry,
                        verdict=raw_verdict,
                        notes=data.get("notes"),
                        submission_url=sub_url or None,
                        remote_run_id=remote_id or None,
                        code_hash=code_hash,
                        compiler=compiler_label or None,
                        detail=detail or None,
                        runtime=runtime or None,
                        memory=memory or None,
                        normalize=True,
                        log_path=effective_log_path,
                    )
                else:
                    result = update_log.update_submission_entry(
                        verdict=raw_verdict,
                        notes=data.get("notes"),
                        file_filter=data.get("file"),
                        submission_id=sid or None,
                        timestamp=data.get("timestamp"),
                        platform=data.get("platform"),
                        submission_url=sub_url or None,
                        remote_run_id=remote_id or None,
                        code_hash=code_hash,
                        compiler=compiler_label or None,
                        detail=detail or None,
                        runtime=runtime or None,
                        memory=memory or None,
                        normalize=True,
                        prefer_pending=True,
                        log_path=effective_log_path,
                    )

            normalized = result["entry"].get("verdict") if result else update_log.normalize_verdict(raw_verdict)
            archived_rel = None
            if not pre_submit and update_log.is_ac_verdict(normalized) and job_meta.get("auto_archive"):
                archived_rel = submit_helpers.archive_solved_file(
                    job_meta.get("source_file"),
                    job_meta.get("workspace_root"),
                    log_path=effective_log_path,
                    submission_id=sid or None,
                )

            if sid:
                self.server.update_status(
                    sid,
                    is_final=True,
                    status_text=normalized,
                    verdict=normalized,
                    compiler_label=compiler_label,
                    detail=detail,
                    action_required=False,
                    submitted=not pre_submit,
                    keep_open=keep_open,
                    submission_url=sub_url,
                    remote_run_id=remote_id,
                    runtime=runtime,
                    memory=memory,
                    archived_path=archived_rel or "",
                )
                if not keep_open:
                    self.server.send_ws_command({"type": "close_tab", "submission_id": sid})

            self._send_json(
                200,
                {
                    "ok": True,
                    "updated": bool(result),
                    "index": result["index"] if result else None,
                    "verdict": normalized,
                    "archived_path": archived_rel,
                },
            )

        def log_message(self, format, *args):
            pass


    class VerdictHTTPServer(http.server.ThreadingHTTPServer):
        allow_reuse_address = True
        daemon_threads = True

        def __init__(self, server_address, handler_class, idle_timeout=VERDICT_DAEMON_IDLE_TIMEOUT, log_path=None):
            self.idle_timeout = float(idle_timeout)
            self.log_path = log_path
            self.last_activity = time.monotonic()
            self._activity_lock = threading.Lock()
            self._state_cond = threading.Condition()
            self._states = {}
            self._jobs_lock = threading.Lock()
            self._jobs = {}
            self._latest_job_id = None
            self._ws_lock = threading.Lock()
            self._ws_clients = []
            self._tab_ack_cond = threading.Condition()
            self._tab_opened_ids = set()
            super().__init__(server_address, handler_class)

        def touch_activity(self):
            with self._activity_lock:
                self.last_activity = time.monotonic()

        def is_idle_expired(self):
            with self._activity_lock:
                return (time.monotonic() - self.last_activity) >= self.idle_timeout

        def _prune_old_states_locked(self, now):
            stale = [k for k, v in self._states.items() if (now - v.get("updated_at", 0)) > 3600]
            for k in stale:
                del self._states[k]

        def _prune_old_jobs_locked(self, now):
            stale = [k for k, v in self._jobs.items() if (now - v.get("created_at", 0)) > 3600]
            for k in stale:
                del self._jobs[k]
            if self._latest_job_id in stale:
                self._latest_job_id = None

        def store_pending_job(self, submission_id, target_url, payload, meta=None):
            now = time.monotonic()
            with self._jobs_lock:
                self._prune_old_jobs_locked(now)
                self._jobs[submission_id] = {
                    "submission_id": submission_id,
                    "target_url": target_url,
                    "payload": payload,
                    "meta": dict(meta or {}),
                    "acked": False,
                    "submitted": False,
                    "logged": False,
                    "created_at": now,
                }
                self._latest_job_id = submission_id

        def get_job_meta(self, submission_id):
            with self._jobs_lock:
                job = self._jobs.get(submission_id)
                return dict(job.get("meta") or {}) if job else {}

        def get_pending_job(self, submission_id=None, ack=False):
            with self._jobs_lock:
                self._prune_old_jobs_locked(time.monotonic())
                job = None
                if submission_id:
                    job = self._jobs.get(submission_id)
                elif self._latest_job_id:
                    candidate = self._jobs.get(self._latest_job_id)
                    if candidate and not candidate.get("acked"):
                        job = candidate
                if not job:
                    return None
                if ack:
                    job["acked"] = True
                return dict(job["payload"])

        def ack_pending_job(self, submission_id):
            with self._jobs_lock:
                job = self._jobs.get(submission_id)
                if not job:
                    return False
                job["acked"] = True
                return True

        def ensure_logged_submitted(self, submission_id, *, submission_url="", remote_run_id="", compiler_label=""):
            """Upsert PENDING entry in submissions.json once OJ confirms receipt."""
            log_entry = None
            effective_log_path = self.log_path
            with self._jobs_lock:
                job = self._jobs.get(submission_id)
                if not job:
                    return False
                job["submitted"] = True
                job["acked"] = True
                meta = job.get("meta") or {}
                log_entry = meta.get("log_entry")
                if meta.get("log_path"):
                    effective_log_path = meta["log_path"]
                already_logged = bool(job.get("logged"))
                job["logged"] = True

            if not isinstance(log_entry, dict):
                return False

            # Always upsert so remote_run_id / submission_url / compiler stay fresh if they arrive on a later status tick
            if (not already_logged) or submission_url or remote_run_id or compiler_label:
                try:
                    update_log.upsert_submission_entry(
                        log_entry,
                        submission_url=submission_url or None,
                        remote_run_id=remote_run_id or None,
                        compiler=compiler_label or None,
                        log_path=effective_log_path,
                    )
                except Exception:
                    return False
            return True

        def cancel_pending_job(self, submission_id):
            """Cancel a pre-submission job cleanly without writing anything to submissions.json."""
            with self._jobs_lock:
                job = self._jobs.get(submission_id)
                if job and job.get("submitted"):
                    return False
                if job:
                    job["acked"] = True
                    del self._jobs[submission_id]
                    if self._latest_job_id == submission_id:
                        self._latest_job_id = None

            self.update_status(
                submission_id,
                is_final=True,
                status_text="Cancelled",
                verdict="CANCELLED",
                action_required=False,
                submitted=False,
            )
            self.send_ws_command({"type": "cancel_job", "submission_id": submission_id})
            return True

        def register_ws_client(self, client):
            with self._ws_lock:
                self._ws_clients = [c for c in self._ws_clients if not c.closed]
                self._ws_clients.append(client)

        def unregister_ws_client(self, client):
            with self._ws_lock:
                self._ws_clients = [c for c in self._ws_clients if c is not client and not c.closed]

        def ws_client_count(self):
            with self._ws_lock:
                self._ws_clients = [c for c in self._ws_clients if not c.closed]
                return len(self._ws_clients)

        def ping_ws_clients(self):
            """Send lightweight WS ping frames to keep MV3 service worker connected without resetting idle timer."""
            with self._ws_lock:
                clients = [c for c in self._ws_clients if not c.closed]
                self._ws_clients = clients
            for c in clients:
                c.send_ping(b"hb")

        def close_all_ws(self):
            with self._ws_lock:
                clients = list(self._ws_clients)
                self._ws_clients.clear()
            for c in clients:
                c.close()

        def handle_ws_message(self, msg):
            self.touch_activity()
            mtype = msg.get("type")
            if mtype == "tab_opened":
                sid = str(msg.get("submission_id") or "").strip()
                if sid:
                    with self._tab_ack_cond:
                        self._tab_opened_ids.add(sid)
                        if len(self._tab_opened_ids) > 256:
                            self._tab_opened_ids.clear()
                            self._tab_opened_ids.add(sid)
                        self._tab_ack_cond.notify_all()
            elif mtype == "status":
                sid = str(msg.get("submission_id") or "").strip()
                status_text = str(msg.get("status_text") or "").strip()
                if sid and status_text:
                    self.update_status(
                        sid,
                        status_text=status_text,
                        action_required=msg.get("action_required"),
                        submission_url=str(msg.get("submission_url") or "").strip(),
                    )

        def dispatch_via_ws(self, submission_id, target_url, payload, timeout=1.5):
            with self._ws_lock:
                clients = [c for c in self._ws_clients if not c.closed]
                self._ws_clients = clients

            if not clients:
                return False

            msg = {
                "type": "submit_job",
                "submission_id": submission_id,
                "target_url": target_url,
                "payload": payload,
            }

            sent = False
            for client in reversed(clients):
                if client.send_json(msg):
                    sent = True
                    break
            if not sent:
                return False

            deadline = time.monotonic() + float(timeout)
            with self._tab_ack_cond:
                while True:
                    if submission_id in self._tab_opened_ids:
                        self._tab_opened_ids.discard(submission_id)
                        return True
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        return False
                    self._tab_ack_cond.wait(timeout=rem)

        def send_ws_command(self, msg):
            with self._ws_lock:
                clients = [c for c in self._ws_clients if not c.closed]
                self._ws_clients = clients
            for client in reversed(clients):
                if client.send_json(msg):
                    return True
            return False

        def update_status(
            self,
            submission_id,
            *,
            is_final=False,
            status_text="",
            verdict="",
            compiler_label="",
            detail="",
            action_required=None,
            submitted=None,
            keep_open=False,
            submission_url="",
            remote_run_id="",
            runtime="",
            memory="",
            archived_path="",
        ):
            now = time.monotonic()
            with self._state_cond:
                self._prune_old_states_locked(now)
                prev = self._states.get(submission_id, {})
                if prev.get("is_final") and not is_final:
                    return dict(prev)

                next_action = prev.get("action_required", False) if action_required is None else bool(action_required)
                next_submitted = prev.get("submitted", False) if submitted is None else bool(prev.get("submitted") or submitted)

                state = {
                    "seq": int(prev.get("seq", 0)) + 1,
                    "is_final": bool(prev.get("is_final") or is_final),
                    "status_text": status_text or prev.get("status_text", ""),
                    "verdict": verdict or prev.get("verdict", ""),
                    "compiler_label": compiler_label or prev.get("compiler_label", ""),
                    "detail": detail or prev.get("detail", ""),
                    "action_required": next_action,
                    "submitted": next_submitted,
                    "keep_open": bool(keep_open or prev.get("keep_open")),
                    "submission_url": submission_url or prev.get("submission_url", ""),
                    "remote_run_id": remote_run_id or prev.get("remote_run_id", ""),
                    "runtime": runtime or prev.get("runtime", ""),
                    "memory": memory or prev.get("memory", ""),
                    "archived_path": archived_path or prev.get("archived_path", ""),
                    "updated_at": now,
                }
                self._states[submission_id] = state
                self._state_cond.notify_all()
                return dict(state)

        def wait_for_status(self, submission_id, since=0, timeout=0.8):
            deadline = time.monotonic() + float(timeout)
            with self._state_cond:
                while True:
                    state = self._states.get(submission_id)
                    if state and (state["seq"] > since or state["is_final"]):
                        return dict(state)
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return dict(state) if state else None
                    self._state_cond.wait(timeout=remaining)



    VerdictRequestHandler.__qualname__ = "VerdictRequestHandler"
    VerdictHTTPServer.__qualname__ = "VerdictHTTPServer"
    g["VerdictRequestHandler"] = VerdictRequestHandler
    g["VerdictHTTPServer"] = VerdictHTTPServer
    return VerdictRequestHandler, VerdictHTTPServer


def __getattr__(name):
    if name in ("VerdictRequestHandler", "VerdictHTTPServer"):
        _init_server_classes()
        return globals()[name]
    if name == "submit_helpers":
        return _get_submit_helpers()
    if name == "update_log":
        return _get_update_log()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

def run_verdict_daemon(port=VERDICT_PORT, idle_timeout=VERDICT_DAEMON_IDLE_TIMEOUT, log_path=None):
    import threading

    handler_cls, server_cls = _init_server_classes()
    server = None
    for attempt in range(8):
        try:
            server = server_cls(
                ("127.0.0.1", int(port)),
                handler_cls,
                idle_timeout=idle_timeout,
                log_path=log_path,
            )
            break
        except OSError:
            if attempt < 7:
                time.sleep(0.08)
    if server is None:
        return

    stop_event = threading.Event()

    def watchdog():
        interval = min(5.0, max(0.1, float(idle_timeout) / 4.0))
        last_ping = time.monotonic()
        while not stop_event.wait(interval):
            now = time.monotonic()
            if server.is_idle_expired():
                server.close_all_ws()
                server.shutdown()
                break
            if (now - last_ping) >= WS_PING_INTERVAL:
                last_ping = now
                server.ping_ws_clients()

    watcher = threading.Thread(target=watchdog, daemon=True)
    watcher.start()
    try:
        with server:
            server.serve_forever(poll_interval=0.25)
    finally:
        stop_event.set()
        server.close_all_ws()


def get_verdict_daemon_info(port=VERDICT_PORT):
    import urllib.request

    url = f"http://127.0.0.1:{int(port)}/health"
    try:
        with urllib.request.urlopen(url, timeout=0.4) as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict) and data.get("service") == "cp-submit-verdict":
                return data
    except Exception:
        pass
    return None


def _request_daemon_shutdown(port=VERDICT_PORT):
    import urllib.request

    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{int(port)}/shutdown",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=0.5):
            pass
    except Exception:
        pass


def _request_job_cancel(port, submission_id):
    import urllib.request

    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{int(port)}/cancel",
            data=json.dumps({"submission_id": submission_id}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=0.8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return bool(data.get("cancelled"))
    except Exception:
        return False


def ensure_verdict_daemon(port=VERDICT_PORT, idle_timeout=VERDICT_DAEMON_IDLE_TIMEOUT, log_path=None):
    import subprocess

    info = get_verdict_daemon_info(port=port)
    if info and int(info.get("protocol", 1)) >= DAEMON_PROTOCOL_VERSION:
        return True

    if info and int(info.get("protocol", 1)) < DAEMON_PROTOCOL_VERSION:
        _request_daemon_shutdown(port=port)
        for _ in range(15):
            if get_verdict_daemon_info(port=port) is None:
                break
            time.sleep(0.05)

    cmd = [
        sys.executable,
        "-B",
        os.path.abspath(__file__),
        "--verdict-daemon",
        "--verdict-port",
        str(int(port)),
        "--idle-timeout",
        str(float(idle_timeout)),
    ]
    if log_path:
        cmd.extend(["--log-file", os.path.abspath(log_path)])

    popen_kwargs = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        detached = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
        new_group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        popen_kwargs["creationflags"] = detached | new_group
    else:
        popen_kwargs["start_new_session"] = True

    try:
        subprocess.Popen(cmd, **popen_kwargs)
    except Exception as exc:
        print(f"❌ Error: could not start verdict daemon: {exc}")
        return False

    for _ in range(25):
        ready = get_verdict_daemon_info(port=port)
        if ready and int(ready.get("protocol", 1)) >= DAEMON_PROTOCOL_VERSION:
            return True
        time.sleep(0.08)

    return get_verdict_daemon_info(port=port) is not None


def dispatch_to_browser(
    port,
    submission_id,
    target_browser_url,
    payload,
    *,
    source_file="",
    workspace_root="",
    auto_archive=False,
    log_path=None,
    log_entry=None,
):
    """Push submit job to connected browser extension WS or fallback silently via OS browser launcher."""
    import urllib.request

    params = {"cp_sid": submission_id}
    if int(port) != VERDICT_PORT:
        params["cp_port"] = str(int(port))
    augmented_url = append_url_query_params(target_browser_url, params)

    body = json.dumps(
        {
            "submission_id": submission_id,
            "target_url": augmented_url,
            "payload": payload,
            "source_file": source_file,
            "workspace_root": workspace_root,
            "auto_archive": bool(auto_archive),
            "log_path": os.path.abspath(log_path) if log_path else "",
            "log_entry": log_entry,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{int(port)}/dispatch",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=3.0) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("mode") == "ws_background":
        return "ws_background", augmented_url
    open_browser_silently(augmented_url)
    return "fallback_open", augmented_url


# --- Formatting & Live Terminal Tracking ---


def format_target_label(platform_name, url_data):
    if platform_name == "codeforces":
        prefix = "CF Gym" if url_data.get("is_gym") else "CF"
        return f"{prefix} {url_data.get('contest_id', '')}{url_data.get('problem_index', '')}".strip()
    if platform_name == "cses":
        return f"CSES {url_data.get('task_id', '')}".strip()
    if platform_name == "toph":
        return f"Toph {url_data.get('problem_slug', '')}".strip()
    if platform_name == "vjudge":
        if url_data.get("type") == "contest":
            return f"VJudge {url_data.get('contest_id', '')}#{url_data.get('problem_index', '')}"
        return f"VJudge {url_data.get('id', '')}".strip()
    if platform_name == "lightoj":
        return f"LightOJ {url_data.get('problem_slug', '')}".strip()
    if platform_name == "atcoder":
        return f"AtCoder {url_data.get('task_id') or url_data.get('contest_id', '')}".strip()
    if platform_name == "dmoj":
        return f"DMOJ {url_data.get('problem_code', '')}".strip()
    if platform_name == "spoj":
        return f"SPOJ {url_data.get('problem_code', '')}".strip()
    if platform_name == "generic":
        site = url_data.get("site") or url_data.get("host") or "OJ"
        pid = url_data.get("problem_id") or ""
        return f"{site} {pid}".strip()
    return platform_name.capitalize()


def build_attempt_line(context):
    num = int(context.get("attempt_number") or 1)
    bits = []
    if context.get("prev_summary"):
        bits.append(context["prev_summary"])
    if context.get("cf_prior_status"):
        bits.append(context["cf_prior_status"])
    if bits:
        return f"#{num} ({' • '.join(bits)})"
    return f"#{num}"


def confirm_pre_submit_warnings(code, context, force=False, is_tty=True):
    """Warn cleanly on empty file, identical re-submission, or unguarded freopen."""
    submit_helpers = _get_submit_helpers()
    if not str(code or "").strip():
        print("❌ Error: Source file is empty; nothing submitted.")
        return False

    warnings = []
    if context.get("hash_match_info"):
        warnings.append(f"Identical to {context['hash_match_info']} — code unchanged")

    unguarded, line_no = submit_helpers.has_unguarded_freopen(code)
    if unguarded:
        warnings.append(f"Unguarded freopen() at line {line_no} (outside #ifdef LOCAL / #ifndef ONLINE_JUDGE)")

    for macro_name, m_line in submit_helpers.find_unstubbed_debug_macros(code):
        warnings.append(
            f"Unstubbed '{macro_name}()' at line {m_line} — will CE on OJ (remove it or add #else stubs via 'dbgstubs')"
        )

    if not warnings or force:
        return True

    for msg in warnings:
        tag = f"  {'Warning':<{submit_helpers.LABEL_WIDTH}} : "
        body = f"\033[1;33m{msg}\033[0m" if is_tty else msg
        print(f"{tag}{body}", flush=True)

    if not (is_tty and sys.stdin.isatty()):
        print(f"  {'Status':<{submit_helpers.LABEL_WIDTH}} : Aborted (pass --force to override)", flush=True)
        return False

    try:
        ans = input(f"  {'Continue?':<{submit_helpers.LABEL_WIDTH}} : Submit anyway? [y/N]: ")
    except (EOFError, KeyboardInterrupt):
        print("")
        print(f"  {'Status':<{submit_helpers.LABEL_WIDTH}} : Cancelled (nothing submitted)", flush=True)
        return False

    if ans.strip().lower() not in ("y", "yes"):
        print(f"  {'Status':<{submit_helpers.LABEL_WIDTH}} : Cancelled (nothing submitted)", flush=True)
        return False

    print("", flush=True)
    return True


def watch_submission_terminal(
    *,
    view,
    submission_id,
    port,
    clean_problem_url,
    prob_meta,
    context,
    platform_name,
    url_data,
    start_time,
    max_wait=300.0,
    target_file="",
    workspace_root="",
    log_file=None,
    auto_archive=False,
):
    import urllib.parse
    import urllib.request

    submit_helpers = _get_submit_helpers()
    update_log = _get_update_log()

    frames = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    spin_idx = 0
    seq = 0
    current_status = "Opening background tab..."
    is_warning = False
    is_submitted = False
    last_sub_url = ""

    stall_limit = float(max_wait)
    hard_cap = max(stall_limit, 600.0)
    last_progress = time.monotonic()
    hard_deadline = start_time + hard_cap

    try:
        with submit_helpers.TerminalEchoGuard(enabled=view.is_tty):
            while True:
                now = time.monotonic()
                remaining = min(hard_deadline - now, stall_limit - (now - last_progress))
                if remaining <= 0:
                    break

                base_slice = 0.14 if view.is_tty else 0.8
                wait_slice = max(0.05, min(base_slice, remaining))
                url = f"http://127.0.0.1:{int(port)}/status?id={urllib.parse.quote(submission_id)}&since={seq}&wait={wait_slice}"
                try:
                    with urllib.request.urlopen(url, timeout=2.0) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                except Exception:
                    data = {}
                    time.sleep(min(0.2, wait_slice))

                elapsed = time.monotonic() - start_time

                if data.get("found"):
                    new_seq = int(data.get("seq", seq))
                    if new_seq > seq:
                        seq = new_seq
                        last_progress = time.monotonic()

                    if data.get("submitted"):
                        is_submitted = True
                    if data.get("submission_url"):
                        last_sub_url = data["submission_url"]
                        if submit_helpers.is_real_submission_url(last_sub_url, clean_problem_url):
                            is_submitted = True
                    if data.get("status_text"):
                        current_status = data["status_text"]
                    is_warning = bool(data.get("action_required"))

                    view.promote_dynamic_fields(
                        compiler_label=data.get("compiler_label") or "",
                        sub_url=last_sub_url,
                        clean_problem_url=clean_problem_url,
                    )

                    if data.get("is_final"):
                        raw_verdict = data.get("verdict") or current_status
                        raw_detail = data.get("detail") or ""
                        verdict_label, detail_label = submit_helpers.format_verdict_display(raw_verdict, raw_detail)

                        is_ac = update_log.is_ac_verdict(raw_verdict)
                        is_pretest = update_log.is_pretest_verdict(raw_verdict)

                        rt = data.get("runtime") or ""
                        mem = data.get("memory") or ""
                        if rt or mem:
                            metrics_str = submit_helpers.format_verdict_metrics(
                                rt,
                                mem,
                                elapsed,
                                time_limit_ms=prob_meta.get("time_limit_ms"),
                                memory_limit_mb=prob_meta.get("memory_limit_mb"),
                                warn_limits=(is_ac or is_pretest),
                            )
                        else:
                            metrics_str = ""
                            if not is_ac and "wait)" not in verdict_label:
                                verdict_label = f"{verdict_label}  ({elapsed:.1f}s wait)"
                            elif is_ac:
                                metrics_str = f"{elapsed:.1f}s wait"

                        post_ac_rows = (
                            submit_helpers.format_post_ac_lines(context, platform_name, url_data)
                            if is_ac
                            else None
                        )
                        if is_ac:
                            archived_rel = data.get("archived_path") or ""
                            if not archived_rel and auto_archive:
                                archived_rel = (
                                    submit_helpers.archive_solved_file(
                                        target_file,
                                        workspace_root,
                                        log_path=log_file,
                                        submission_id=submission_id,
                                    )
                                    or ""
                                )
                            if archived_rel:
                                post_ac_rows = list(post_ac_rows or [])
                                post_ac_rows.append(("Archived", archived_rel))

                        fallback_link = (
                            last_sub_url
                            if submit_helpers.is_real_submission_url(last_sub_url, clean_problem_url)
                            else ""
                        )

                        view.finish_verdict(
                            verdict=verdict_label,
                            is_ac=is_ac,
                            is_pretest=is_pretest,
                            metrics_str=metrics_str,
                            detail_str=detail_label,
                            fallback_link=fallback_link,
                            post_ac_rows=post_ac_rows,
                        )
                        return
                elif seq == 0 and elapsed >= 6.0:
                    current_status = "Waiting on browser extension — ensure browser is open & extension reloaded"
                    is_warning = True

                spinner = frames[spin_idx % len(frames)]
                spin_idx += 1
                view.update_spinner(spinner, current_status, elapsed, warning=is_warning)

        fallback_link = (
            last_sub_url
            if submit_helpers.is_real_submission_url(last_sub_url, clean_problem_url)
            else ""
        )
        if not is_submitted:
            _request_job_cancel(port, submission_id)
            view.finish_timeout_or_interrupt("Timed out before submission (nothing submitted)")
        else:
            view.finish_timeout_or_interrupt(
                "Timed out waiting for final verdict (still tracking in background)",
                fallback_link=fallback_link,
            )
    except KeyboardInterrupt:
        fallback_link = (
            last_sub_url
            if submit_helpers.is_real_submission_url(last_sub_url, clean_problem_url)
            else ""
        )
        if not is_submitted:
            _request_job_cancel(port, submission_id)
            view.finish_timeout_or_interrupt("Cancelled (nothing submitted)")
        else:
            view.finish_timeout_or_interrupt(
                "Detached (tracking continues in background)",
                fallback_link=fallback_link,
            )


def main():
    import argparse

    _get_submit_helpers().enable_windows_console()

    parser = argparse.ArgumentParser(description="Submit code natively to multiple platforms.")
    parser.add_argument("file", nargs="?", help="Path to your active source file")
    parser.add_argument("--verdict-daemon", action="store_true", help="Run detached local HTTP/WS receiver for OJ verdicts")
    parser.add_argument("--verdict-port", type=int, default=VERDICT_PORT, help="Local port for verdict receiver")
    parser.add_argument("--idle-timeout", type=float, default=VERDICT_DAEMON_IDLE_TIMEOUT, help="Daemon idle shutdown timeout (seconds)")
    parser.add_argument("--log-file", type=str, default=None, help="Override path to submissions.json")
    parser.add_argument("--no-wait", action="store_true", help="Return right after browser handoff without streaming live status")
    parser.add_argument("--wait-timeout", type=float, default=300.0, help="Max inactivity seconds while waiting for live verdict updates")
    parser.add_argument("-f", "--force", action="store_true", help="Skip duplicate-code / unguarded freopen warnings")
    args = parser.parse_args()

    if args.verdict_daemon:
        run_verdict_daemon(port=args.verdict_port, idle_timeout=args.idle_timeout, log_path=args.log_file)
        sys.exit(0)

    if not args.file:
        parser.error("the following arguments are required: file")

    target_file = args.file
    if not os.path.exists(target_file):
        print(f"❌ Error: Source file {target_file} not found.")
        sys.exit(1)

    prob_meta = read_problem_metadata(target_file)
    url = prob_meta.get("url", "").strip()
    handler = get_platform_handler(url)
    if not handler:
        print(f"❌ Error: Unsupported platform URL: {url}")
        sys.exit(1)

    url_data = handler.parse_url(url)
    if not url_data:
        print(f"❌ Error: Could not parse URL data for platform {handler.name}: {url}")
        sys.exit(1)

    config = load_config()
    ext = os.path.splitext(target_file)[1].lower()
    is_generic = bool(getattr(handler, "is_generic", False))
    compiler_id = "auto"
    if not is_generic:
        if handler.name not in config or ext not in config[handler.name]:
            print(f"❌ Error: Compiler ID for platform '{handler.name}' and extension '{ext}' not found in config.json.")
            sys.exit(1)
        compiler_id = config[handler.name][ext]
    with open(target_file, "r", encoding="utf-8") as f:
        code = f.read()

    from datetime import datetime

    submit_helpers = _get_submit_helpers()
    update_log = _get_update_log()

    timestamp = datetime.now().isoformat()
    submission_id = f"{int(time.time() * 1000)}_{os.getpid()}"
    file_base = os.path.basename(target_file)
    code_hash = submit_helpers.source_sha256(code)
    target_label = format_target_label(handler.name, url_data)
    target_browser_url = handler.get_browser_url(url_data)
    is_tty = sys.stdout.isatty()

    workspace_root = submit_helpers.find_workspace_root(target_file)
    effective_log_file = (
        os.path.abspath(args.log_file)
        if args.log_file
        else os.path.join(workspace_root, "data", "submissions.json")
    )
    existing_logs = update_log.load_logs(exit_on_empty=False, log_path=effective_log_file)
    context = submit_helpers.inspect_history_and_archive(
        platform=handler.name,
        url_data=url_data,
        file_base=file_base,
        code_hash=code_hash,
        prob_meta=prob_meta,
        logs=existing_logs,
        workspace_root=workspace_root,
    )

    prob_title = prob_meta.get("name") or (context.get("db_row") or {}).get("problem_title") or ""
    header_title = submit_helpers.format_problem_header(target_label, prob_title)
    limits_str = submit_helpers.format_limits(
        prob_meta.get("time_limit_ms"),
        prob_meta.get("memory_limit_mb"),
        interactive=prob_meta.get("interactive"),
    )
    attempt_line = build_attempt_line(context)

    view = submit_helpers.TerminalSubmissionView(is_tty=is_tty)
    view.print_header(
        title=header_title,
        file_base=file_base,
        limits_str=limits_str,
        attempt_text=attempt_line,
        problem_url=url,
        prev_note=context.get("prev_note") or "",
    )

    if not confirm_pre_submit_warnings(code, context, force=args.force, is_tty=is_tty):
        sys.exit(0)

    auto_archive = bool(config.get("auto_archive", True))

    if is_generic:
        copied, clip_tool = submit_helpers.copy_to_clipboard(code)
        open_browser_silently(target_browser_url)
        view.print_detail_row("Mode", "Universal CPH fallback (clipboard + browser)")
        if copied:
            nbytes = len(code.encode("utf-8"))
            view.print_detail_row("Clipboard", f"Copied ({nbytes} bytes via {clip_tool})")
        else:
            view.print_detail_row("Clipboard", "Copy failed — paste manually from file", "1;33")

        if not args.no_wait and is_tty and sys.stdin.isatty():
            try:
                raw_v = input(
                    f"  {'Verdict?':<{submit_helpers.LABEL_WIDTH}} : "
                    "Paste & submit in browser, then type verdict [AC/WA/TLE/RE/CE] or Enter to skip: "
                )
            except (EOFError, KeyboardInterrupt):
                print("")
                view.finish_timeout_or_interrupt("Skipped logging (log later via update_log.py)")
                sys.exit(0)

            raw_v = raw_v.strip()
            if not raw_v:
                view.finish_timeout_or_interrupt("Skipped logging (log later via update_log.py)")
                sys.exit(0)

            norm_v = update_log.normalize_verdict(raw_v)
            base_entry = {
                "submission_id": submission_id,
                "timestamp": timestamp,
                "file": file_base,
                "platform": handler.name,
                "url_data": url_data,
                "verdict": norm_v,
                "code_hash": code_hash,
            }
            update_log.upsert_submission_entry(
                base_entry,
                verdict=norm_v,
                code_hash=code_hash,
                normalize=True,
                log_path=effective_log_file,
            )
            is_ac = update_log.is_ac_verdict(norm_v)
            is_pretest = update_log.is_pretest_verdict(norm_v)
            verdict_label, detail_label = submit_helpers.format_verdict_display(norm_v, "")
            post_ac_rows = submit_helpers.format_post_ac_lines(context, handler.name, url_data) if is_ac else None
            if is_ac and auto_archive:
                archived_rel = submit_helpers.archive_solved_file(
                    os.path.abspath(target_file),
                    workspace_root,
                    log_path=effective_log_file,
                    submission_id=submission_id,
                )
                if archived_rel:
                    post_ac_rows = list(post_ac_rows or [])
                    post_ac_rows.append(("Archived", archived_rel))
            view.finish_verdict(
                verdict=verdict_label,
                is_ac=is_ac,
                is_pretest=is_pretest,
                detail_str=detail_label,
                post_ac_rows=post_ac_rows,
            )
        else:
            view.finish_timeout_or_interrupt("Opened in browser (code copied to clipboard)")
        sys.exit(0)

    start_time = time.monotonic()
    daemon_ready = ensure_verdict_daemon(
        port=args.verdict_port,
        idle_timeout=args.idle_timeout,
        log_path=effective_log_file,
    )
    if not daemon_ready:
        print("❌ Error: Local verdict daemon failed to start; nothing submitted.")
        sys.exit(1)

    dynamic_payload = {
        "platform": handler.name,
        "url_data": url_data,
        "code": code,
        "code_hash": code_hash,
        "compiler_id": compiler_id,
        "file_ext": ext,
        "submission_id": submission_id,
        "timestamp": timestamp,
        "file": file_base,
        "verdict_port": int(args.verdict_port),
    }

    log_entry_template = {
        "submission_id": submission_id,
        "timestamp": timestamp,
        "file": file_base,
        "platform": handler.name,
        "url_data": url_data,
        "verdict": "PENDING",
        "code_hash": code_hash,
    }

    view.update_spinner("⠋", "Opening background tab...", 0.0)
    try:
        dispatch_to_browser(
            args.verdict_port,
            submission_id,
            target_browser_url,
            dynamic_payload,
            source_file=os.path.abspath(target_file),
            workspace_root=workspace_root,
            auto_archive=auto_archive,
            log_path=effective_log_file,
            log_entry=log_entry_template,
        )
    except Exception as exc:
        view.finish_timeout_or_interrupt(f"Failed to dispatch submission: {exc}")
        sys.exit(1)

    if not args.no_wait:
        watch_submission_terminal(
            view=view,
            submission_id=submission_id,
            port=args.verdict_port,
            clean_problem_url=url,
            prob_meta=prob_meta,
            context=context,
            platform_name=handler.name,
            url_data=url_data,
            start_time=start_time,
            max_wait=args.wait_timeout,
            target_file=os.path.abspath(target_file),
            workspace_root=workspace_root,
            log_file=effective_log_file,
            auto_archive=auto_archive,
        )
    else:
        view.finish_timeout_or_interrupt("Handed off to browser")


if __name__ == "__main__":
    main()
