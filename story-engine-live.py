#!/usr/bin/env python3
"""Story Engine, the live link's helper (update VR 2, 17 Nov 2026; inside an app since 22 Dec 2026).

The maker edits on a computer and the headset, on its cable, shows the same scene, changing as it is made, with no
download.

On a Mac it is run by Story Engine Link, a small app in the menu bar that is got from the headset button's own box.
Anywhere else, or by choice, it is run by hand with a line Story Engine gives, which ends in a key:

    python3 story-engine-live.py KEY       for as long as the Terminal window is open
    python3 story-engine-live.py undo      takes away the helper an earlier line set to start with a Mac

What it does, and all it does:
  - keeps the page, the story and its files that the editor sends, in memory and in a folder that is thrown away
    when it stops;
  - serves them to the headset's browser at http://localhost:8777/ and tells that page of each change;
  - if adb is on this computer, points the headset's localhost here (adb reverse) and opens the page in it.

Run by the app it is quiet until asked: with Live off it asks adb nothing, holds no story and opens nothing in a
headset plugged in for something else. An editor the person allowed wakes it by switching Live on, and it goes quiet
again a few minutes after that editor stops asking.

It listens on this computer only (127.0.0.1) and only an editor holding a key can send to it. It takes no code from a
page and never changes itself. It needs nothing but Python 3; there is nothing to install. Ctrl + C stops it.
"""
import os
import sys

# Python looks for what it imports beside this file first. Kept in Downloads, that would run any queue.py or json.py
# a website had dropped there, so the file's own folder is left out before anything else is asked for.
if __name__ == '__main__':
    HERE = os.path.dirname(os.path.realpath(__file__))
    sys.path[:] = [p for p in sys.path if p and os.path.realpath(p) != HERE]

import hmac
import http.client
import json
import queue
import re
import secrets
import shutil
import signal
import socketserver
import subprocess
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

VERSION = 3
PORT = 8777
# run by the app: how long after the editor last asked it stays awake (seconds). A tab left behind another window
# asks once a minute, so this is a few of those
AWAKE = 180
# a headset is looked for this often; one just found is given this long to find the helper again by itself (seconds)
LOOK, GRACE = 2, 3
KEY = re.compile(r'[A-Za-z0-9]{8,64}')
# what the Mac knew the helper by while a line in Terminal set it to start at login (22 Dec 2026, before the app)
LABEL = 'story-engine.live-link'
# a page asking to be let in: how long its window stays (seconds); after Don't Allow, how long until a page may ask
# again, and how many times in an hour before no window is shown at all, so that no page can nag its way in
ASK_FOR, ASK_AGAIN, ASK_MOST = 120, 4, 3
# how many browsers are remembered
KEYS_MOST = 20
# Google's own copy of adb, and how the Mac knows a program is Google's
ADB_FROM = 'https://dl.google.com/android/repository/platform-tools-latest-darwin.zip'
GOOGLES = '=anchor apple generic and certificate leaf[subject.OU] = "EQHXZ8M8AV"'
# a name the editor gives a file: letters, digits, dot, dash and underscore only, so it can never leave the folder
SAFE_NAME = re.compile(r'[A-Za-z0-9_-][A-Za-z0-9._-]{0,119}')
MOST = {'/live/page': 64 << 20, '/live/doc': 64 << 20, '/live/where': 2000}
MOST_FILE = 2 << 30
TYPES = {
    'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'gif': 'image/gif', 'webp': 'image/webp',
    'svg': 'image/svg+xml', 'avif': 'image/avif', 'mp4': 'video/mp4', 'webm': 'video/webm', 'mov': 'video/quicktime',
    'mp3': 'audio/mpeg', 'wav': 'audio/wav', 'ogg': 'audio/ogg', 'm4a': 'audio/mp4', 'glb': 'model/gltf-binary',
    'gltf': 'model/gltf+json', 'json': 'application/json', 'js': 'text/javascript',
}
# where adb lives when Terminal does not know it (Homebrew on a Mac, Android Studio)
ADB_PLACES = (
    '/opt/homebrew/bin/adb',
    '/usr/local/bin/adb',
    os.path.expanduser('~/Library/Android/sdk/platform-tools/adb'),
    os.path.expanduser('~/Android/Sdk/platform-tools/adb'),
)
WAITING = b"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="refresh" content="2">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Story Engine, live</title>
<style>body{margin:0;height:100vh;display:grid;place-items:center;background:#14151a;color:#d9dbe3;
font:16px/1.5 system-ui,sans-serif;text-align:center}</style></head>
<body><p>Waiting for Story Engine.<br>On the computer: in a scene, the headset button, then Live.</p></body></html>"""


# in Terminal it says what happens in plain words; the app shows that in its own menu instead
TALKS = True


def say(*words):
    if TALKS:
        print(' ', *words, flush=True)


class Live:
    """What the helper holds, shared by every request. Run by the app, it holds nothing until an editor wakes it, and
    lets go of everything as it goes quiet; by hand, it is awake for as long as it runs."""

    def __init__(self, keys, port, folder, app=None):
        self.keys, self.port, self.folder, self.app = keys, port, folder, app
        self.lock = threading.Lock()
        self.rev, self.until = 0, 0
        self.viewers = []
        self.up = threading.Event()
        self.empty()
        if not app:
            self.wake()

    def empty(self):
        """No page, no story, no file. (rev goes on counting, so an editor sees that its story is not here.)"""
        self.page, self.tag = None, ''
        self.doc = None
        self.where = ''
        self.adb = {'adb': False, 'headset': 'none', 'name': '', 'opened': False}
        if self.app:
            shutil.rmtree(self.folder, ignore_errors=True)

    def wake(self):
        with self.lock:
            self.until = time.monotonic() + AWAKE if self.app else float('inf')
            # (made here and not once: a Mac clears out temporary folders nobody has touched for some days)
            os.makedirs(self.folder, 0o700, exist_ok=True)
            self.up.set()

    def rest(self, now=False):
        """Quiet again, if nobody has asked for long enough, or now, since Live was switched off."""
        with self.lock:
            if self.app and (now or time.monotonic() > self.until):
                self.up.clear()
                self.empty()

    def tell(self, event, data):
        """Every page looking is told; one that has gone is dropped as it is found."""
        with self.lock:
            for q in list(self.viewers):
                q.put((event, data))

    def status(self):
        awake = self.up.is_set()
        with self.lock:
            said = dict(self.adb, helper=VERSION, app=bool(self.app), awake=awake, viewers=len(self.viewers), page=self.tag, rev=self.rev)
        if not awake:
            # whether adb is here is told without running it
            said['adb'] = bool(find_adb())
        return said

    def have(self):
        media = {}
        for name in os.listdir(self.folder):
            if SAFE_NAME.fullmatch(name):
                media[name] = os.path.getsize(os.path.join(self.folder, name))
        return {'page': self.tag, 'rev': self.rev, 'media': media}


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version, sys_version = 'StoryEngineLive', ''
    # a line nobody says anything on is let go of, since the helper may run for weeks
    timeout = 120
    live = None

    def log_message(self, *a):
        pass  # Terminal stays quiet; what matters is said in plain words

    # ---- answering ----
    def answer(self, code, body=b'', kind='text/plain; charset=utf-8', more=None, cors=False):
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        if cors:
            self.cors()
        for k, v in (more or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def end_headers(self):
        # what is here is for this address alone: no other site shows a file of it or puts it in a frame, a file is
        # only ever what its name says, and a drawing (SVG) opened by itself runs nothing
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cross-Origin-Resource-Policy', 'same-origin')
        self.send_header('X-Frame-Options', 'DENY')
        if getattr(self, 'path', '').startswith('/media/'):
            self.send_header('Content-Security-Policy', 'sandbox')
        super().end_headers()

    def cors(self):
        # the editor is another page (a file on the desktop, or a site), so the browser asks if it may talk here
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, PUT, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'X-Live-Key, X-Live-Tag, Content-Type')
        self.send_header('Access-Control-Allow-Private-Network', 'true')
        self.send_header('Access-Control-Max-Age', '600')

    def json(self, obj):
        self.answer(200, json.dumps(obj).encode(), 'application/json', cors=True)

    # ---- who is asking ----
    def here(self):
        """Only asked for by this computer's own name, so no other site can pass itself off as this one."""
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0].strip('[]').lower()
        if host in ('localhost', '127.0.0.1', '::1'):
            return True
        self.answer(403, b'Not from here')
        return False

    def alone(self):
        """What a headset reads, it reads without a key, so it is given to this address's own page or to a person who
        opened it, never to another site's page. The browser says which it is, and a page cannot change that."""
        if (self.headers.get('Sec-Fetch-Site') or 'none').lower() in ('none', 'same-origin'):
            return True
        self.answer(403, b'Not for another site')
        return False

    def keyed(self):
        key, L = self.headers.get('X-Live-Key') or '', self.live
        # (every key is compared, so how long it takes says nothing)
        if any([hmac.compare_digest(key.encode(), k.encode()) for k in list(L.keys)]):
            return True
        # (whether the app runs it, and how that browser's asking stands, tell the editor what to say)
        said = dict({'key': False, 'app': bool(L.app)}, **(L.app.asking(key) if L.app else {}))
        self.answer(403, json.dumps(said).encode(), 'application/json', cors=True)
        return False

    def body(self, most):
        """The request's body, or None (answered) if it has no length or is too long."""
        try:
            n = int(self.headers.get('Content-Length') or '')
        except ValueError:
            n = -1
        if n < 0 or n > most:
            self.close_connection = True
            self.answer(413 if n > most else 411, b'Too long' if n > most else b'No length', cors=True)
            return None
        return n

    # ---- the requests ----
    def do_OPTIONS(self):
        if self.here():
            self.answer(204, cors=True)

    def do_PUT(self):
        path = urlsplit(self.path).path
        if not self.here():
            return
        media = path.startswith('/media/')
        n = self.body(MOST_FILE if media else MOST.get(path, 0))
        if n is None:
            return
        if not self.keyed():
            self.close_connection = True
            return
        L = self.live
        L.wake()
        if media:
            name = path[len('/media/'):]
            if not SAFE_NAME.fullmatch(name):
                self.close_connection = True
                return self.answer(400, b'Not a file name', cors=True)
            # written beside its place, then put there whole, so a page never reads half a file
            part, left = os.path.join(L.folder, '.part-' + str(threading.get_ident())), n
            try:
                with open(part, 'wb') as f:
                    while left:
                        chunk = self.rfile.read(min(left, 1 << 20))
                        if not chunk:
                            break
                        f.write(chunk)
                        left -= len(chunk)
                        L.wake()
                if not left:
                    os.replace(part, os.path.join(L.folder, name))
            except OSError:
                left = 1  # the line was cut, or the disk is full
            if left:
                # never half a file, nor what is left of one
                if os.path.exists(part):
                    os.remove(part)
                self.close_connection = True
                return self.answer(500, b'The file did not arrive', cors=True)
            return self.answer(204, cors=True)
        data = self.rfile.read(n)
        if path == '/live/page':
            with L.lock:
                L.page, L.tag = data, (self.headers.get('X-Live-Tag') or '')[:80]
        elif path == '/live/doc':
            try:
                json.loads(data)
            except ValueError:
                return self.answer(400, b'Not a story', cors=True)
            with L.lock:
                first = L.doc is None
                L.doc = data
                L.rev += 1
                rev = L.rev
            if first:
                say('The story is in. Each change you make now shows in the headset.')
            L.tell('doc', str(rev))
        elif path == '/live/where':
            where = data.decode('utf-8', 'replace')
            with L.lock:
                L.where = where
            L.tell('where', where)
        else:
            return self.answer(404, b'Nothing here', cors=True)
        self.answer(204, cors=True)

    def do_POST(self):
        """A browser asks to be let in. Nothing is given here: the app asks the person, on the Mac itself."""
        self.close_connection = True
        if not self.here():
            return
        key, app = self.headers.get('X-Live-Key') or '', self.live.app
        if urlsplit(self.path).path != '/live/ask' or not app:
            return self.answer(404, b'Nothing here', cors=True)
        if not KEY.fullmatch(key):
            return self.answer(400, b'Not a key', cors=True)
        self.json(app.ask(key, self.headers.get('Origin') or '', self.headers.get('User-Agent') or ''))

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        asked = urlsplit(self.path)
        path = asked.path
        if not self.here():
            return
        L = self.live
        if path == '/live/status':
            if self.keyed():
                # an editor with Live on says so each time it asks, and one that switches it off says that once; a
                # panel only open to look wakes nothing
                live = parse_qs(asked.query).get('live', [''])[0]
                if live == 'on':
                    L.wake()
                elif live == 'off':
                    L.rest(now=True)
                self.json(L.status())
        elif path == '/live/have':
            # (asked only as a story is about to be sent)
            if self.keyed():
                L.wake()
                self.json(L.have())
        elif not self.alone():
            return
        elif path in ('/', '/index.html'):
            self.answer(200, L.page or WAITING, 'text/html; charset=utf-8')
        elif path == '/live/doc':
            if L.doc is None:
                self.answer(404, b'No story yet')
            else:
                self.answer(200, L.doc, 'application/json')
        elif path == '/live/events':
            if self.command == 'HEAD':
                self.answer(200, kind='text/event-stream')
            else:
                self.events()
        elif path.startswith('/media/'):
            self.media(path[len('/media/'):])
        else:
            self.answer(404, b'Nothing here')

    def media(self, name):
        file = os.path.join(self.live.folder, name)
        if not SAFE_NAME.fullmatch(name) or not os.path.isfile(file):
            return self.answer(404, b'No such file')
        size = os.path.getsize(file)
        kind = TYPES.get(name.rsplit('.', 1)[-1].lower(), 'application/octet-stream')
        # a part of the file, when asked (a video being played asks for parts)
        a, b, code = 0, size - 1, 200
        m = re.match(r'^bytes=(\d*)-(\d*)$', self.headers.get('Range') or '')
        if m and (m.group(1) or m.group(2)) and size:
            if m.group(1):
                a = int(m.group(1))
                b = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            else:
                a = max(0, size - int(m.group(2)))
            if a > b:
                return self.answer(416, more={'Content-Range': 'bytes */%d' % size})
            code = 206
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(b - a + 1 if size else 0))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'no-cache')
        if code == 206:
            self.send_header('Content-Range', 'bytes %d-%d/%d' % (a, b, size))
        self.end_headers()
        if self.command == 'HEAD' or not size:
            return
        with open(file, 'rb') as f:
            f.seek(a)
            left = b - a + 1
            while left:
                chunk = f.read(min(left, 1 << 20))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def events(self):
        """A line kept open to a page that is looking: it hears 'doc' when the story changed and 'where' when the
        editor went to another page or scene; a word every few seconds keeps the line from being shut."""
        L = self.live
        q = queue.Queue()
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True
        with L.lock:
            L.viewers.append(q)
            n = len(L.viewers)
            # what it missed while it was away
            if L.where:
                q.put(('where', L.where))
            if L.doc is not None:
                q.put(('doc', str(L.rev)))
        if n == 1:
            say('A page is looking.')
        try:
            self.wfile.write(b'retry: 1000\n\n')
            while True:
                try:
                    event, data = q.get(timeout=10)
                    self.wfile.write(('event: %s\ndata: %s\n\n' % (event, ' '.join(data.splitlines()))).encode())
                except queue.Empty:
                    self.wfile.write(b': still here\n\n')
                self.wfile.flush()
        except OSError:
            pass
        finally:
            with L.lock:
                if q in L.viewers:
                    L.viewers.remove(q)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # one helper to a port, and no other program sharing it
    allow_reuse_port = False

    def server_bind(self):
        # as a plain server does it: Python's web server also asks the network for this computer's full name, which
        # nothing here reads and which can hold a Mac up for half a minute
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        # a page that goes away in the middle of an answer is no news
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)


def find_adb():
    return shutil.which('adb') or next((p for p in (*ADB_PLACES, own_adb()) if os.path.isfile(p)), None)


def run(cmd):
    """A command's words, or None if it failed or took too long."""
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=8)
        return r.stdout.decode('utf-8', 'replace') if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def headsets(text):
    """`adb devices -l` read: [(serial, state, name)]."""
    out = []
    for line in (text or '').splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2 or parts[0].startswith('*'):
            continue
        model = next((p[6:] for p in parts[2:] if p.startswith('model:')), '')
        out.append((parts[0], parts[1], model.replace('_', ' ') or parts[0]))
    return out


def watch(L, stop):
    """Looks for a headset on its cable every two seconds (LOOK). One that is ready has its localhost pointed here, and the
    page opened in its browser once the story is in (unless a page is already looking). Unplugged and plugged back
    in, it is set up again. While the helper is quiet it does nothing at all, and adb is not run."""
    said, linked, linked_at, opened = None, None, 0, None
    while not stop.is_set():
        L.rest()
        if not L.up.is_set():
            linked = opened = None
            if L.app:
                L.app.stands(L)
            L.up.wait()
            continue
        adb = find_adb()
        found = headsets(run([adb, 'devices', '-l'])) if adb else []
        ready = next((d for d in found if d[1] == 'device'), None)
        state = 'ready' if ready else 'unauthorized' if any(d[1] == 'unauthorized' for d in found) else 'none'
        if ready and linked != ready[0]:
            port = 'tcp:%d' % L.port
            if run([adb, '-s', ready[0], 'reverse', port, port]) is None:
                state = 'none'
            else:
                linked, linked_at, opened = ready[0], time.time(), None
        if not ready:
            linked = opened = None
        with L.lock:
            waiting = L.doc is not None and L.page is not None and not L.viewers
        # a moment is left for a page already open in the headset to find the helper again by itself
        if ready and linked and opened != linked and waiting and time.time() - linked_at > GRACE:
            url = 'http://localhost:%d/' % L.port
            run([adb, '-s', linked, 'shell', 'am', 'start', '-a', 'android.intent.action.VIEW', '-d', url])
            opened = linked
        now = (bool(adb), state, ready[2] if ready else '')
        with L.lock:
            L.adb = {'adb': now[0], 'headset': now[1], 'name': now[2], 'opened': opened is not None}
        if L.app:
            L.app.stands(L)
        if now != said:
            said = now
            if not adb:
                say('adb is not on this computer, so the headset is not set up for you.')
                say('The page is at http://localhost:%d/ for any browser on this computer.' % L.port)
            elif state == 'ready':
                say('Headset: %s, ready.' % now[2])
            elif state == 'unauthorized':
                say('Headset: put it on and press Allow USB debugging.')
            else:
                say('Headset: none on a cable yet. Plug it in and put it on.')
        stop.wait(LOOK)


# ---- inside Story Engine Link, the app ----
def own_folder():
    """Where the app's helper keeps the keys it was allowed, Google's adb if it was asked to get it, and what it holds
    while Live is on. For this person's eyes only."""
    return os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'Story Engine Link')


def own_adb():
    return os.path.join(own_folder(), 'platform-tools', 'adb')


def keep(path, data, mode=0o600):
    """Writes a file whole, for this person's eyes only unless said otherwise."""
    part = path + '.part'
    if os.path.lexists(part):
        os.remove(part)
    with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), 'wb') as f:
        f.write(data)
    os.replace(part, path)


class App:
    """The app is a face: a menu, and a window that asks. What it shows is said to it here, a line of JSON each time
    (its standard input is ours to write, ours is its), and what the person pressed comes back as words:
    `allow CODE`, `refuse CODE`, `get adb`. All that is decided is decided in this file."""

    def __init__(self):
        self.lock = threading.RLock()
        self.keys, self.asked, self.no, self.said, self.turned = [], None, [], None, None
        self.file = os.path.join(own_folder(), 'keys')
        try:
            with open(self.file, encoding='ascii') as f:
                self.keys += [k for k in f.read().split() if KEY.fullmatch(k)]
        except (OSError, ValueError):
            pass

    def tell(self, **what):
        with self.lock:
            try:
                print(json.dumps(what), flush=True)
            except OSError:
                pass  # the app is gone, and this stops with it

    def stands(self, L):
        """How things stand, said when it changes."""
        s = L.status()
        now = {k: s[k] for k in ('awake', 'adb', 'headset', 'name')}
        if now != self.said:
            self.said = now
            self.tell(state=now)

    def allow(self, key):
        with self.lock:
            # (the same list the requests read)
            self.keys[:] = [k for k in self.keys if k != key][1 - KEYS_MOST:] + [key]
            keep(self.file, '\n'.join(self.keys).encode())

    def ask(self, key, page, browser):
        """A page asks for its key to be let in. The window names where the page is from and shows four figures, which
        the box in Story Engine shows too: a page that asks behind the person's back has no such box to look at."""
        with self.lock:
            now = time.monotonic()
            if key in self.keys:
                return {'ask': 'allowed'}
            if self.asked:
                return self.asking(key) if key == self.asked['key'] else {'ask': 'busy'}
            self.no = [t for t in self.no if now - t < 3600]
            if self.no and (now - self.no[-1] < ASK_AGAIN or len(self.no) >= ASK_MOST):
                return {'ask': 'refused', 'most': len(self.no) >= ASK_MOST}
            code = '%04d' % secrets.randbelow(10000)
            where = urlsplit(page)
            self.asked, self.turned = {'key': key, 'code': code}, None
            self.tell(ask={
                'code': code,
                # (a page opened from a file says no address: its browser sends the word null)
                'from': where.netloc[:120] if where.scheme in ('http', 'https') else '',
                'browser': next((name for mark, name in (('Edg/', 'Edge'), ('OPR/', 'Opera'), ('Chrome/', 'Chrome'), ('Firefox/', 'Firefox'), ('Safari/', 'Safari')) if mark in browser), 'a browser'),
            })
            late = threading.Timer(ASK_FOR, self.answered, (code, None))
            late.daemon = True
            late.start()
            return self.asking(key)

    def asking(self, key):
        """How this browser's asking stands."""
        with self.lock:
            if self.asked and hmac.compare_digest(self.asked['key'].encode(), key.encode()):
                return {'ask': 'waiting', 'code': self.asked['code']}
            return {'ask': 'refused'} if key and key == self.turned else {}

    def answered(self, code, yes):
        """Allow, Don't Allow, or nobody there (None)."""
        with self.lock:
            if not self.asked or self.asked['code'] != code:
                return
            key, self.asked = self.asked['key'], None
            if yes:
                self.allow(key)
            elif yes is None:
                self.tell(over=code)
            else:
                self.no.append(time.monotonic())
                self.turned = key

    def listen(self, L):
        """What was pressed in the app. Its end is the app's end, however it came, and this stops with it."""
        for line in sys.stdin:
            words = line.split()
            if len(words) == 2 and words[0] in ('allow', 'refuse'):
                self.answered(words[1], words[0] == 'allow')
            elif words == ['get', 'adb']:
                threading.Thread(target=self.get_adb, args=(L,), daemon=True).start()
        os.kill(os.getpid(), signal.SIGTERM)

    def get_adb(self, L):
        """Google's own copy, from Google, for this person: its licence lets nobody else hand it on. It is kept only if
        the Mac says that Google signed it."""
        folder, zipped = own_folder(), os.path.join(own_folder(), 'platform-tools.zip')
        new = os.path.join(folder, 'platform-tools.new')
        self.tell(adb='getting')
        try:
            shutil.rmtree(new, ignore_errors=True)
            os.makedirs(new, 0o700)
            subprocess.run(['curl', '-fsSL', '--proto', '=https', '--max-time', '900', '-o', zipped, ADB_FROM], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            with zipfile.ZipFile(zipped) as z:
                for name, mode in (('adb', 0o700), ('NOTICE.txt', 0o600)):
                    keep(os.path.join(new, name), z.read('platform-tools/' + name), mode)
            subprocess.run(['codesign', '--verify', '--strict', '-R', GOOGLES, os.path.join(new, 'adb')], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, check=True)
            shutil.rmtree(os.path.join(folder, 'platform-tools'), ignore_errors=True)
            os.replace(new, os.path.join(folder, 'platform-tools'))
            self.tell(adb='here')
            self.stands(L)
        except (OSError, subprocess.SubprocessError, zipfile.BadZipFile, KeyError):
            self.tell(adb='failed')
        finally:
            shutil.rmtree(new, ignore_errors=True)
            if os.path.exists(zipped):
                os.remove(zipped)


def run_from_app():
    """`from-app`: what the app starts, with a line each way between them."""
    global TALKS
    TALKS = False
    os.makedirs(own_folder(), 0o700, exist_ok=True)
    os.chmod(own_folder(), 0o700)
    app = App()
    # the helper that a line in Terminal set to start with the Mac makes way, and the browser it knew is still known
    key = old_key()
    if take_away() and key:
        app.allow(key)
    L = Live(app.keys, PORT, os.path.join(own_folder(), 'holding'), app)
    threading.Thread(target=app.listen, args=(L,), daemon=True).start()
    return serve(L)


# ---- the helper a line in Terminal set to start with the Mac, for one day before the app ----
def old_folder():
    return os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'Story Engine Live')


def login_file():
    return os.path.join(os.path.expanduser('~'), 'Library', 'LaunchAgents', LABEL + '.plist')


def old_key():
    try:
        with open(os.path.join(old_folder(), 'key'), encoding='ascii') as f:
            key = f.read().strip()
        return key if KEY.fullmatch(key) else ''
    except (OSError, ValueError):
        return ''


def take_away():
    """Stops it and removes all it kept. True if there was anything."""
    if not (os.path.exists(login_file()) or os.path.exists(old_folder())):
        return False
    try:
        subprocess.run(['launchctl', 'bootout', 'gui/%d/%s' % (os.getuid(), LABEL)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass  # (it was not running)
    if os.path.exists(login_file()):
        os.remove(login_file())
    # what the one just stopped was writing may still be on its way out
    for _ in range(20):
        shutil.rmtree(old_folder(), ignore_errors=True)
        if not os.path.exists(old_folder()):
            break
        time.sleep(0.25)
    return True


def undo():
    print('Story Engine live link')
    if sys.platform != 'darwin':
        say('There is nothing to undo here: only a Mac could start it by itself.')
        return 2
    say('Undone. The helper no longer starts with this Mac, and left nothing behind.' if take_away() else 'There was nothing to undo.')
    return 0


# ---- running ----
def who(key):
    """Who answers on the port: None nobody, {} another program, else what the helper there says of itself."""
    c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=3)
    try:
        c.request('GET', '/live/status', headers={'X-Live-Key': key})
        said = json.loads(c.getresponse().read(4096))
        return said if isinstance(said, dict) and ('helper' in said or 'key' in said) else {}
    except ConnectionRefusedError:
        return None
    except (OSError, http.client.HTTPException, ValueError):
        return {}
    finally:
        c.close()


def run_by_hand(key):
    return serve(Live([key], PORT, tempfile.mkdtemp(prefix='story-engine-live-')))


def port_taken(key):
    """The port is not free, in plain words."""
    there = who(key) or {}
    if there.get('app'):
        say('There is nothing to start: Story Engine Link is open on this Mac. Switch Live on in Story Engine.')
    elif there:
        say('It is already running in another Terminal window (port %d).' % PORT)
        say('Use that one, or close it first (Ctrl + C in its window).')
    else:
        say('Another program on this computer is using port %d, or an older helper with another key.' % PORT)
        say('Close it, then paste the line again.')


def serve(L):
    def ended(*_):
        raise KeyboardInterrupt

    # closing the Terminal window, or being told to stop, tidies up as Ctrl + C does
    for name in ('SIGTERM', 'SIGHUP'):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), ended)
    Handler.live = L
    if TALKS:
        print('Story Engine live link', flush=True)
    server, stop, taken = None, threading.Event(), None
    try:
        while server is None:
            try:
                server = Server(('127.0.0.1', L.port), Handler)
            except OSError:
                if not L.app:
                    port_taken(L.keys[0])
                    return 1
                # one started by hand has the port, or another program: this one says so, waits, and takes over as that
                # one is closed
                if taken is None:
                    taken = 'helper' if who('') else 'other'
                    L.app.tell(taken=taken)
                time.sleep(LOOK)
        say('Listening on http://localhost:%d (this computer only).' % L.port)
        say('In Story Engine: in a scene, the headset button, then Live. Ctrl + C here stops it.')
        threading.Thread(target=watch, args=(L, stop), daemon=True).start()
        server.serve_forever()
    except KeyboardInterrupt:
        if TALKS:
            print()
        say('Stopped.')
    finally:
        stop.set()
        if server:
            server.server_close()
        shutil.rmtree(L.folder, ignore_errors=True)
    return 0


def main(argv):
    args = argv[1:]
    if args == ['undo']:
        return undo()
    if args == ['from-app']:
        return run_from_app()
    if len(args) == 1 and KEY.fullmatch(args[0]):
        return run_by_hand(args[0])
    print('Story Engine live link: copy the whole line from Story Engine (the headset button in a scene) and paste it here.')
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
