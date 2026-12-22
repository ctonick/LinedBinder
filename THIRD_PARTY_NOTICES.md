# Third-party software

Lined Binder is MIT-licensed (see LICENSE). The built app also includes the
following software, each under its own license. The full license texts ship
with the app: in the release zip's `Licenses` folder, and inside the app at
`Lined Binder.app/Contents/Resources/licenses`. They are collected from the
exact packages the app was built with, so they match the bundled versions.

## Qt for Python (PySide6, Shiboken6) and Qt

- License: GNU Lesser General Public License v3 (LGPL-3.0). Full texts of the
  LGPL-3.0 and of the GPL-3.0 it builds on are in the Licenses folder
  (`LGPL-3.0.txt`, `GPL-3.0.txt`), with any license files the PySide6,
  PySide6_Essentials, PySide6_Addons and shiboken6 packages carry.
- Only LGPL-licensed Qt modules are shipped. Qt Virtual Keyboard, which Qt
  offers to open-source users under the GPL only, is removed from the app at
  build time; Lined Binder doesn't use it.
- Project: https://www.qt.io/qt-for-python
- The app uses the unmodified PySide6/Qt 6.12 libraries as separate shared
  libraries inside the app bundle (Contents/Frameworks). You may replace them
  with your own build of the same version; running from source with your own
  PySide6 installation (see README.md) does exactly that.
- Source code for the exact version used: the PySide6 6.12 source on PyPI
  (https://pypi.org/project/PySide6/#files) and the Qt 6.12 sources at
  https://download.qt.io/official_releases/qt/6.12/ (also
  https://code.qt.io).
- Qt PDF (LGPL-3.0) includes PDFium and code it incorporates: Chromium (BSD
  3-Clause), Abseil (Apache-2.0), FreeType (FreeType License), HarfBuzz (MIT),
  ICU (Unicode License), libjpeg-turbo (IJG, BSD 3-Clause, zlib), libpng
  (libpng License) and zlib (zlib License). Their full texts are in the
  Licenses folder under `Qt PDF third-party`; Qt's list is at
  https://doc.qt.io/qt-6/qtpdf-licensing.html. Portions of this software are
  copyright © The FreeType Project (https://freetype.org). All rights
  reserved.
- The other Qt libraries the app ships (Core, GUI, Widgets, Network, D-Bus,
  SVG, OpenGL, QML, Quick and the image format plugins) also contain
  third-party code, such as PCRE2, double-conversion, HarfBuzz, libpng,
  libjpeg-turbo, libtiff, libwebp, zlib and the Unicode data. Qt's attribution
  page for each, with its full license text, is in the Licenses folder under
  `Qt third-party` (the list covers every platform, so some entries don't
  apply to macOS). Qt's list is at
  https://doc.qt.io/qt-6/licenses-used-in-qt.html.

## pypdf

- License: BSD 3-Clause. Full text: `pypdf-LICENSE` in the Licenses folder.
- Project: https://github.com/py-pdf/pypdf
- Copyright (c) 2006-2008, Mathieu Fenniak; (c) 2007, Ashish Kulkarni;
  (c) 2014, Steve Witham; and pypdf contributors.

## NumPy (used for Dark page appearance)

- License: BSD 3-Clause. Full text, including the notices for the libraries
  bundled in NumPy's macOS builds (such as OpenBLAS, BSD 3-Clause, and the
  GCC runtime libraries): `numpy-LICENSE.txt` in the Licenses folder.
- Project: https://numpy.org
- Copyright (c) 2005-2025, NumPy Developers.

## Python

- License: Python Software Foundation License, with the licenses of the
  software incorporated in Python: `Python-LICENSE.txt` in the Licenses
  folder.
- https://docs.python.org/3/license.html

## PyInstaller (used to build the app)

- License: GPL-2.0 with a special exception allowing the bundled bootloader in
  distributed apps of any license. Text: the `pyinstaller-` files in the
  Licenses folder.
- https://pyinstaller.org/en/stable/license.html
