#!/usr/bin/env python3
"""
Pre-release scan of a clean copy of the repository: finds production names,
personal details and stray paths before anything is published.

    python tools/release_scan.py <folder> [terms file]

The terms file (one word or phrase per line, # for comments) is private: keep
it outside the repository, e.g. tests/private/forbidden_terms.txt. Built-in
checks also flag email addresses, phone numbers and local paths. Text inside
PDFs (and their metadata) is scanned too. Exit status 1 if anything is found.
"""
import os
import re
import sys

GENERIC = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "email address"),
    (re.compile(r"\b\d{3}[-. ]\d{3}[-. ]\d{4}\b"), "phone number"),
    (re.compile(r"/Users/\w+|/home/\w+|/mnt/\w+|C:\\\\Users"), "local path"),
]
ALLOWED_EMAILS = {"noreply@anthropic.com"}
SKIP_DIRS = {".git", ".venv", "__pycache__", "build", "dist", "private",
             "qt", "qtpdf"}    # upstream license texts (licenses/qt, licenses/qtpdf)
TEXT_EXT = {".py", ".md", ".txt", ".sh", ".command", ".plist", ".json", ".cfg", ".toml",
            ".yml", ".yaml", ".gitignore", ""}


def pdf_text(path):
    try:
        from pypdf import PdfReader
        r = PdfReader(path)
        meta = " ".join(str(v) for v in (r.metadata or {}).values())
        return meta + "\n" + "\n".join((p.extract_text() or "") for p in r.pages)
    except Exception as exc:                       # unreadable PDF: report it
        return f"<unreadable: {exc}>"


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    terms = []
    if len(sys.argv) > 2:
        for ln in open(sys.argv[2], encoding="utf-8"):
            ln = ln.strip()
            if ln and not ln.startswith("#"):
                terms.append(ln)
    term_res = [(re.compile(r"(?<![A-Za-z])" + re.escape(t) + r"(?![A-Za-z])", re.I), t)
                for t in terms]
    hits = 0
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for fn in fns:
            path = os.path.join(dp, fn)
            ext = os.path.splitext(fn)[1].lower()
            if ext == ".pdf":
                text = pdf_text(path)
            elif ext in TEXT_EXT or fn.startswith("."):
                try:
                    text = open(path, encoding="utf-8", errors="replace").read()
                except OSError:
                    continue
            else:
                continue
            rel = os.path.relpath(path, root)
            for rx, what in term_res + GENERIC:
                for m in rx.finditer(text):
                    if m.group(0) in ALLOWED_EMAILS or m.group(0).endswith(("@example.com", "@users.noreply.github.com")):
                        continue
                    line = text.count("\n", 0, m.start()) + 1
                    print(f"{rel}:{line}: {what}: {m.group(0)!r}")
                    hits += 1
    print(f"\n{hits} finding(s)" + ("" if terms else " (no terms file given: built-in checks only)"))
    sys.exit(1 if hits else 0)


if __name__ == "__main__":
    main()
