#!/bin/bash
# Builds "Lined Binder.app" into ./dist. Run after setup.sh.
#   bash build_app.sh               app for this Mac's processor (ad-hoc signed:
#                                   fine for your own Macs and testers)
#   bash build_app.sh --universal   one app for Apple Silicon AND Intel Macs
#                                   (needs universal2 Python + PySide6; checked below)
#   bash build_app.sh --public      public release build: Problem Report becomes a
#                                   locally saved diagnostic report (no support channel)
# Signing and notarization (public release), with an Apple Developer account:
#   SIGN_ID="Developer ID Application: Your Name (TEAMID)" \
#   NOTARY_PROFILE="lined-binder" bash build_app.sh --public
#   (create the profile once: xcrun notarytool store-credentials lined-binder \
#        --apple-id you@example.com --team-id TEAMID)
set -e
cd "$(dirname "$0")"
ARCH_ARGS=()
PUBLIC=0
for arg in "$@"; do [ "$arg" == "--public" ] && PUBLIC=1; done
if [ "$PUBLIC" == "1" ]; then
    # Flip the flag for this build only; restore the source file afterwards.
    cp linedbinder/build_info.py linedbinder/build_info.py.bak
    trap 'mv -f linedbinder/build_info.py.bak linedbinder/build_info.py' EXIT
    sed -i '' 's/^PUBLIC_BUILD = False/PUBLIC_BUILD = True/' linedbinder/build_info.py
fi
if [[ " $* " == *" --universal "* ]]; then
    PY_ARCHS=$(lipo -archs "$(./.venv/bin/python -c 'import sys; print(sys.executable)')" 2>/dev/null || true)
    QT_LIB=$(./.venv/bin/python -c 'import PySide6, os; print(os.path.join(os.path.dirname(PySide6.__file__), "QtCore.abi3.so"))')
    QT_ARCHS=$(lipo -archs "$QT_LIB" 2>/dev/null || true)
    echo "Python: $PY_ARCHS   PySide6: $QT_ARCHS"
    if [[ "$PY_ARCHS" != *x86_64* || "$PY_ARCHS" != *arm64* || "$QT_ARCHS" != *x86_64* || "$QT_ARCHS" != *arm64* ]]; then
        echo "Can't build universal: Python and PySide6 must both contain x86_64 and arm64."
        echo "(python.org's installer is universal; Homebrew's Python isn't.)"
        exit 1
    fi
    ARCH_ARGS=(--target-arch universal2)
fi
./.venv/bin/python -m pip install "pyinstaller>=6.10,<7"
./.venv/bin/python -m PyInstaller --noconfirm --windowed --name "Lined Binder" "${ARCH_ARGS[@]}" \
    --osx-bundle-identifier com.linedbinder.app \
    --icon resources/LinedBinder.icns \
    --add-data "README_APP.txt:." --add-data "LICENSE:." \
    --add-data "THIRD_PARTY_NOTICES.md:." app.py
# Qt Virtual Keyboard is GPL-3.0-only for open-source users (not LGPL), and an
# on-screen keyboard is never used here: take it, and any links to it, out.
APP_DIR="dist/Lined Binder.app"
find "$APP_DIR" -iname '*virtualkeyboard*' -prune -exec rm -rf {} +
find "$APP_DIR" -type l ! -exec test -e {} \; -delete
if find "$APP_DIR" -iname '*virtualkeyboard*' | grep -q .; then
    echo "Qt Virtual Keyboard is still in the app; stopping."; exit 1
fi
echo "Qt Virtual Keyboard removed from the app."
# Full license texts: LGPL/GPL (Qt), and the exact texts of the installed
# pypdf, NumPy, Python and PyInstaller.
LIC="dist/licenses"
rm -rf "$LIC"; mkdir -p "$LIC"
cp licenses/LGPL-3.0.txt licenses/GPL-3.0.txt "$LIC/"
for d in qt:"Qt third-party" qtpdf:"Qt PDF third-party"; do
    src="licenses/${d%%:*}"; dst="$LIC/${d#*:}"
    if [ -d "$src" ] && ls "$src"/* >/dev/null 2>&1; then
        mkdir -p "$dst"; cp "$src"/* "$dst/"
    else
        echo "$src is empty: run bash tools/fetch_qtpdf_licenses.sh first."; exit 1
    fi
done
./.venv/bin/python - "$LIC" <<'PY'
import importlib.metadata as m, os, shutil, sys, sysconfig
out = sys.argv[1]
for dist in ("pypdf", "numpy", "pyinstaller", "PySide6", "PySide6_Essentials",
             "PySide6_Addons", "shiboken6"):
    try:
        d = m.distribution(dist)
    except m.PackageNotFoundError:
        continue
    for f in d.files or []:
        name = str(f)
        if ("LICEN" in name.upper() or "COPYING" in name.upper()) and "/" in name \
                and name.count("/") <= 3:
            dst = os.path.join(out, f"{dist}-{os.path.basename(name)}")
            if not os.path.exists(dst):
                shutil.copy(d.locate_file(f), dst)
psf = os.path.join(sysconfig.get_paths()["stdlib"], "LICENSE.txt")
shutil.copy(psf if os.path.exists(psf) else "licenses/Python-PSF-fallback.txt",
            os.path.join(out, "Python-LICENSE.txt"))
print("License texts bundled:", ", ".join(sorted(os.listdir(out))))
PY
ditto "$LIC" "dist/Lined Binder.app/Contents/Resources/licenses"
if [ -n "$SIGN_ID" ]; then
    # Developer ID signature with the hardened runtime (needed for notarization).
    # --deep signs every nested library and framework with the same identity.
    codesign --force --deep --timestamp --options runtime \
        --entitlements packaging_entitlements.plist --sign "$SIGN_ID" "dist/Lined Binder.app"
    codesign --verify --deep --strict --verbose=2 "dist/Lined Binder.app"
else
    # Ad-hoc signature so macOS will launch it on this machine.
    codesign --force --deep --sign - "dist/Lined Binder.app"
fi
# Package for sharing: the app plus "Read Me First.txt" in one folder,
# zipped with ditto (keeps the bundle's symlinks and signature intact).
VERSION=$(./.venv/bin/python -c "import linedbinder; print(linedbinder.__version__)")
PKG="dist/Lined Binder $VERSION"
rm -rf "$PKG" "$PKG.zip"
mkdir -p "$PKG"
ditto "dist/Lined Binder.app" "$PKG/Lined Binder.app"
cp README_APP.txt "$PKG/Read Me First.txt"
cp LICENSE "$PKG/LICENSE.txt"
cp THIRD_PARTY_NOTICES.md "$PKG/Third-Party Notices.txt"
ditto "$LIC" "$PKG/Licenses"
if [ -n "$SIGN_ID" ] && [ -n "$NOTARY_PROFILE" ]; then
    # Notarize the app, staple the ticket, then zip the stapled copy.
    ditto -c -k --keepParent "dist/Lined Binder.app" "dist/notarize.zip"
    xcrun notarytool submit "dist/notarize.zip" --keychain-profile "$NOTARY_PROFILE" --wait
    xcrun stapler staple "dist/Lined Binder.app"
    rm -rf "$PKG/Lined Binder.app"; ditto "dist/Lined Binder.app" "$PKG/Lined Binder.app"
    spctl --assess --type execute --verbose "$PKG/Lined Binder.app"
    rm -f "dist/notarize.zip"
fi
ditto -c -k --keepParent "$PKG" "$PKG.zip"
echo "Built: dist/Lined Binder.app"
echo "To share: $PKG.zip  (app + Read Me First.txt)"
