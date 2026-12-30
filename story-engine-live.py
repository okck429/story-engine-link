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
  - if adb is on this computer, points the headset's localhost here (adb reverse) and opens the page in it, once the headset
    is awake, until it is there; after that only when asked;
  - says which step the person is at, in words its window and the box in Story Engine both show.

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
import platform
import queue
import re
import secrets
import select
import shutil
import signal
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
import zipfile
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

VERSION = 4
PORT = 8777
# run by the app: how long after the editor last asked it stays awake (seconds). A tab left behind another window
# asks once a minute, so this is a few of those
AWAKE = 180
# a headset is looked for this often; one just found is given this long to find the helper again by itself (seconds)
LOOK, GRACE = 2, 3
# the page is opened by itself this many times at each waking of the headset, so many seconds apart; once the headset has begun to
# read the page it is given this long to show it, so a slow one is never opened twice
TRIES, GAP, COMING = 3, 8, 25
# how long adb is waited for (seconds), and how many times in a row it may say nothing before it is believed
PATIENCE, SILENT = 8, 3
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
# a page's own browser says whose it is. All come from this computer (adb hands the headset's on), so nothing else tells a page in
# the headset from one open on the Mac; each with the browser's name on the headset, by which it is brought to the front
HEADSETS = (('OculusBrowser', 'com.oculus.browser'), ('Wolvic', 'com.igalia.wolvic'), ('PicoBrowser', 'com.pico.browser'), ('Quest', ''), ('Pico', ''), ('Android', ''))
WAITING = b"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="refresh" content="2">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Story Engine, live</title>
<style>body{margin:0;height:100vh;display:grid;place-items:center;background:#14151a;color:#d9dbe3;
font:16px/1.5 system-ui,sans-serif;text-align:center}</style></head>
<body><p>Waiting for Story Engine.<br>On the computer: in a scene, the headset button, then Live.</p></body></html>"""


# ==== what is decided, with no adb and no clock in it: tests/tooling/test_link_steps.py reads this part alone ====
class Page:
    """A page that holds a line here. `browser`: the headset's own, by name ('' where it has none we know), None for a page on
    this computer. `shown`, `vr` and `enter` (whether it offers Enter VR) are as the page itself last said, `n` which saying of it
    that was, since two said close together may arrive the other way round. One with no `id` was made by an older Story Engine: it
    never says, and counts as shown."""

    def __init__(self, id='', browser=None, at=0.0):
        self.id, self.browser, self.at = id, browser, at
        self.shown = self.enter = None
        self.vr, self.n = False, -1
        self.q = queue.Queue()

    def says(self, words):
        n = (words.get('n') or ['0'])[0]
        n = int(n) if n.isascii() and n.isdigit() and len(n) < 16 else 0
        if n < self.n:
            return
        self.n = n
        flag = lambda k: {'1': True, '0': False}.get((words.get(k) or [''])[0])
        self.shown, self.vr, self.enter = flag('shown'), bool(flag('vr')), flag('enter')

    @property
    def seen(self):
        return self.vr or (self.shown if self.id else True) is True

    def silent(self, now):
        """It has just opened its line, and has not said yet whether it is shown."""
        return bool(self.id) and self.n < 0 and now - self.at < 3


def whose(says):
    """The headset's browser a page is open in, or None: it is on this computer."""
    return next((name for mark, name in HEADSETS if mark in (says or '')), None)


class Way:
    """Whether the page is to be opened in the headset, asked each time round. It is wanted from the moment Live goes on, or the
    person asks, until a page has once been seen there. After that they may have shut it, or gone to something else, and only the
    person has it opened again. TRIES at each waking of the headset, then it stops."""

    def __init__(self):
        self.want, self.again, self.tries, self.last, self.since, self.coming = False, False, 0, None, None, None

    def wanted(self, want=True):
        """Live went on (`want` is False where the editor has seen the page there already, and this only started again)."""
        self.__init__()
        self.want = want

    def asked(self, now):
        """Open it in the headset, pressed: a page there is started again, and else one is opened."""
        coming = self.coming
        self.__init__()
        self.want = self.again = True
        self.since, self.coming = now, coming

    def woke(self):
        self.tries, self.last = 0, None

    def spent(self, now):
        """It has tried as often as it may, and the last try has had its time."""
        return self.tries >= TRIES and not self.busy(now)

    def busy(self, now):
        return (self.last is not None and now - self.last < GAP) or (self.coming is not None and now - self.coming < COMING)

    def saw(self, pages):
        """Asked as a page says how it stands, too: one seen for a moment only, between two looks, was seen."""
        if self.want and any(p.seen and (self.since is None or p.at > self.since) for p in pages):
            self.want = False

    def next(self, now, pages, awake, ready):
        """What to do now: 'open' a page, start the one there 'again', bring its browser to the 'front', or None. `awake`: False
        while the headset sleeps, None where it says nothing of it. `ready`: the story is in, and the headset has had its moment."""
        self.saw(pages)
        if not self.want or not ready or awake is False or self.tries >= TRIES or self.busy(now) or any(p.silent(now) for p in pages):
            return None
        self.tries, self.last = self.tries + 1, now
        if self.again and pages:
            self.again, self.since = False, now
            return 'again'
        return 'front' if pages else 'open'


def step_of(f):
    """The one step the person is at, from how things stand (`facts`). The window and the box both show its words, STEPS."""
    if f['taken']:
        return f['taken']
    if not f['adb']:
        return (f['getting'] or 'adb') if f['app'] else 'none'
    if not f['live']:
        return 'live'
    if f['headset'] != 'ready':
        return {'unauthorized': 'allow', 'offline': 'offline'}.get(f['headset'], 'plug')
    if f['awake'] is False:
        return 'wear' if f['want'] and f['story'] else 'rest'
    pages = f['pages']
    if any(p.vr for p in pages):
        return 'inside'
    seen = [p for p in pages if p.seen]
    if seen:
        # (it is known once the room is there, and is still opening until then)
        return 'enter' if any(p.enter or not p.id for p in seen) else 'opening' if any(p.enter is None for p in seen) else 'flat'
    if not f['story']:
        return 'sending'
    if f['want'] and not f['spent']:
        return 'opening'
    return 'behind' if pages else 'stuck' if f['want'] else 'shut'


# Each step: which of the five it is, its drawing, its few words, what to do, and how things stand ({} is the headset's name).
# Said once, here: the window (main.swift) and the box in Story Engine (33-live.js) show them as they come.
STEPS = {
    'helper': (0, '', 'A helper is open in Terminal', 'Close that window. This goes on by itself.', 'Waiting'),
    'other': (0, '', 'Another program is in the way', 'It is using what Story Engine Link needs, port %d. Quit it, and this goes on by itself.' % PORT, 'Waiting'),
    'adb': (0, '', 'Get adb from Google', 'adb is the small tool that talks to the headset, and it is not on this Mac yet. Get it in Story Engine Link, once.', 'adb is missing'),
    'getting': (0, '', 'Getting adb from Google', 'This goes on by itself once it is here.', 'adb is on its way'),
    'failed': (0, '', 'adb did not arrive', 'Check that this Mac is online, then get it again in Story Engine Link.', 'adb is missing'),
    'none': (0, '', 'adb is not on this computer', 'It talks to the headset, and Set up once says how to get it. Until then your scene is at localhost:%d in a browser here.' % PORT, 'adb is missing'),
    'live': (1, 'live', 'Switch Live on', 'Plug the headset in. In Story Engine open a scene, press the headset button, then Live.', 'Live is off'),
    'plug': (2, 'plug', 'Plug the headset in', 'With a USB-C cable, into this computer. If it is in already, try the other end or another cable: some only charge.', 'No headset on a cable'),
    'allow': (2, 'allow', 'Press Allow in the headset', 'Put it on. It asks Allow USB debugging? Tick Always allow, then press Allow.', 'The headset asks you first'),
    'offline': (2, 'plug', 'Pull the cable out and put it back', 'The headset is on its cable but does not answer. If that does not help, restart the headset.', 'The headset does not answer'),
    'sending': (3, 'plug', 'Your scene is on its way', 'Story Engine is sending it. A big film or model takes a moment.', '{}, on its cable'),
    'wear': (3, 'wear', 'Put the headset on', 'It is asleep. On your head, your scene opens in its browser by itself. Then point at Enter VR, at the bottom right, and pull the trigger.', '{}, asleep'),
    'rest': (3, 'wear', 'Put the headset on', 'It is asleep.', '{}, asleep'),
    'opening': (3, 'look', 'Opening in the headset', 'Keep it on your head. This takes a few seconds. Then press Enter VR, at the bottom right.', '{}, opening your scene'),
    'stuck': (3, 'look', 'It did not open', 'Keep the headset on your head and press Open it in the headset. If nothing comes, press What happened in Story Engine Link, and paste it to who helps you.', '{}, nothing open in it yet'),
    'shut': (3, 'look', 'Your scene is not open now', 'It was shut in the headset. Open it in the headset brings it back.', '{}, on its cable'),
    'behind': (4, 'look', 'It is behind something else', 'Your scene is open in the headset, with something else in front. Open it in the headset brings it back.', '{}, your scene is behind'),
    'flat': (4, 'look', 'Your scene is open', 'What is open in Story Engine has no Enter VR. Open a scene there that is Seen in a headset.', '{}, your scene is open'),
    'enter': (4, 'enter', 'Press Enter VR', 'It is in the corner of your scene, at the bottom right. Point at it with the controller and pull the trigger.', '{}, your scene is open'),
    'inside': (5, 'inside', 'You are in', 'You leave with the Meta button, then Quit.', '{}, in VR'),
}
STEPS_ALL = 5
SHOWING = {'inside': (True, 'in VR'), 'enter': (True, 'open, press Enter VR'), 'flat': (True, 'open'), 'behind': (False, 'open, but behind something else'),
           'wear': (False, 'no page yet, put the headset on'), 'rest': (False, 'put the headset on'), 'opening': (False, 'opening'), 'shut': (False, 'no page now')}


def step_says(f):
    """The step in words: what the window and the box show. `open`: whether Open it in the headset can be pressed; `note`: what
    pressing it does, said before it is pressed."""
    key, there = step_of(f), bool(f['pages'])
    at, art, title, say, how = STEPS[key]
    can = not f['taken'] and f['adb'] and f['live'] and f['headset'] == 'ready' and f['story']
    if key == 'rest':
        say += ' Your scene is still open in it.' if there else ' Then press Open it in the headset.' if f['story'] else ' Your scene is on its way from Story Engine.'
    in_vr = any(p.vr for p in f['pages'])
    note = ('' if not at else 'Works once Live is on.' if not f['live'] else 'Works once a headset is found.' if f['headset'] != 'ready' else 'Works once your scene is there.') if not can else {
        'inside': 'Starts it again, and you come out of VR.', 'enter': 'Your scene is open. This starts it again.', 'flat': 'Your scene is open. This starts it again.',
        'behind': 'Brings it to the front, and starts it again.', 'wear': 'If nothing opens in the headset, press this.',
        'rest': '' if not there else 'Starts it again, and you come out of VR.' if in_vr else 'Your scene is open. This starts it again.'}.get(key, '')
    return {'key': key, 'art': art, 'at': at, 'of': STEPS_ALL, 'title': title, 'say': say, 'how': how.format(f['name'] or 'Headset'), 'ok': bool(at > 1 and f['headset'] == 'ready'), 'open': bool(can), 'note': note}


def showing(f):
    """The box's line, Showing it: [is it well, the words]."""
    key = step_of(f)
    if key == 'rest' and f['pages']:
        return [False, 'open, put the headset on']
    return list(SHOWING.get(key, (False, 'no page yet' if f['live'] and f['adb'] else '')))


def adb_failed(words):
    """What `am start` says when it opened nothing, though it ends well."""
    return bool(re.search(r'(?im)^\s*(error\b|error type|exception\b|security ?exception|java\.|cmd: failure)', words or ''))
# ==== end of what is decided ====


class Happened:
    """What happened: a short plain list to paste to whoever helps, since nobody who builds this has the person's headset. Times,
    versions, what adb answered, whether the headset was awake and whether a page was there. Never a word or a file of the
    story, the headset's number or a key: `hide` is taken out of every line, and nothing else is put in."""

    def __init__(self):
        self.lines, self.hide, self.lock, self.was = deque(maxlen=90), set(), threading.Lock(), {}

    def note(self, words):
        words = ' '.join(str(words).split())
        with self.lock:
            for x in sorted(self.hide, key=len, reverse=True):
                words = words.replace(x, '…')
            words = words.replace(os.path.expanduser('~'), '~')
            self.lines.append(time.strftime('%H:%M:%S  ') + (words[:240] + '…' if len(words) > 240 else words))

    def turn(self, what, now, words=None):
        """Said only as it changes."""
        if self.was.get(what) != now:
            self.was[what] = now
            self.note(words if words is not None else '%s: %s' % (what, now))

    def told(self):
        mac = platform.mac_ver()[0]
        with self.lock:
            return '\n'.join(['Story Engine Link %d, %s, %s' % (VERSION, 'macOS ' + mac if mac else platform.system(), time.strftime('%d %b %Y, %H:%M')), *self.lines])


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
        self.way, self.log = Way(), Happened()
        self.log.hide.update(self.keys)
        # whether an editor has Live on, and what the watch is told to look at once
        self.on, self.nudge = False, threading.Event()
        # who has the port instead ('helper' in Terminal, or 'other'), and how getting adb goes ('getting', 'failed')
        self.taken, self.getting = '', ''
        self.empty()
        if not app:
            self.wake()
            self.way.wanted()

    def empty(self):
        """No page, no story, no file. (rev goes on counting, so an editor sees that its story is not here.)"""
        self.page, self.tag = None, ''
        self.doc = None
        self.where = ''
        self.adb, self.awake = {'adb': False, 'headset': 'none', 'name': ''}, None
        if self.app:
            shutil.rmtree(self.folder, ignore_errors=True)

    def wake(self):
        with self.lock:
            self.until = time.monotonic() + AWAKE if self.app else float('inf')
            # (made here and not once: a Mac clears out temporary folders nobody has touched for some days)
            os.makedirs(self.folder, 0o700, exist_ok=True)
            self.up.set()

    def live(self, new, seen):
        """An editor says Live is on. `new`: it was switched on just now, so the page is wanted in the headset; `seen`: it was
        there already since then, so if this helper has only started again it is not opened over what the person did since."""
        with self.lock:
            if new or not self.on:
                self.way.wanted(not seen)
                self.log.note('Live on' + ('' if new else ', as before'))
            self.on = True
        self.wake()

    def rest(self, now=False):
        """Quiet again, if nobody has asked for long enough, or now, since Live was switched off."""
        with self.lock:
            over = now or time.monotonic() > self.until
            if over and self.on:
                self.on = False
                self.log.note('Live off' if now else 'Live off, since Story Engine stopped asking')
            if self.app and over:
                self.up.clear()
                self.empty()

    def open_it(self):
        """Open it in the headset, pressed in the app or in the box. With Live off it is nothing: the headset is left alone."""
        with self.lock:
            if self.up.is_set():
                self.way.asked(time.monotonic())
                self.log.note('Open it in the headset, pressed')
        self.nudge.set()

    def tell(self, event, data, pages=None):
        """Every page looking is told; one that has gone is dropped as it is found."""
        with self.lock:
            for p in list(self.viewers) if pages is None else pages:
                p.q.put((event, data))

    def headset_pages(self):
        return [p for p in self.viewers if p.browser is not None]

    def facts(self):
        """How things stand, for the step and for whether to open. (Whether adb is here is told without running it.)"""
        live = self.up.is_set()
        with self.lock:
            here = dict(self.adb) if live else {'adb': bool(find_adb()), 'headset': 'none', 'name': ''}
            return dict(here, app=bool(self.app), taken=self.taken, getting=self.getting, live=live, awake=self.awake, story=self.doc is not None and self.page is not None, pages=self.headset_pages(), want=self.way.want, spent=self.way.spent(time.monotonic()))

    def status(self):
        f = self.facts()
        with self.lock:
            said = {'adb': f['adb'], 'headset': f['headset'], 'name': f['name'], 'helper': VERSION, 'app': bool(self.app), 'awake': f['live'],
                    'viewers': len(self.viewers), 'pages': len(f['pages']), 'wanted': f['want'], 'page': self.tag, 'rev': self.rev}
        return dict(said, seen=showing(f), step=step_says(f))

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
        said = dict({'key': False, 'app': bool(L.app), 'helper': VERSION}, **(L.app.asking(key) if L.app else {}))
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
        """A browser asks to be let in. Nothing is given here: the app asks the person, on the Mac itself. Or an editor let in
        already has the page opened in the headset (/live/open)."""
        self.close_connection = True
        if not self.here():
            return
        key, app = self.headers.get('X-Live-Key') or '', self.live.app
        if urlsplit(self.path).path == '/live/open':
            if self.keyed():
                self.live.open_it()
                self.json(self.live.status())
            return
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
                said = parse_qs(asked.query)
                live = said.get('live', [''])[0]
                if live == 'on':
                    L.live(said.get('new') == ['1'], said.get('seen') == ['1'])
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
            if whose(self.headers.get('User-Agent')) is not None:
                # (it is on its way: not opened a second time meanwhile)
                L.way.coming = time.monotonic()
                L.log.note('the headset reads the page' + ('' if L.page else ', and there is none yet'))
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
                self.events(parse_qs(asked.query))
        elif path == '/live/says':
            # a page says whether it is shown and whether it is in VR: only of itself, by the name it took as it opened its line
            said = parse_qs(asked.query)
            with L.lock:
                for p in L.viewers:
                    if p.id and [p.id] == said.get('id'):
                        p.says(said)
            self.told()
            self.answer(204)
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

    def told(self):
        """The headset's page as it is now, for What happened, and the watch looks at once."""
        L = self.live
        with L.lock:
            pages = L.headset_pages()
            L.way.saw(pages)
        # (one that has just come says how it stands a moment later)
        if not any(p.silent(time.monotonic()) for p in pages):
            L.log.turn('page in the headset', 'in VR' if any(p.vr for p in pages) else 'shown' if any(p.seen for p in pages) else 'there, not shown' if pages else 'none')
        L.nudge.set()

    def shut(self):
        """Whether the page at the other end has gone: a line with an end to read says so before the next word to it fails."""
        try:
            return bool(select.select([self.connection], [], [], 0)[0]) and not self.connection.recv(1, socket.MSG_PEEK)
        except (OSError, ValueError):
            return True

    def events(self, said):
        """A line kept open to a page that is looking: it hears 'doc' when the story changed, 'where' when the editor went
        to another page or scene and 'again' when it is to start again; a word every few seconds keeps the line from being shut."""
        L = self.live
        me = Page((said.get('id') or [''])[0][:60], whose(self.headers.get('User-Agent')), time.monotonic())
        q = me.q
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True
        with L.lock:
            L.viewers.append(me)
            n = len(L.viewers)
            if me.browser is not None:
                L.way.coming = None
            # what it missed while it was away
            if L.where:
                q.put(('where', L.where))
            if L.doc is not None:
                q.put(('doc', str(L.rev)))
        if n == 1:
            say('A page is looking.')
        self.told()
        try:
            self.wfile.write(b'retry: 1000\n\n')
            still = time.monotonic()
            while not self.shut():
                try:
                    event, data = q.get(timeout=1)
                    self.wfile.write(('event: %s\ndata: %s\n\n' % (event, ' '.join(data.splitlines()))).encode())
                except queue.Empty:
                    if time.monotonic() - still < 10:
                        continue
                    self.wfile.write(b': still here\n\n')
                still = time.monotonic()
                self.wfile.flush()
        except OSError:
            pass
        finally:
            with L.lock:
                if me in L.viewers:
                    L.viewers.remove(me)
            self.told()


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
    """(how it ended, its words): 0 well, another number badly, None where it did not answer in time or could not be run."""
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=PATIENCE)
        return r.returncode, r.stdout.decode('utf-8', 'replace')
    except subprocess.TimeoutExpired:
        return None, 'no answer in %g seconds' % PATIENCE
    except (OSError, subprocess.SubprocessError) as e:
        return None, 'it could not be run (%s)' % type(e).__name__


def headsets(text):
    """`adb devices -l` read: [(serial, state, name, which plugging in of it this is)]."""
    out = []
    for line in (text or '').splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2 or parts[0].startswith('*'):
            continue
        told = dict(p.split(':', 1) for p in parts[2:] if ':' in p)
        out.append((parts[0], parts[1], told.get('model', '').replace('_', ' '), told.get('transport_id', '')))
    return out


def power(words):
    """(awake, on a head) as the headset says it: True, False, or None where it says nothing of it. A Quest names both (Android's
    own mWakefulness, and its State in vrpowermanager); one that says neither is opened as if it were awake."""
    awake, worn = re.search(r'mWakefulness=(\w+)', words or ''), re.search(r'(?m)^\s*State: (\w+)', words or '')
    worn = worn.group(1) == 'HEADSET_MOUNTED' if worn else None
    return (True if worn else awake.group(1) == 'Awake' if awake else None), worn


class Watch:
    """Looks for a headset on its cable every two seconds (LOOK). One that is ready has its localhost pointed here, and the page
    opened in its browser once the story is in and it is awake, as `Way` says. Unplugged and plugged back in, it is set up again.
    While the helper is quiet it does nothing at all, and adb is not run."""

    def __init__(self, L):
        self.L, self.adb, self.linked, self.linked_at, self.silent = L, None, None, 0, 0
        self.was, self.said = (None, None), None

    def ask(self, *words):
        """adb, never once Live is off."""
        return run([self.adb, *words]) if self.L.up.is_set() else (None, '')

    def look(self):
        """Once round: how things stand, then what is to be done."""
        L = self.L
        self.adb = find_adb()
        found = []
        if self.adb:
            code, words = self.ask('devices', '-l')
            if code is None or code:
                L.log.turn('adb', words)
                self.silent += 1
                if self.silent < SILENT:
                    return  # (a slow answer is no answer: what was so is still taken to be so)
            else:
                self.silent = 0
                L.log.was.pop('adb', None)
                found = headsets(words)
        L.log.hide.update(d[0] for d in found if d[0])
        ready = next((d for d in found if d[1] == 'device'), None)
        state = 'ready' if ready else next((d[1] for d in found if d[1] in ('unauthorized', 'offline')), 'none')
        L.log.turn('headset', (state, ready and ready[2]), 'headset: %s' % ('%s, ready' % (ready[2] or 'no name') if ready else {'none': 'none on a cable'}.get(state, state)))
        if ready and self.linked != (ready[0], ready[3]):
            if self.point(ready[0]):
                self.linked, self.linked_at = (ready[0], ready[3]), time.monotonic()
                L.way.woke()
            else:
                state = 'none'
        if not ready:
            self.linked = None
        with L.lock:
            if not L.up.is_set():
                return
            L.adb = {'adb': bool(self.adb), 'headset': state, 'name': ready[2] if ready else ''}
        if self.linked:
            self.wake(ready[0])
            self.open(ready[0])
        self.speak(state, ready)

    def point(self, serial):
        """The headset's localhost is this computer's, for our port alone."""
        port = 'tcp:%d' % self.L.port
        code, words = self.ask('-s', serial, 'reverse', port, port)
        if code != 0:
            self.L.log.turn('adb reverse', words or 'failed')
        return code == 0

    def wake(self, serial):
        """Whether it is awake: only read, never set, and no sensor of it is touched."""
        L = self.L
        code, words = self.ask('-s', serial, 'shell', 'dumpsys power | grep mWakefulness=; dumpsys vrpowermanager | grep State:')
        now = power(words) if code is not None else self.was
        if now != self.was:
            L.log.note('the headset is %s%s' % ({True: 'awake', False: 'asleep', None: 'silent on whether it is awake'}[now[0]], {True: ', on a head', False: ', off a head', None: ''}[now[1]]))
            if (now[0] and not self.was[0]) or (now[1] and not self.was[1]):
                L.way.woke()
        self.was = now
        with L.lock:
            L.awake = now[0]

    def open(self, serial):
        """Opens the page, brings its browser to the front or starts it again, if that is what is to be done now."""
        L = self.L
        with L.lock:
            pages, now = L.headset_pages(), time.monotonic()
            # a moment is left for a page already open in the headset to find the helper again by itself
            do = L.way.next(now, pages, L.awake, L.doc is not None and L.page is not None and now - self.linked_at > GRACE) if L.up.is_set() else None
            tries = L.way.tries
        if not do:
            return
        self.point(serial)  # (lost where another program started adb again)
        hidden = next((p.browser for p in pages if not p.seen and p.browser), '')
        if do == 'open':
            how = ('-a', 'android.intent.action.VIEW', '-d', 'http://localhost:%d/' % L.port)
        else:
            how = ('-a', 'android.intent.action.MAIN', '-c', 'android.intent.category.LAUNCHER', '-p', hidden) if hidden else ()
        L.log.note({'open': 'opening the page, try %d of %d' % (tries, TRIES), 'front': 'bringing its browser to the front, try %d of %d' % (tries, TRIES), 'again': 'starting the page there again'}[do])
        if how:
            code, words = self.ask('-s', serial, 'shell', 'am', 'start', *how)
            L.log.note('adb said: %s' % (words.strip() or 'nothing') + ('' if code == 0 and not adb_failed(words) else ' (it did not open)'))
        if do == 'again':
            L.tell('again', '', pages)

    def speak(self, state, ready):
        now = (bool(self.adb), state, ready[2] if ready else '')
        if now == self.said:
            return
        self.said = now
        if not self.adb:
            say('adb is not on this computer, so the headset is not set up for you.')
            say('The page is at http://localhost:%d/ for any browser on this computer.' % self.L.port)
        elif state == 'ready':
            say('Headset: %s, ready.' % (now[2] or 'one with no name'))
        elif state == 'unauthorized':
            say('Headset: put it on and press Allow USB debugging.')
        elif state == 'offline':
            say('Headset: it does not answer. Pull the cable out and put it back.')
        else:
            say('Headset: none on a cable yet. Plug it in and put it on.')


def watch(L, stop):
    w = Watch(L)
    while not stop.is_set():
        L.rest()
        if L.up.is_set():
            L.nudge.clear()
            w.look()
        else:
            w = Watch(L)
        if L.app:
            L.app.stands(L)
        if not L.up.is_set():
            L.up.wait()
        else:
            L.nudge.wait(LOOK)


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
    `allow CODE`, `refuse CODE`, `get adb`, `open`, `what happened`, `fell N` (how often it had to start this again). All that is decided is decided in this file."""

    def __init__(self):
        self.lock = threading.RLock()
        self.keys, self.asked, self.no, self.said, self.turned = [], None, [], {}, None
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
        """How things stand, and the step the window shows, each said when it changes."""
        with self.lock:
            s = L.status()
            state, step = {k: s[k] for k in ('awake', 'adb', 'headset', 'name')}, s['step']
            if state != self.said.get('state'):
                self.tell(state=state)
            if step != self.said.get('step'):
                self.tell(step=step)
            self.said = {'state': state, 'step': step}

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
            elif words == ['open']:
                L.open_it()
            elif words == ['what', 'happened']:
                self.tell(happened=L.log.told())
            elif len(words) == 2 and words[0] == 'fell' and words[1].isdigit():
                # (the list went with the one that fell)
                L.log.note('the helper had stopped by itself and was started again, %s in all' % words[1][:4])
        os.kill(os.getpid(), signal.SIGTERM)

    def get_adb(self, L):
        """Google's own copy, from Google, for this person: its licence lets nobody else hand it on. It is kept only if
        the Mac says that Google signed it."""
        folder, zipped = own_folder(), os.path.join(own_folder(), 'platform-tools.zip')
        new = os.path.join(folder, 'platform-tools.new')
        if L.getting == 'getting':
            return
        L.getting = 'getting'
        L.log.note('getting adb from Google')
        self.stands(L)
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
            L.getting = ''
            L.log.note('adb is here')
        except (OSError, subprocess.SubprocessError, zipfile.BadZipFile, KeyError) as e:
            L.getting = 'failed'
            L.log.note('adb did not arrive (%s)' % type(e).__name__)
        finally:
            self.stands(L)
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
    server, stop = None, threading.Event()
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
                if not L.taken:
                    L.taken = 'helper' if who('') else 'other'
                    L.log.note('port %d is taken by %s' % (L.port, {'helper': 'a helper run by hand', 'other': 'another program'}[L.taken]))
                    L.app.stands(L)
                time.sleep(LOOK)
        L.taken = ''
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
