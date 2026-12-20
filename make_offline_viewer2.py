#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""آفلاین‌سازی درست ویور: هر کتابخانه داخل IIFE — بدون تعارض نام سراسری در اسکریپت کلاسیک."""
import pathlib, re, os, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
TMP = pathlib.Path(os.environ.get("TEMP", "."))

def fetch(url, dest):
    if dest.is_file() and dest.stat().st_size > 1000:
        return dest.read_text(encoding="utf-8")
    data = urllib.request.urlopen(url, timeout=60).read().decode("utf-8")
    dest.write_text(data, encoding="utf-8")
    return data

three = fetch("https://unpkg.com/three@0.160.0/build/three.module.js", TMP / "three.module.js")
oc = fetch("https://unpkg.com/three@0.160.0/examples/jsm/controls/OrbitControls.js", TMP / "OrbitControls.js")
re_ = fetch("https://unpkg.com/three@0.160.0/examples/jsm/environments/RoomEnvironment.js", TMP / "RoomEnvironment.js")

# ---------- three.js: حذف export نهایی، ساخت آبجکت window.THREE از روی فهرست export ----------
m = re.search(r"export\s*\{([^}]*)\};?\s*$", three.strip())
assert m, "export block not found in three.module.js"
names = [n.strip() for n in m.group(1).split(",") if n.strip()]
three_body = three.strip()[: m.start()]
three_code = (
    "(function () {\n" + three_body
    + "\nwindow.THREE = {" + ", ".join(names) + "};\n})();\n"
)

# ---------- افزونه‌ها: حذف import/export، بدنه داخل IIFE با destructure از window.THREE ----------
def shim_wrap(src, clsname, globalname):
    mi = re.search(r"import\s*\{([^}]*)\}\s*from\s*'three';", src)
    assert mi, f"import not found in {clsname}"
    inames = ", ".join(n.strip() for n in mi.group(1).split(",") if n.strip())
    body = src[: mi.start()] + src[mi.end():]
    body = re.sub(r"export\s*\{[^}]*\};?\s*$", "", body.strip())
    shim = "(function () {\nconst {" + inames + "} = window.THREE;\n"
    tail = "\nwindow." + globalname + " = " + clsname + ";\n})();\n"
    return shim + body + tail

oc_code = shim_wrap(oc, "OrbitControls", "__OrbitControls")
re_code = shim_wrap(re_, "RoomEnvironment", "__RoomEnvironment")

# ---------- قالب اصلی (اگر قبلاً آفلاین شده باشد، همان را برمی‌گردانیم) ----------
tpl = (ROOT / "viewer_template.html").read_text(encoding="utf-8")
if "/* three.js r160 inline" in tpl:
    print("viewer_template.html already offline; nothing to do")
    raise SystemExit(0)
tpl = re.sub(r'<script type="importmap">.*?</script>', "", tpl, flags=re.S)
inline = (
    "<script>\n/* three.js r160 inline — آفلاین */\n" + three_code + "</script>\n"
    "<script>\n" + oc_code + "</script>\n"
    "<script>\n" + re_code + "</script>\n"
)
tpl = tpl.replace('<script type="module">', inline + '<script type="module">', 1)
tpl = tpl.replace("import * as THREE from 'three';", "const THREE = window.THREE;")
tpl = tpl.replace("import { OrbitControls } from 'three/addons/controls/OrbitControls.js';", "const OrbitControls = window.__OrbitControls;")
tpl = tpl.replace("import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';", "const RoomEnvironment = window.__RoomEnvironment;")
assert "unpkg" not in tpl and "from 'three'" not in tpl
(ROOT / "viewer_template.html").write_text(tpl, encoding="utf-8")
print("offline viewer template rebuilt:", len(tpl))
