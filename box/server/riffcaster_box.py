#!/usr/bin/env python3
"""Riffcaster Box server.

Serves the game to the TV (http://localhost) and to phones on the same Wi-Fi, and gives the game a song library:
  * songs on any plugged-in USB stick (mounted read-only under /media/riffcaster/<name>)
  * songs uploaded from a phone at http://<box>/add (saved in the box's own library folder)

Python standard library only, so it runs on Raspberry Pi OS, Debian and Ubuntu with nothing extra installed.

Routes
  GET  /                    the game (index.html) with the box helper script added
  GET  /add                 phone page: add songs, delete uploaded songs, join home Wi-Fi
  GET  /box/box.js          the helper script the TV loads (song library, QR codes, local band server)
  GET  /box/vendor/<file>   offline copies of PeerJS, the QR library and the fonts (fetched by setup-box.sh)
  GET  /box/api/info        addresses phones can use, hotspot details, whether the local band server is up
  GET  /box/api/songs       every song the box can see
  GET  /box/song/<id>       one song's audio
  GET/PUT /box/api/chart/<k> remembered song analysis (timings and pitches, no audio) so a song is only analysed once
  PUT  /box/api/upload      add one song (raw body, file name in ?name=)
  POST /box/api/delete      remove an uploaded song {"id": ...}
  POST /box/api/wifi        join a Wi-Fi network {"ssid": ..., "password": ...}  (needs NetworkManager)

Copyright guardrail: songs stay on the box. Nothing here talks to the internet.
"""
import argparse
import base64
import json
import mimetypes
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AUDIO_EXT = {'.mp3', '.ogg', '.oga', '.opus', '.wav', '.flac', '.m4a', '.aac', '.webm'}
MAX_UPLOAD = 300 * 1024 * 1024          # 300 MB per song is far more than any real track
MAX_SCAN_FILES = 20000
MAX_CHART = 64 * 1024 * 1024           # one song's analysis is a few MB
MAX_DEPTH = 8
HERE = os.path.dirname(os.path.abspath(__file__))

# CDN files the game asks for, swapped for the box's offline copies when those exist
VENDOR_SWAPS = [
    ('https://cdn.jsdelivr.net/npm/peerjs@1.5.4/dist/peerjs.min.js', 'peerjs.min.js'),
    ('https://cdn.jsdelivr.net/npm/qrcode-generator@1.4.4/qrcode.js', 'qrcode.js'),
]
FONT_RE = re.compile(r"https://fonts\.googleapis\.com/css2\?[^'\")]+")

mimetypes.add_type('audio/flac', '.flac')
mimetypes.add_type('audio/mp4', '.m4a')
mimetypes.add_type('audio/aac', '.aac')
mimetypes.add_type('audio/ogg', '.opus')
mimetypes.add_type('text/javascript', '.js')


def b64(s):
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip('=')


def unb64(s):
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4)).decode()


def pretty(name):
    """'01 - AC_DC - Back In Black.mp3' -> ('AC/DC'?, 'Back In Black'). Best effort, filenames only."""
    stem = os.path.splitext(name)[0].replace('_', ' ')
    stem = re.sub(r'^\s*\d{1,3}\s*[-.)]\s*', '', stem).strip()
    if ' - ' in stem:
        artist, title = stem.split(' - ', 1)
        return artist.strip(), title.strip()
    return '', stem


class Library:
    def __init__(self, songs_dir, media_dir):
        self.songs_dir = os.path.realpath(songs_dir)
        self.media_dir = os.path.realpath(media_dir)
        os.makedirs(self.songs_dir, exist_ok=True)
        self.lock = threading.Lock()
        self.cache = None
        self.cache_at = 0

    def roots(self):
        """(source id, label, path) for the uploaded library and each mounted USB stick."""
        out = [('lib', 'Uploaded from phones', self.songs_dir)]
        if os.path.isdir(self.media_dir):
            sticks = []
            for d in sorted(os.listdir(self.media_dir)):
                p = os.path.join(self.media_dir, d)
                try:
                    if os.path.ismount(p) or (os.path.isdir(p) and os.listdir(p)):
                        sticks.append((d, p))
                except OSError:
                    pass                       # stick pulled out mid-scan
            for i, (d, p) in enumerate(sticks):
                out.append(('usb:' + d, 'USB stick' + (f' {i + 1}' if len(sticks) > 1 else ''), p))
        return out

    def scan(self, force=False):
        with self.lock:
            if not force and self.cache is not None and time.time() - self.cache_at < 3:
                return self.cache
            songs, count = [], 0
            for src, label, root in self.roots():
                for dirpath, dirnames, files in os.walk(root, onerror=lambda e: None):
                    depth = dirpath[len(root):].count(os.sep)
                    dirnames[:] = sorted(d for d in dirnames if not d.startswith('.') and depth < MAX_DEPTH)
                    for f in sorted(files):
                        if f.startswith('.') or os.path.splitext(f)[1].lower() not in AUDIO_EXT:
                            continue
                        full = os.path.join(dirpath, f)
                        rel = os.path.relpath(full, root)
                        try:
                            size = os.path.getsize(full)
                        except OSError:
                            continue
                        if size < 20000:          # skip tiny clips and macOS ._ junk
                            continue
                        artist, title = pretty(f)
                        folder = os.path.dirname(rel)
                        songs.append({'id': b64(src + '\n' + rel), 'source': src, 'sourceLabel': label,
                                      'file': f, 'folder': folder, 'artist': artist or (os.path.basename(folder) if folder else ''),
                                      'title': title, 'size': size, 'deletable': src == 'lib'})
                        count += 1
                        if count >= MAX_SCAN_FILES:
                            break
                    if count >= MAX_SCAN_FILES:
                        break
            self.cache, self.cache_at = songs, time.time()
            return songs

    def resolve(self, song_id):
        """Song id -> absolute path, refusing anything outside the library and USB folders."""
        try:
            src, rel = unb64(song_id).split('\n', 1)
        except Exception:
            return None, None
        root = dict((s, p) for s, _, p in self.roots()).get(src)
        if not root:
            return None, None
        full = os.path.realpath(os.path.join(root, rel))
        if not full.startswith(os.path.realpath(root) + os.sep) or not os.path.isfile(full):
            return None, None
        return full, src

    def safe_name(self, name):
        name = os.path.basename(name or '').strip().replace('\x00', '')
        name = re.sub(r'[\\/:*?"<>|\r\n\t]+', ' ', name).strip(' .')
        stem, ext = os.path.splitext(name)
        if ext.lower() not in AUDIO_EXT or not stem:
            return None
        stem = stem[:120]
        cand, n = stem + ext.lower(), 2
        while os.path.exists(os.path.join(self.songs_dir, cand)):
            cand, n = f'{stem} ({n}){ext.lower()}', n + 1
        return cand

    def free_bytes(self):
        try:
            return shutil.disk_usage(self.songs_dir).free
        except OSError:
            return 0


def prune_charts(folder, keep_bytes=2 * 1024 ** 3):
    """Keep the chart memory under ~2 GB by forgetting the songs played longest ago."""
    try:
        files = [os.path.join(folder, f) for f in os.listdir(folder) if f.endswith('.json')]
        files.sort(key=lambda f: os.path.getatime(f), reverse=True)
        total = 0
        for f in files:
            total += os.path.getsize(f)
            if total > keep_bytes:
                os.remove(f)
    except OSError:
        pass


def lan_addresses():
    """IPv4 addresses phones could reach. Uses `ip` when present, falls back to a UDP socket trick."""
    ips = []
    try:
        out = subprocess.run(['ip', '-4', '-o', 'addr', 'show', 'scope', 'global'],
                             capture_output=True, text=True, timeout=2).stdout
        for line in out.splitlines():
            m = re.search(r'^\d+:\s+(\S+)\s+inet\s+([\d.]+)/', line)
            if m and not m.group(1).startswith(('docker', 'veth', 'br-')):
                ips.append({'iface': m.group(1), 'ip': m.group(2)})
    except Exception:
        pass
    if not ips:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(('10.255.255.255', 1))
            ips.append({'iface': '?', 'ip': s.getsockname()[0]})
            s.close()
        except Exception:
            pass
    # the box's own hotspot (10.42.0.1 with NetworkManager) first: phones on it can't reach anything else
    ips.sort(key=lambda a: (not a['ip'].startswith('10.42.'), a['iface'].startswith('e')))
    return ips


def port_open(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.3):
            return True
    except OSError:
        return False


class Handler(BaseHTTPRequestHandler):
    server_version = 'RiffcasterBox/1'
    protocol_version = 'HTTP/1.1'

    # ---------- helpers ----------
    def log_message(self, fmt, *args):
        if self.server.verbose:
            super().log_message(fmt, *args)

    def send_bytes(self, data, ctype, status=200, extra=None):
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(data)

    def send_json(self, obj, status=200):
        self.send_bytes(json.dumps(obj).encode(), 'application/json', status)

    def fail(self, status, msg):
        self.send_json({'error': msg}, status)

    def read_json(self, limit=64 * 1024):
        n = int(self.headers.get('Content-Length') or 0)
        if n <= 0 or n > limit:
            return None
        try:
            return json.loads(self.rfile.read(n))
        except Exception:
            return None

    def same_origin_write(self):
        """Block other web pages from posting to the box through a visitor's browser."""
        origin = self.headers.get('Origin')
        if not origin:
            return True
        host = self.headers.get('Host', '')
        return urllib.parse.urlparse(origin).netloc == host

    # ---------- routes ----------
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(url.path)
        cfg = self.server.cfg
        if path in ('/', '/index.html'):
            return self.serve_game()
        if path in ('/add', '/add/', '/upload'):
            return self.serve_file(os.path.join(HERE, 'add.html'), 'text/html; charset=utf-8')
        if path == '/box/box.js':
            return self.serve_file(os.path.join(HERE, 'box.js'), 'text/javascript; charset=utf-8')
        if path.startswith('/box/vendor/'):
            name = os.path.basename(path)
            return self.serve_file(os.path.join(cfg.vendor, name), mimetypes.guess_type(name)[0] or 'application/octet-stream', cache=True)
        if path == '/box/api/info':
            return self.send_json(self.info())
        if path == '/box/api/songs':
            lib = self.server.lib
            return self.send_json({'songs': lib.scan(force='fresh' in url.query), 'free': lib.free_bytes(),
                                   'sources': [{'id': s, 'label': l} for s, l, _ in lib.roots()]})
        if path.startswith('/box/api/chart/'):
            f = self.chart_path(path)
            if not f or not os.path.isfile(f):
                return self.fail(404, 'Not analysed yet')
            try:
                os.utime(f, (time.time(), os.path.getmtime(f)))   # remember when it was last used, for pruning
            except OSError:
                pass
            return self.serve_file(f, 'application/json')
        if path.startswith('/box/song/'):
            full, _ = self.server.lib.resolve(path[len('/box/song/'):])
            if not full:
                return self.fail(404, 'That song is gone. Was the USB stick unplugged?')
            return self.serve_file(full, mimetypes.guess_type(full)[0] or 'application/octet-stream', ranges=True)
        if path == '/favicon.ico':
            return self.send_bytes(b'', 'image/x-icon', 204)
        return self.fail(404, 'Not found')

    def do_PUT(self):
        url = urllib.parse.urlparse(self.path)
        if url.path.startswith('/box/api/chart/'):
            return self.save_chart(url.path)
        if url.path != '/box/api/upload':
            return self.fail(404, 'Not found')
        if not self.same_origin_write():
            return self.fail(403, 'Uploads have to come from the box’s own page.')
        lib = self.server.lib
        q = urllib.parse.parse_qs(url.query)
        name = lib.safe_name((q.get('name') or [''])[0])
        n = int(self.headers.get('Content-Length') or 0)
        if not name:
            return self.fail(400, 'That isn’t a song file the box can play (MP3, M4A, OGG, WAV or FLAC).')
        if n <= 0 or n > MAX_UPLOAD:
            return self.fail(413, 'That file is too big (300 MB limit).')
        if n > lib.free_bytes() - 200 * 1024 * 1024:
            return self.fail(507, 'The box is out of space. Delete some uploaded songs first.')
        tmp = os.path.join(lib.songs_dir, '.part-' + b64(name)[:40] + '-' + str(os.getpid()) + '-' + str(threading.get_ident()))
        left = n
        try:
            with open(tmp, 'wb') as f:
                while left > 0:
                    chunk = self.rfile.read(min(1 << 20, left))
                    if not chunk:
                        raise IOError('upload cut off')
                    f.write(chunk)
                    left -= len(chunk)
            os.replace(tmp, os.path.join(lib.songs_dir, name))
        except Exception:
            try:
                os.remove(tmp)
            except OSError:
                pass
            self.close_connection = True
            return self.fail(400, 'The upload was cut off. Try again.')
        lib.scan(force=True)
        return self.send_json({'ok': True, 'name': name, 'id': b64('lib\n' + name)})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if not self.same_origin_write():
            return self.fail(403, 'Changes have to come from the box’s own page.')
        body = self.read_json()
        if body is None:
            return self.fail(400, 'Bad request')
        if path == '/box/api/delete':
            full, src = self.server.lib.resolve(str(body.get('id', '')))
            if not full or src != 'lib':
                return self.fail(400, 'Only songs uploaded from phones can be deleted. USB sticks are read-only.')
            os.remove(full)
            self.server.lib.scan(force=True)
            return self.send_json({'ok': True})
        if path == '/box/api/wifi':
            return self.join_wifi(str(body.get('ssid', ''))[:64], str(body.get('password', ''))[:128])
        return self.fail(404, 'Not found')

    # ---------- chart memory (analysis numbers only, no audio) ----------
    def chart_path(self, path):
        key = path.rsplit('/', 1)[-1]
        if not re.fullmatch(r'[a-z0-9-]{8,80}', key):
            return None
        return os.path.join(self.server.cfg.charts, key + '.json')

    def save_chart(self, path):
        if not self.same_origin_write():
            return self.fail(403, 'Changes have to come from the box’s own page.')
        f = self.chart_path(path)
        n = int(self.headers.get('Content-Length') or 0)
        if not f or n <= 0 or n > MAX_CHART:
            return self.fail(400, 'Bad chart')
        data = self.rfile.read(n)
        if len(data) != n or not data.startswith(b'{'):
            return self.fail(400, 'Bad chart')
        os.makedirs(os.path.dirname(f), exist_ok=True)
        tmp = f + '.part'
        with open(tmp, 'wb') as out:
            out.write(data)
        os.replace(tmp, f)
        prune_charts(os.path.dirname(f))
        return self.send_json({'ok': True})

    # ---------- pieces ----------
    def info(self):
        cfg = self.server.cfg
        hotspot = None
        try:
            with open(cfg.hotspot_file) as f:
                hotspot = json.load(f)
        except Exception:
            pass
        port = '' if cfg.port == 80 else ':' + str(cfg.port)
        addrs = [dict(a, url=f"http://{a['ip']}{port}/") for a in lan_addresses()]
        return {'name': socket.gethostname(), 'addresses': addrs, 'hotspot': hotspot,
                'peer': {'up': port_open(cfg.peer_port), 'port': cfg.peer_port, 'path': '/'},
                'wifiSetup': shutil.which('nmcli') is not None, 'time': time.time()}

    def serve_game(self):
        cfg = self.server.cfg
        try:
            with open(cfg.game, 'r', encoding='utf-8') as f:
                html = f.read()
        except OSError:
            return self.fail(500, 'The game file is missing: ' + cfg.game)
        for cdn, local in VENDOR_SWAPS:
            if os.path.exists(os.path.join(cfg.vendor, local)):
                html = html.replace(cdn, '/box/vendor/' + local)
        if os.path.exists(os.path.join(cfg.vendor, 'fonts.css')):
            html = FONT_RE.sub('/box/vendor/fonts.css', html)
        tag = '<script src="/box/box.js"></script>'
        # load before the game's own scripts so its settings (band server, join address) are in place first
        if '<script>' in html:
            i = html.index('<script>')
            html = html[:i] + tag + '\n' + html[i:]
        else:
            html += tag
        self.send_bytes(html.encode('utf-8'), 'text/html; charset=utf-8')

    def serve_file(self, full, ctype, ranges=False, cache=False):
        try:
            size = os.path.getsize(full)
            f = open(full, 'rb')
        except OSError:
            return self.fail(404, 'Not found')
        with f:
            start, end, status = 0, size - 1, 200
            rng = self.headers.get('Range') if ranges else None
            m = re.match(r'bytes=(\d*)-(\d*)$', rng or '')
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                else:
                    start = max(0, size - int(m.group(2)))
                if start > end:
                    self.send_response(416)
                    self.send_header('Content-Range', f'bytes */{size}')
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                status = 206
            self.send_response(status)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(end - start + 1))
            self.send_header('Cache-Control', 'max-age=86400' if cache else 'no-store')
            if ranges:
                self.send_header('Accept-Ranges', 'bytes')
            if status == 206:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.end_headers()
            if self.command == 'HEAD':
                return
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def join_wifi(self, ssid, password):
        if not ssid:
            return self.fail(400, 'Type the Wi-Fi name.')
        if not shutil.which('nmcli'):
            return self.fail(501, 'This box can’t change Wi-Fi (NetworkManager is not installed).')
        # Answer first: joining drops the hotspot, which also drops the phone that asked.
        self.send_json({'ok': True, 'message': 'Joining ' + ssid + '. If it works, the TV will show the new address in about 30 seconds. '
                        'If it fails, the box turns its own Wi-Fi back on.'})

        def go():
            time.sleep(1.5)
            cmd = ['nmcli', '--wait', '30', 'device', 'wifi', 'connect', ssid]
            if password:
                cmd += ['password', password]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                subprocess.run([self.server.cfg.net_script, 'hotspot'], capture_output=True)
            else:
                try:
                    os.remove(self.server.cfg.hotspot_file)
                except OSError:
                    pass
        threading.Thread(target=go, daemon=True).start()


def main():
    ap = argparse.ArgumentParser(description='Riffcaster Box server')
    ap.add_argument('--game', default='/opt/riffcaster/game/index.html')
    ap.add_argument('--songs', default='/var/lib/riffcaster/songs')
    ap.add_argument('--media', default='/media/riffcaster')
    ap.add_argument('--vendor', default='/opt/riffcaster/vendor')
    ap.add_argument('--charts', default='/var/lib/riffcaster/charts')
    ap.add_argument('--hotspot-file', default='/run/riffcaster/hotspot.json')
    ap.add_argument('--net-script', default='/opt/riffcaster/bin/riffcaster-net.sh')
    ap.add_argument('--port', type=int, default=80)
    ap.add_argument('--peer-port', type=int, default=9000)
    ap.add_argument('--bind', default='0.0.0.0')
    ap.add_argument('--verbose', action='store_true')
    cfg = ap.parse_args()
    srv = ThreadingHTTPServer((cfg.bind, cfg.port), Handler)
    srv.daemon_threads = True
    srv.cfg, srv.verbose = cfg, cfg.verbose
    srv.lib = Library(cfg.songs, cfg.media)
    print(f'Riffcaster Box on http://{cfg.bind}:{cfg.port}/  songs={cfg.songs}  usb={cfg.media}', flush=True)
    srv.serve_forever()


if __name__ == '__main__':
    main()
