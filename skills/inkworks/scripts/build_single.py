#!/usr/bin/env python3
"""Bundle one mechanism into a single self-contained HTML file.

    python3 scripts/build_single.py out/engine.html --mechanism engine --layout sheet

The file it writes opens straight from disk: no server, no network, no build
folder. CSS, the vendored three.js and both kit modules are inlined, and the
mechanism is bundled into one classic script, because browsers refuse ES module
imports over file://. Needs esbuild on PATH
(npm i -g esbuild, brew install esbuild, apk add esbuild).
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent / "kit"
MODULE_TAG = '<script type="module" src="js/main.js"></script>'


def copy_kit(tmp: Path) -> None:
    shutil.copytree(KIT / "js", tmp / "js")
    shutil.copytree(KIT / "css", tmp / "css")
    (tmp / "vendor/three").mkdir(parents=True)
    shutil.copy(KIT / "vendor/three/three.module.js", tmp / "vendor/three/")
    shutil.copytree(KIT / "vendor/three/addons", tmp / "vendor/three/addons")
    shutil.copy(KIT / "index.html", tmp / "index.html")


def rewrite_specifiers(tmp: Path) -> None:
    """Turn 'three' and 'three/addons/...' into paths that esbuild can follow."""
    three = tmp / "vendor" / "three" / "three.module.js"
    files = list((tmp / "js").rglob("*.js")) + list((tmp / "vendor").rglob("*.js"))

    def sub(match: re.Match[str], path: Path) -> str:
        spec = match.group(1)
        if spec == "three":
            target = three
        elif spec.startswith("three/addons/"):
            target = tmp / "vendor" / "three" / spec[len("three/"):]
        else:
            return match.group(0)
        rel = os.path.relpath(target, path.parent).replace(os.sep, "/")
        return f"from '{rel if rel.startswith('.') else './' + rel}'"

    for path in files:
        if path == three:
            continue
        src = path.read_text()
        new = re.sub(r"from '([^']+)'", lambda m: sub(m, path), src)
        if new != src:
            path.write_text(new)


def bundle(tmp: Path, mechanism: str, layout: str, minify: bool) -> None:
    entry = tmp / "entry.js"
    entry.write_text(
        f"import mech from './js/mechanisms/{mechanism}.js';\n"
        "import { createSheet } from './js/sheet.js';\n"
        f"createSheet(mech, {{ layout: '{layout}' }});\n"
    )
    esbuild = shutil.which("esbuild")
    if not esbuild:
        sys.exit("esbuild not found on PATH (npm i -g esbuild, brew install esbuild, apk add esbuild)")
    cmd = [
        esbuild, str(entry), "--bundle", "--format=iife",
        "--target=safari15", "--log-level=warning",
        "--outfile=" + str(tmp / "bundle.js"),
    ]
    if minify:
        cmd.append("--minify")
    subprocess.run(cmd, check=True)


def assemble(tmp: Path, mechanism: str, layout: str, offline: bool, out: Path) -> int:
    html = (tmp / "index.html").read_text()
    css = (tmp / "css/sheet.css").read_text()
    js = (tmp / "bundle.js").read_text().replace("</script>", "<\\/script>")

    link = '<link rel="stylesheet" href="css/sheet.css">'
    if link not in html or MODULE_TAG not in html:
        sys.exit("kit/index.html changed shape: expected the stylesheet link and the main.js module tag")
    html = html.replace(link, "<style>\n" + css + "\n</style>")
    html = re.sub(r'<script type="importmap">.*?</script>\s*', "", html, flags=re.S)
    html = html.replace(MODULE_TAG, "<script>\n" + js + "\n</script>")

    if offline:
        html = re.sub(r'\s*<link rel="preconnect"[^>]*>', "", html)
        html = re.sub(r'\s*<link href="https://fonts\.googleapis\.com[^>]*>', "", html)

    html = re.sub(r'data-mechanism="[^"]*"', f'data-mechanism="{mechanism}"', html)
    html = re.sub(r'data-layout="[^"]*"', f'data-layout="{layout}"', html)

    body = re.search(r"<body([^>]*)>", html)
    if not body:
        sys.exit("kit/index.html changed shape: no <body> tag")
    attrs = body.group(1)
    if 'data-layout=' not in attrs:
        attrs += f' data-layout="{layout}"'
    if 'data-mechanism=' not in attrs:
        attrs = f' data-mechanism="{mechanism}"' + attrs
    html = html[:body.start()] + f"<body{attrs}>" + html[body.end():]

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html)
    return len(html.encode())


def main() -> None:
    ap = argparse.ArgumentParser(description="Bundle one mechanism into a single self-contained HTML file.")
    ap.add_argument("out", type=Path, help="where to write the .html")
    ap.add_argument("--mechanism", default="engine", help="a file name in kit/js/mechanisms/ (default: engine)")
    ap.add_argument("--layout", default="sheet", choices=["sheet", "figure"], help="default layout (default: sheet)")
    ap.add_argument("--offline", action="store_true", help="also drop the Google Fonts links, so the page makes no request")
    ap.add_argument("--no-minify", action="store_true", help="keep the bundle readable (about three times larger)")
    args = ap.parse_args()

    if not re.fullmatch(r"[a-z0-9_-]+(/[a-z0-9_-]+)?", args.mechanism):
        sys.exit(f"bad mechanism name: {args.mechanism}")
    if not (KIT / "js/mechanisms" / f"{args.mechanism}.js").exists():
        sys.exit(f"no such mechanism: {KIT / 'js/mechanisms' / (args.mechanism + '.js')}")

    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        copy_kit(tmp)
        rewrite_specifiers(tmp)
        bundle(tmp, args.mechanism, args.layout, not args.no_minify)
        size = assemble(tmp, args.mechanism, args.layout, args.offline, args.out)
    print(f"{args.out}  {size / 1024:.0f} KB  ({args.mechanism}, {args.layout}{', offline' if args.offline else ''})")


if __name__ == "__main__":
    main()
