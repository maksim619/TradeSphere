#!/usr/bin/env bash
# Build iOS IPA (unsigned) on macOS with Xcode installed.
# Requires: brew install autoconf automake libtool pkg-config cmake
#           pip install kivy-ios
# Output: TradeSphere-unsigned.ipa (re-sign with Sideloadly/AltStore/Apple ID to install on iPhone).

set -euo pipefail
cd "$(dirname "$0")/.."

if [[ "$(uname)" != "Darwin" ]]; then
  echo "iOS build is possible only on macOS with Xcode." >&2
  exit 1
fi

brew install libjpeg autoconf automake libtool pkg-config cmake
brew link libtool || true
python3 -m pip install --upgrade pip wheel
python3 -m pip install cython==0.29.36 kivy-ios

toolchain build hostpython3
toolchain build python3 kivy pillow pyobjus --platform=iphoneos-arm64
toolchain pip install python-dotenv PyPDF2 beautifulsoup4 soupsieve certifi

rm -rf ios_src TradeSphere-ios build Payload TradeSphere-unsigned.ipa
mkdir -p ios_src
cp main.py ios_src/
cp -R app assets ios_src/
toolchain create TradeSphere ios_src

python3 - <<'PY'
from pathlib import Path
import plistlib

plists = set(Path("TradeSphere-ios").glob("*-Info.plist"))
plists.update(Path("TradeSphere-ios").rglob("*-Info.plist"))
if not plists:
    raise SystemExit("Info.plist not found in TradeSphere-ios")
for plist_path in sorted(plists):
    with plist_path.open("rb") as fh:
        data = plistlib.load(fh)
    data["UIFileSharingEnabled"] = True
    data["LSSupportsOpeningDocumentsInPlace"] = True
    data["UISupportedInterfaceOrientations"] = ["UIInterfaceOrientationPortrait"]
    data["UISupportedInterfaceOrientations~ipad"] = [
        "UIInterfaceOrientationPortrait",
        "UIInterfaceOrientationPortraitUpsideDown",
    ]
    with plist_path.open("wb") as fh:
        plistlib.dump(data, fh)
    print("Patched", plist_path)
PY

PROJ=$(ls -d TradeSphere-ios/*.xcodeproj | head -n 1)
SCHEME=$(xcodebuild -list -project "$PROJ" | awk '/Schemes:/{f=1;next} f&&NF{print $1;exit}')
xcodebuild -project "$PROJ" -scheme "$SCHEME" -configuration Debug \
  -sdk iphoneos -destination 'generic/platform=iOS' \
  -derivedDataPath build \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY="" build

APP=$(find build/Build/Products/Debug-iphoneos -maxdepth 1 -name "*.app" -type d | head -n 1)
mkdir -p Payload
cp -R "$APP" Payload/
zip -r TradeSphere-unsigned.ipa Payload
echo "Готово: TradeSphere-unsigned.ipa (подпишите своим Apple ID через Sideloadly/AltStore)"
