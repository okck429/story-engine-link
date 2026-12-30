#!/usr/bin/env python3
"""Tries Story Engine Link as a person would, on a Mac that is thrown away after (GitHub's): python3 try.py ZIP

It opens the download, presses the buttons of its windows and reads its window and its menu, with a pretend Quest 3 on the
cable (a pretend adb that writes down each call, and a page of this file's own in the headset's place), then gets the real
adb from Google. Pictures of what was on screen go to seen/.
It refuses to run anywhere else, since it puts the app in Applications and changes this person's Library."""
import http.client
import json
import os
import re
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
    r = subprocess.run(words, capture_output=True, text=True, timeout=180, **more)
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


def words():
    """The window's words, but for a question's: [how it stands, the step, what to do, the note]."""
    said = osa('get value of static texts of (first window whose name is "%s")' % NAME)
    return '' if said.startswith('NO') else said


def in_front():
    """The app in front, as the Mac itself says. (System Events may name another for an app that came out of the menu bar.)"""
    return re.sub('^"[^"]*"="|"$', '', run('lsappinfo', 'info', '-only', 'name', run('lsappinfo', 'front', check=False), check=False))


def in_the_dock():
    """Whether it is an app of the Dock now, or of the menu bar alone. (The Dock keeps one lately used, too, with no dot.)"""
    return '"Foreground"' in run('lsappinfo', 'info', '-only', 'ApplicationType', 'story-engine-link', check=False)


def windows():
    said = osa('get name of windows')
    return [] if said.startswith('NO') or not said else said.split(', ')


def close_window():
    osa('click (first button of (first window whose name is "%s") whose subrole is "AXCloseButton")' % NAME)


def picture(name):
    """The window alone, cut out of the screen."""
    at = osa('get (position of window 1) & (size of window 1)')
    if not at.startswith('NO') and at.count(',') == 3:
        run('screencapture', '-x', '-R', at.replace(' ', ''), '%s/%s.png' % (SEEN, name), check=False)


def dark(on):
    run('osascript', '-e', 'tell application "System Events" to tell appearance preferences to set dark mode to %s' % ('true' if on else 'false'), check=False)
    time.sleep(1.5)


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
# where a person goes next, for its pictures alone: the steps in Story Engine's box and in the README are drawn from these. (What
# the Mac asks last, its password, is this machine's own, so it is looked at and shut.)
run('open', 'x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Security', check=False)
time.sleep(8)
shot('0-settings')
SETTINGS = '''tell application "System Events" to tell process "System Settings"
  set frontmost to true
  repeat with b in (get entire contents of window 1)
    try
      if (role of b is "AXButton") and ((name of b is "Open Anyway") or (title of b is "Open Anyway") or (description of b is "Open Anyway")) then
        click b
        return "pressed"
      end if
    end try
  end repeat
  return "not found"
end tell'''
print('Open Anyway:', run('osascript', '-e', SETTINGS, check=False))
print('what System Settings holds:', run('osascript', '-e', 'tell application "System Events" to tell process "System Settings" to get {name, value of static texts of (get entire contents of window 1)} of window 1', check=False)[:1500])
time.sleep(4)
shot('0-open-anyway')
for asks in ('CoreServicesUIAgent', 'SecurityAgent', 'System Settings'):
    print(asks, run('osascript', '-e', 'tell application "System Events" to tell process "%s" to get {value of static texts of windows, name of buttons of windows}' % asks, check=False))
run('osascript', '-e', 'tell application "System Events" to click button "Open Anyway" of window 1 of process "CoreServicesUIAgent"', check=False)
time.sleep(4)
shot('0-password')
run('osascript', '-e', 'tell application "System Events" to key code 53', check=False)
run('osascript', '-e', 'tell application "System Settings" to quit', check=False)
run('pkill', '-9', '-x', 'story-engine-link', check=False)  # (held back by the Mac, it never began)
# what Open Anyway does
run('xattr', '-dr', 'com.apple.quarantine', app)

# ---- a pretend Quest, and no other adb ----
for old in (HOME + '/Library/Android/sdk/platform-tools/adb', '/usr/local/bin/adb', '/opt/homebrew/bin/adb'):
    if os.path.lexists(old):
        run('sudo', 'mv', old, old + '.away')
QUEST = {'cable': os.path.join(TEMP, 'cable'), 'power': os.path.join(TEMP, 'power')}


def quest(cable, power='Awake'):
    """The headset on its cable ('device', 'unauthorized', or '' for none), and whether it is awake."""
    for name, said in (('cable', cable), ('power', power)):
        with open(QUEST[name], 'w') as f:
            f.write(said)


quest('device', 'Asleep')
with open(os.path.join(TEMP, 'adb'), 'w') as f:
    f.write('''#!/bin/sh
echo "$@" >> %s
C="$(cat %s)"
case "$*" in
  devices*) echo "List of devices attached"; [ -n "$C" ] && echo "2G0YC1ZF8B07WD  $C usb:1-1 model:Quest_3 transport_id:1";;
  *dumpsys*) echo "  mWakefulness=$(cat %s)";;
esac
exit 0
''' % (CALLS, QUEST['cable'], QUEST['power']))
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
said = until(lambda: 'Live is off' in words() and words()) or ''
time.sleep(1)
shot('2-window')
picture('window-live')
step('its window is there: Live is off, and the one thing to do', 'Switch Live on' in said and 'Once Live is on.' in said, said)
step('and in front', in_front() == NAME, in_front())
step('it is in the Dock', in_the_dock())
step('it has its own menu along the top', 'Window' in osa('get name of menu bar items of menu bar 1'), osa('get name of menu bar items of menu bar 1'))
step('Start with my Mac is ticked', osa('get value of checkbox 1 of window 1') == '1', osa('get value of checkbox 1 of window 1'))
step('and the button waits', osa('get enabled of button "Open it in the headset" of window 1') == 'false')
close_window()
step('closed, it goes on, out of the Dock', bool(until(lambda: not windows() and not in_the_dock() and helpers())), [windows(), in_the_dock(), helpers()])
run('open', '-a', 'Finder')
time.sleep(1)
run('open', '-a', NAME)
time.sleep(3)
shot('2-opened-again')
print('in front, by System Events:', run('osascript', '-e', 'tell application "System Events" to get name of every process whose frontmost is true', check=False), '; by the Mac:', in_front())
step('opened again, its window is back and in front', bool(until(lambda: windows() == [NAME] and in_front() == NAME and in_the_dock())), [windows(), in_front(), in_the_dock()])
step('with its own menu', 'Window' in osa('get name of menu bar items of menu bar 1'), osa('get name of menu bar items of menu bar 1'))
step('and there is one of it', len(run('pgrep', '-x', 'story-engine-link', check=False).split()) == 1)
osa('keystroke "w" using command down')
step('⌘W closes it', bool(until(lambda: not windows())), windows())
lines = menu()
shot('2-menu')
shut_menu()
step('its menu', lines[:2] == ['Show Window', 'Live is off'] and '✓ Start with my Mac' in lines and 'Quit ' + NAME in lines, lines)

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
def seen(name, *has, most=20):
    """The window comes to say these, and its picture is kept, light and dark."""
    said = until(lambda: all(h in words() for h in has) and words(), most)
    picture('window-' + name)
    step('the window: ' + name, bool(said), said or words())


opened = lambda: [c for c in calls() if 'am start' in c]
step('its window is closed, and it is not in the Dock', not windows() and not in_the_dock(), [windows(), in_the_dock()])
run('open', '-a', 'Finder')
quest('')
ask('/live/status?live=on&new=1')
step('Live on: in the Dock, and nothing comes to the front', bool(until(in_the_dock)) and not windows() and in_front() == 'Finder', [in_the_dock(), windows(), in_front()])
run('open', '-a', NAME)
seen('plug', 'No headset on a cable', 'Plug the headset in')
quest('unauthorized')
seen('allow', 'Press Allow in the headset')
quest('device', 'Asleep')
ask('/live/page', 'PUT', body=b'<!doctype html>page', X_Live_Tag='a')
ask('/live/doc', 'PUT', body=b'{"doc":{}}')
seen('wear', 'Quest 3, asleep', 'Put the headset on')
step('asleep, nothing is opened in it', opened() == [], opened())
quest('device')
seen('opening', 'Opening in the headset')
step('awake, the page opens in it', bool(until(opened)), opened())
# the page in the headset: a line held open, by what a Quest's browser calls itself
page = http.client.HTTPConnection('127.0.0.1', 8777, timeout=60)
page.request('GET', '/live/events?id=page', headers={'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64; Quest 3) OculusBrowser/41 Chrome/146 VR Safari/537.36'})
heard = page.getresponse()
ask('/live/says?id=page&n=1&shown=1&vr=0&enter=1')
seen('enter', 'Press Enter VR', 'your scene is open', 'This starts it again')
ask('/live/says?id=page&n=2&shown=1&vr=1&enter=1')
seen('inside', 'You are in', 'in VR')
dark(True)
picture('window-inside-dark')
ask('/live/says?id=page&n=3&shown=1&vr=0&enter=1')
seen('enter-dark', 'Press Enter VR')
dark(False)
press('Open it in the headset')
got = until(lambda: b'again' in heard.fp.readline(), 15)
step('Open it in the headset starts the page there again', bool(got))
step('and opens no second', len(opened()) == 1, opened())
press('What happened')
time.sleep(1)
picture('window-copied')
said = run('pbpaste', check=False)
print(said)
step('What happened is on the clipboard, with nothing private in it', said.startswith('Story Engine Link ') and 'Live on' in said and '2G0YC1ZF8B07WD' not in said and KEY not in said and HOME not in said)
page.close()
lines = menu()
shot('4-menu-live')
shut_menu()
step('the menu says how it stands', lines[:1] == ['Show Window'] and lines[1:2] != ['Live is off'], lines)
close_window()
time.sleep(1)
step('closed with Live on, it stays in the Dock', in_the_dock() and not windows(), [in_the_dock(), windows()])
ask('/live/status?live=off')
step('Live off: out of the Dock', bool(until(lambda: not in_the_dock())))
n = len(calls())
time.sleep(5)
step('and adb is left alone', len(calls()) == n, calls()[n:])

# ---- a fall, and quitting ----
one = helpers()
run('kill', '-9', *one)
step('a helper that falls is started again', bool(until(lambda: helpers() and helpers() != one and ask('/live/status')[0] == 200)), [one, helpers()])
menu()
osa('click menu item "Quit %s" of menu 1 of menu bar item 1 of last menu bar' % NAME)
step('Quit stops both', bool(until(lambda: not helpers() and ask('/live/status')[0] == 0)), helpers())

# ---- started with the Mac: the Mac says so in what it opens it with, which is done here in its place ----
with open(os.path.join(TEMP, 'login.swift'), 'w') as f:
    f.write('''import AppKit
let how = NSWorkspace.OpenConfiguration()
let said = NSAppleEventDescriptor(eventClass: 0x6165_7674, eventID: 0x6F61_7070, targetDescriptor: nil, returnID: -1, transactionID: 0)
said.setParam(NSAppleEventDescriptor(enumCode: 0x6C67_6974), forKeyword: 0x7072_6474)
how.appleEvent = said
how.activates = false
var done = false
NSWorkspace.shared.openApplication(at: URL(fileURLWithPath: CommandLine.arguments[1]), configuration: how) { app, error in
    print(app?.processIdentifier ?? 0, error?.localizedDescription ?? "opened")
    done = true
}
while !done { RunLoop.main.run(until: Date() + 0.1) }
''')
print(run('swift', os.path.join(TEMP, 'login.swift'), '/Applications/%s.app' % NAME, check=False))
step('started with the Mac, it runs', bool(until(lambda: helpers() and ask('/live/status')[0] == 200, 40)))
time.sleep(4)
shot('5-started-with-the-mac')
step('with no window, and not in the Dock', not windows() and not in_the_dock(), [windows(), in_the_dock()])
run('open', '-a', NAME)
step('and opened then, its window comes', bool(until(lambda: windows() == [NAME])), windows())
osa('keystroke "q" using command down')
step('⌘Q quits it', bool(until(lambda: not helpers())), helpers())

# ---- adb from Google ----
run('sudo', 'mv', ADB, ADB + '.away')
run('open', '/Applications/%s.app' % NAME)
said = until(lambda: 'adb is missing' in words() and words()) or ''
time.sleep(1)
picture('window-adb')
step('with no adb its window says so', 'Get adb from Google' in said, said)
press('Get adb from Google…')
said = until(lambda: 'terms' in window() and window()) or ''
shot('5-adb')
step('it asks before it gets Google\'s', bool(said), said)
press('Get It')
step('adb came, signed by Google', bool(until(lambda: os.path.exists(KEPT + '/platform-tools/adb'), 120)), os.path.exists(KEPT + '/platform-tools/adb') and run(KEPT + '/platform-tools/adb', 'version', check=False).splitlines()[:2])
print(run('ls', '-laR', KEPT, check=False))
step('and the window goes on', bool(until(lambda: 'Switch Live on' in words())), words())
step('nothing was written inside the app', run('codesign', '--verify', '--strict', '--deep', '/Applications/%s.app' % NAME, check=False) == '')
print(run('log', 'show', '--last', '15m', '--style', 'compact', '--predicate', 'process == "story-engine-link" AND eventMessage CONTAINS "%s:"' % NAME, check=False)[-3000:])
print('\n%s' % ('All as it should be.' if not wrong else 'WRONG: ' + '; '.join(wrong)))
sys.exit(1 if wrong else 0)
