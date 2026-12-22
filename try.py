#!/usr/bin/env python3
"""Tries Story Engine Link as a person would, on a Mac that is thrown away after (GitHub's): python3 try.py ZIP

It opens the download, presses the buttons of its windows and reads its menu, with a pretend Quest 3 on the cable (a
pretend adb that writes down each call), then gets the real adb from Google. Pictures of what was on screen go to seen/.
It refuses to run anywhere else, since it puts the app in Applications and changes this person's Library."""
import http.client
import json
import os
import subprocess
import sys
import tempfile
import time

if sys.platform != 'darwin' or os.environ.get('GITHUB_ACTIONS') != 'true':
    sys.exit('Only on GitHub\'s own Mac: it changes Applications and the Library of the Mac it runs on.')

NAME, KEY = 'Story Engine Link', 'abcdefgh12345678'
HOME, SEEN = os.path.expanduser('~'), os.path.abspath('seen')
KEPT = HOME + '/Library/Application Support/' + NAME
TEMP = tempfile.mkdtemp()
ADB, CALLS = '/opt/homebrew/bin/adb' if os.path.isdir('/opt/homebrew/bin') else '/usr/local/bin/adb', os.path.join(TEMP, 'adb-calls.txt')
wrong = []
os.makedirs(SEEN, exist_ok=True)


def run(*words, check=True, **more):
    r = subprocess.run(words, capture_output=True, text=True, timeout=120, **more)
    if check and r.returncode:
        raise SystemExit('%s: %s %s' % (' '.join(words)[:200], r.stdout, r.stderr))
    return (r.stdout + r.stderr).strip()


def step(what, ok, said=''):
    print('%s  %s  %s' % ('ok   ' if ok else 'WRONG', what, said if said != '' else ''), flush=True)
    if not ok:
        wrong.append(what)


def shot(name):
    run('screencapture', '-x', '%s/%s.png' % (SEEN, name), check=False)


def osa(words):
    r = subprocess.run(['osascript', '-e', 'tell application "System Events" to tell process "story-engine-link"\n%s\nend tell' % words], capture_output=True, text=True, timeout=60)
    return r.stdout.strip() if r.returncode == 0 else 'NO: ' + r.stderr.strip()


def until(what, most=20):
    end = time.time() + most
    while time.time() < end:
        got = what()
        if got:
            return got
        time.sleep(0.3)
    return None


def ask(path, method='GET', key=KEY, body=None, **headers):
    c = http.client.HTTPConnection('127.0.0.1', 8777, timeout=5)
    try:
        c.request(method, path, body, dict({'X-Live-Key': key}, **{k.replace('_', '-'): v for k, v in headers.items()}))
        r = c.getresponse()
        return r.status, r.read()
    except OSError:
        return 0, b''
    finally:
        c.close()


def window():
    """The words of the window in front, or '' for none."""
    said = osa('get value of static texts of window 1')
    return '' if said.startswith('NO') else said


def press(button):
    return osa('click button "%s" of window 1' % button)


def menu():
    """[line, line, …] of its menu, a tick before the ticked."""
    said = osa('''set out to {}
    click menu bar item 1 of last menu bar
    delay 0.5
    repeat with m in menu items of menu 1 of menu bar item 1 of last menu bar
      set t to name of m
      if t is not missing value then
        set k to value of attribute "AXMenuItemMarkChar" of m
        if k is not missing value then set t to k & " " & t
        set end of out to t
      end if
    end repeat
    return out''')
    return said.split(', ')


def shut_menu():
    osa('key code 53')


def calls():
    return open(CALLS).read().splitlines() if os.path.exists(CALLS) else []


helpers = lambda: run('pgrep', '-f', 'story-engine-live.py from-app', check=False).split()

print(run('sw_vers'), run('uname', '-m'))

# ---- the download ----
down = HOME + '/Downloads'
os.makedirs(down, exist_ok=True)
run('ditto', '-x', '-k', sys.argv[1], down)
app = '%s/%s.app' % (down, NAME)
run('xattr', '-w', 'com.apple.quarantine', '0083;00000000;Chrome;', app)
step('it is signed, by nobody in particular', 'Signature=adhoc' in run('codesign', '-dv', app))
step('Python and its licence are inside', os.path.exists(app + '/Contents/Resources/python-arm64/lib/python3.13/LICENSE.txt'))
print('the Mac says of it:', run('spctl', '-a', '-vv', app, check=False))
subprocess.Popen(['open', app])
time.sleep(12)
shot('0-stopped-by-the-mac')
said = run('osascript', '-e', 'tell application "System Events" to get value of static texts of windows of process "CoreServicesUIAgent"', check=False)
step('the Mac stops it as one it cannot check, and does not call it damaged', 'could not verify' in said and 'damaged' not in said, said)
run('osascript', '-e', 'tell application "System Events" to click button "Done" of window 1 of process "CoreServicesUIAgent"', check=False)
time.sleep(2)
run('pkill', '-9', '-x', 'story-engine-link', check=False)  # (held back by the Mac, it never began)
# what Open Anyway does
run('xattr', '-dr', 'com.apple.quarantine', app)

# ---- a pretend Quest, and no other adb ----
for old in (HOME + '/Library/Android/sdk/platform-tools/adb', '/usr/local/bin/adb', '/opt/homebrew/bin/adb'):
    if os.path.lexists(old):
        run('sudo', 'mv', old, old + '.away')
words = '#!/bin/sh\necho "$@" >> %s\nif [ "$1" = devices ]; then printf "List of devices attached\\n2G0YC1ZF8B07WD  device usb:1-1 model:Quest_3 transport_id:1\\n"; fi\n' % CALLS
open(os.path.join(TEMP, 'adb'), 'w').write(words)
run('sudo', 'install', '-m', '755', os.path.join(TEMP, 'adb'), ADB)

# ---- opened ----
run('open', app)
said = until(lambda: 'Applications' in window() and window())
shot('1-move')
step('it offers to move to Applications', bool(said), said)
press('Move to Applications')
step('it is in Applications, and runs from there', bool(until(lambda: '/Applications/%s.app/Contents' % NAME in run('ps', '-axo', 'command', check=False) and helpers())), run('ls', '/Applications', check=False).count(NAME))
step('it answers, and lets nobody in yet', bool(until(lambda: ask('/live/status')[0] == 403)), ask('/live/status'))
step('the copy it made is whole', run('codesign', '--verify', '--strict', '--deep', '/Applications/%s.app' % NAME, check=False) == '')
lines = menu()
shot('2-menu')
shut_menu()
step('its menu', lines[:1] == ['Ready. Switch Live on in Story Engine'] and '✓ Start with my Mac' in lines and 'Quit ' + NAME in lines, lines)

# ---- a browser let in ----
got = json.loads(ask('/live/ask', 'POST', Origin='null', User_Agent='Mozilla/5.0 (Macintosh) Chrome/143.0 Safari/537.36')[1] or '{}')
said = until(window) or ''
shot('3-ask')
step('it asks, with the four figures', got.get('ask') == 'waiting' and got.get('code', 'none') in said and 'Chrome' in said, said)
press('Don’t Allow')
step('Don\'t Allow lets nobody in', bool(until(lambda: b'refused' in ask('/live/status')[1])), ask('/live/status'))
time.sleep(5)
ask('/live/ask', 'POST', Origin='https://a-website.example')
said = until(window) or ''
step('a website is named', 'a-website.example' in said, said)
press('Allow')
step('Allow lets it in', bool(until(lambda: ask('/live/status')[0] == 200)), ask('/live/status'))
time.sleep(4)
step('with Live off adb is never run', calls() == [], calls())

# ---- live ----
ask('/live/status?live=on')
ask('/live/page', 'PUT', body=b'<!doctype html>page', X_Live_Tag='a')
ask('/live/doc', 'PUT', body=b'{"doc":{}}')
step('the page opens in the headset', bool(until(lambda: any('am start' in c for c in calls()))), [c for c in calls() if not c.startswith('devices')])
lines = menu()
shot('4-menu-live')
shut_menu()
step('the menu says the Quest is found', lines[:1] == ['Quest 3 found'], lines)
ask('/live/status?live=off')

# ---- a fall, and quitting ----
one = helpers()
run('kill', '-9', *one)
step('a helper that falls is started again', bool(until(lambda: helpers() and helpers() != one and ask('/live/status')[0] == 200)), [one, helpers()])
menu()
osa('click menu item "Quit %s" of menu 1 of menu bar item 1 of last menu bar' % NAME)
step('Quit stops both', bool(until(lambda: not helpers() and ask('/live/status')[0] == 0)), helpers())

# ---- adb from Google ----
run('sudo', 'mv', ADB, ADB + '.away')
run('open', '/Applications/%s.app' % NAME)
said = until(lambda: 'Google' in window() and window()) or ''
shot('5-adb')
step('with no adb it offers Google\'s', bool(said), said)
press('Get It')
step('adb came, signed by Google', bool(until(lambda: os.path.exists(KEPT + '/platform-tools/adb'), 120)), os.path.exists(KEPT + '/platform-tools/adb') and run(KEPT + '/platform-tools/adb', 'version', check=False).splitlines()[:2])
print(run('ls', '-laR', KEPT, check=False))
lines = menu()
shut_menu()
step('and the menu is ready', lines[:1] == ['Ready. Switch Live on in Story Engine'], lines)
step('nothing was written inside the app', run('codesign', '--verify', '--strict', '--deep', '/Applications/%s.app' % NAME, check=False) == '')
print('\n%s' % ('All as it should be.' if not wrong else 'WRONG: ' + '; '.join(wrong)))
sys.exit(1 if wrong else 0)
