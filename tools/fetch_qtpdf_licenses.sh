#!/bin/bash
# One-time (per Qt upgrade): downloads the license texts of the third-party
# code inside the Qt libraries the app ships, so build_app.sh can include
# them with the app. Review the files, then commit them.
#   bash tools/fetch_qtpdf_licenses.sh
#
#  licenses/qt/     Qt's own attribution pages (full license text per
#                   component) for the Qt version in .venv, for the modules
#                   the app ships: Core, GUI, Widgets, Network, D-Bus, SVG,
#                   OpenGL, QML, Quick and Image Formats. (Qt PDF's index
#                   links lead nowhere on doc.qt.io, so its texts come from
#                   upstream instead, below.)
#  licenses/qtpdf/  PDFium and the code it includes, from each project's
#                   source (see https://doc.qt.io/qt-6/qtpdf-licensing.html).
cd "$(dirname "$0")/.."
FAIL=0

# --- Qt's attribution pages -------------------------------------------------
QTVER=$(./.venv/bin/python -c "import PySide6; v = PySide6.__version__.split('.'); print(v[0] + '.' + v[1])" 2>/dev/null)
QTVER=${QTVER:-6}
OUTQT=licenses/qt
mkdir -p "$OUTQT"
BASE="https://doc.qt.io/qt-$QTVER"
INDEX=$(curl -fsSL "$BASE/licenses-used-in-qt.html") || {
    BASE="https://doc.qt.io/qt-6"; INDEX=$(curl -fsSL "$BASE/licenses-used-in-qt.html"); } || {
    echo "FAILED  Qt's license index (doc.qt.io)"; exit 1; }
echo "Qt attribution pages from $BASE"
PAGES=$(printf '%s' "$INDEX" \
    | grep -oE '(qtcore|qtgui|qtwidgets|qtnetwork|qtdbus|qtsvg|qtopengl|qtqml|qtquick|qtimageformats)-attribution-[A-Za-z0-9_.-]+\.html' \
    | sort -u)
if [ -z "$PAGES" ]; then echo "FAILED  no attribution links found on $BASE/licenses-used-in-qt.html"; exit 1; fi
COUNT=0
for p in $PAGES; do
    name="${p%.html}"
    if curl -fsSL "$BASE/$p" | textutil -convert txt -format html -stdin -stdout \
            > "$OUTQT/$name.txt" 2>/dev/null && [ -s "$OUTQT/$name.txt" ]; then
        COUNT=$((COUNT + 1))
    else
        echo "FAILED  $BASE/$p"; rm -f "$OUTQT/$name.txt"; FAIL=1
    fi
done
echo "ok      $COUNT Qt attribution pages in $OUTQT"

# --- Qt PDF: upstream license files -----------------------------------------
OUT=licenses/qtpdf
mkdir -p "$OUT"
get() {   # name url [base64]
    tmp=$(mktemp)
    if curl -fsSL "$2" -o "$tmp" && [ -s "$tmp" ]; then
        if [ "$3" = base64 ]; then base64 -D -i "$tmp" -o "$OUT/$1"; else mv "$tmp" "$OUT/$1"; fi
        echo "ok      $1 ($(wc -l < "$OUT/$1" | tr -d ' ') lines)"
    else
        echo "FAILED  $1  <- $2"; FAIL=1
    fi
    rm -f "$tmp"
}
get PDFium-LICENSE.txt       "https://pdfium.googlesource.com/pdfium/+/refs/heads/main/LICENSE?format=TEXT" base64
get Chromium-LICENSE.txt     "https://chromium.googlesource.com/chromium/src/+/refs/heads/main/LICENSE?format=TEXT" base64
get Abseil-LICENSE.txt       "https://raw.githubusercontent.com/abseil/abseil-cpp/master/LICENSE"
get FreeType-FTL.txt         "https://raw.githubusercontent.com/freetype/freetype/master/docs/FTL.TXT"
get HarfBuzz-COPYING.txt     "https://raw.githubusercontent.com/harfbuzz/harfbuzz/main/COPYING"
get ICU-LICENSE.txt          "https://raw.githubusercontent.com/unicode-org/icu/main/LICENSE"
get libjpeg-turbo-LICENSE.md "https://raw.githubusercontent.com/libjpeg-turbo/libjpeg-turbo/main/LICENSE.md"
get libpng-LICENSE.txt       "https://raw.githubusercontent.com/pnggroup/libpng/libpng16/LICENSE"
get zlib-LICENSE.txt         "https://raw.githubusercontent.com/madler/zlib/master/LICENSE"

if [ "$FAIL" = 0 ]; then echo "All texts downloaded."; else echo "Some downloads failed (see above)."; exit 1; fi
