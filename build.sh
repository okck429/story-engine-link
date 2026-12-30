#!/bin/bash
# Builds Story Engine Link on a Mac, for Apple silicon and Intel both: out/Story Engine Link.app and its zip.
# Needs Xcode's command line tools, and the internet for the Python that goes inside.
set -euo pipefail
cd "$(dirname "$0")"
if [ -e out ]; then echo "out/ is here from an earlier build: move it away first" >&2; exit 1; fi

# Python for the helper, which a Mac does not have of itself (python-build-standalone, by Astral), each file held to
# its sum. Only what the helper needs is unpacked.
TAG=20260728
PY=3.13.14
SUM_arm64=aa2a054f5e04bde63ae199e3bb6bbb634e457423efd294842deeb1299e7e5932
SUM_x86_64=aa73c37aebebe3b7264dce1e49923719ab0ac0fc590353adf393eee3e2041c18
LEAVE=(include share 'lib/tcl*' 'lib/tk*' 'lib/itcl*' 'lib/thread*' 'lib/libtcl*' 'lib/libtk*' lib/pkgconfig
  test idlelib tkinter turtledemo ensurepip site-packages pydoc_data unittest sqlite3 'config-*' '_tkinter*' '_test*' '_sqlite3*'
  'bin/pip*' 'bin/idle*' 'bin/pydoc*' 'bin/2to3*' 'bin/*-config')

APP="out/Story Engine Link.app"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
VERSION=$(sed -n 's/^VERSION = \([0-9]*\)$/\1/p' story-engine-live.py)
sed "s/@VERSION@/$VERSION/" Info.plist > "$APP/Contents/Info.plist"
cp story-engine-live.py AppIcon.icns LICENSES.txt "$APP/Contents/Resources/"
# the window's drawings (the page's own, first-*, stay here)
mkdir "$APP/Contents/Resources/art"
for f in art/*.png; do case $f in art/first-*) ;; *) cp "$f" "$APP/Contents/Resources/art/";; esac; done

leave=()
for x in "${LEAVE[@]}"; do leave+=(--exclude "*/$x"); done
for kind in arm64 x86_64; do
  swiftc -O -target "$kind-apple-macos13.0" main.swift -o "out/link-$kind"
  if [ $kind = arm64 ]; then long=aarch64; else long=x86_64; fi
  sum=SUM_$kind
  curl -fsSL -o "out/python-$kind.tar.gz" "https://github.com/astral-sh/python-build-standalone/releases/download/$TAG/cpython-$PY%2B$TAG-$long-apple-darwin-install_only_stripped.tar.gz"
  echo "${!sum}  out/python-$kind.tar.gz" | shasum -a 256 -c -
  mkdir "$APP/Contents/Resources/python-$kind"
  tar xzf "out/python-$kind.tar.gz" -C "$APP/Contents/Resources/python-$kind" --strip-components 1 "${leave[@]}"
done
lipo -create out/link-arm64 out/link-x86_64 -output "$APP/Contents/MacOS/story-engine-link"

# Signed by nobody in particular (Apple's paid signing comes if Story Engine is sold), but signed: a Mac calls an app
# with no signature at all damaged, and offers no way to open it.
find "$APP/Contents/Resources" -type f -print0 | while IFS= read -r -d '' f; do
  if file -b "$f" | grep -q Mach-O; then codesign --force --sign - "$f"; fi
done
codesign --force --sign - "$APP"
codesign --verify --strict --deep "$APP"
(cd out && ditto -c -k --keepParent "Story Engine Link.app" Story-Engine-Link.zip)
du -sh "$APP" out/Story-Engine-Link.zip
