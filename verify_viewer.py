# -*- coding: utf-8 -*-
"""تست نهایی ویور: آفلاین (file:// با شبکه قطع) و HTTP — کلیک با موس واقعی روی مختصات."""
import io, json, pathlib, sys, time, urllib.request
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent
FILE_URL = (ROOT / "cozy_mark4_view.html").as_uri()
HTTP_URL = "http://127.0.0.1:8765/cozy_mark4_view.html"

http_ok = False
try:
    disk = (ROOT / "cozy_mark4_view.html").read_bytes()
    http_bytes = urllib.request.urlopen(HTTP_URL, timeout=5).read()
    http_ok = (disk == http_bytes)
    print("HTTP server fresh:", http_ok, "len", len(http_bytes))
except Exception as e:
    print("HTTP server not available:", e)

def click_real(page, sel):
    """کلیک با رویداد واقعی موس در مرکز المان (بدون انتظار actionability سنگین)."""
    r = page.evaluate("""(sel) => {
        window.scrollTo(0, 0);
        const e = document.querySelector(sel);
        if (!e) return null;
        let r = e.getBoundingClientRect();
        // فقط اگر بیرون کادر است، با موس چرخ صفحه را اسکرول نمی‌کنیم؛ کانتینر داخلی را جابه‌جا می‌کنیم
        if (r.top < 0 || r.bottom > innerHeight || r.left < 0 || r.right > innerWidth) {
          const p = e.closest('#sidebar') || document.scrollingElement;
          if (p) p.scrollTop += r.top - innerHeight / 2;
          r = e.getBoundingClientRect();
        }
        const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
        const top = document.elementFromPoint(cx, cy);
        return {x: cx, y: cy, hit: top === e || (top && e.contains(top)), top: top ? (top.id || top.tagName) : null};
    }""", sel)
    if not r:
        return False, "missing"
    page.mouse.click(r["x"], r["y"])
    return r["hit"], r["top"]

def test(page, url, offline):
    errs, cerrs, failed = [], [], []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.on("console", lambda m: cerrs.append(m.text) if m.type == "error" else None)
    page.on("requestfailed", lambda r: failed.append(f"{r.url} :: {r.failure}"))
    page.add_init_script("document.addEventListener('DOMContentLoaded', () => { try { history.scrollRestoration = 'manual'; } catch (e) {} });")
    t0 = time.time()
    page.goto(url, wait_until="load", timeout=30000)
    page.wait_for_timeout(3000)
    print("  load+3s:", round(time.time() - t0, 2), "s")

    info = page.evaluate("""() => ({
      canvas: !!document.querySelector('#viewport canvas'),
      canvasSize: (()=>{const c=document.querySelector('#viewport canvas'); return c?[c.width,c.height]:null;})(),
      three: typeof window.THREE, oc: typeof window.__OrbitControls, re: typeof window.__RoomEnvironment,
      buttons: document.querySelectorAll('button').length,
      visibleButtons: [...document.querySelectorAll('button')].filter(b=>b.offsetParent!==null).length,
      btnAeroDisplay: getComputedStyle(document.getElementById('btnAero')).display,
      specGrid: document.getElementById('specGrid').children.length,
      aeroGrid: document.getElementById('aeroGrid').children.length,
      vspSection: document.getElementById('vspaeroSection').style.display,
      extraGrid: document.getElementById('extraGrid').children.length
    })""")
    print("  info:", json.dumps(info, ensure_ascii=False))

    # responsiveness: measure rAF latency via JS
    raf_ms = page.evaluate("""() => new Promise(res => {
        const t = performance.now();
        requestAnimationFrame(() => requestAnimationFrame(() => res(Math.round(performance.now() - t))));
    })""")
    print("  2x rAF latency ms:", raf_ms)

    # click real mouse on each visible button; verify toggle classes where applicable
    # ابتدا دکمه‌های جمع‌کردن سایدبار را جدا تست می‌کنیم (وگرنه سایدبار بسته می‌شود و بقیه کلیک‌ها را از دست می‌دهیم)
    collapse_ok = None
    if page.locator("#btnCollapse").is_visible():
        click_real(page, "#btnCollapse")
        page.wait_for_timeout(400)
        collapsed = page.evaluate("() => document.getElementById('sidebar').classList.contains('collapsed')")
        click_real(page, "#toggleSidebar")
        page.wait_for_timeout(400)
        restored = not page.evaluate("() => document.getElementById('sidebar').classList.contains('collapsed')")
        collapse_ok = collapsed and restored
        print("  sidebar collapse/restore:", collapsed, restored)

    btns = page.evaluate("""() => [...document.querySelectorAll('button')].filter(b=>b.offsetParent!==null).map(b=>b.id ? '#'+b.id : (b.dataset.cam ? `[data-cam="${b.dataset.cam}"]` : null)).filter(Boolean)""")
    btns = [s for s in btns if s not in ("#btnCollapse", "#toggleSidebar")]
    toggles = {}
    misses = []
    for sel in btns:
        before = page.evaluate("(s)=>document.querySelector(s).className", sel)
        hit, top = click_real(page, sel)
        page.wait_for_timeout(150)
        after = page.evaluate("(s)=>document.querySelector(s).className", sel)
        if not hit:
            misses.append((sel, top))
        if before != after:
            toggles[sel] = (before, after)
        if sel in ("#btnWire", "#btnFlow", "#btnProp", "#btnDims", "#btnAuto", "#btnTunnel"):
            click_real(page, sel)  # restore
            page.wait_for_timeout(100)
    print("  clicked:", len(btns), "buttons; class changes:", json.dumps(toggles, ensure_ascii=False))
    print("  missed clicks:", misses)

    # camera presets via real mouse
    cam_changes = []
    for cam in ["iso_rear", "top", "side", "front", "winglet", "iso_front"]:
        sel = f'[data-cam="{cam}"]'
        hit, top = click_real(page, sel)
        page.wait_for_timeout(200)
        active = page.evaluate("(s)=>document.querySelector(s).classList.contains('active')", sel)
        cam_changes.append((cam, hit, active))
    print("  camera presets:", cam_changes)

    # sliders
    page.evaluate("""() => {
      for (const [id, v] of [['slElev', -15], ['slAil', 10], ['slRud', 12], ['slNose', -25], ['slInc', 2.0], ['slAoa', 8]]) {
        const s = document.getElementById(id); s.value = v; s.dispatchEvent(new Event('input', {bubbles:true}));
      }
    }""")
    page.wait_for_timeout(400)
    vals = page.evaluate("() => ({nose: valNose.textContent, aoa: valAoa.textContent, inc: valInc.textContent, elev: valElev.textContent, ail: valAil.textContent, rud: valRud.textContent})")
    print("  slider values:", json.dumps(vals, ensure_ascii=False))
    click_real(page, "#btnResetCtrl")
    page.wait_for_timeout(250)
    reset_nose = page.evaluate("() => valNose.textContent")
    print("  after reset nose:", reset_nose)

    shot = page.screenshot(path=str(ROOT / ("viewer_verify_file.png" if offline else "viewer_verify_http.png")))
    nonblack = None
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(shot)).convert("RGB")
        small = im.resize((160, 100))
        px = list(small.getdata())
        nonblack = round(sum(1 for r, g, b in px if (r + g + b) > 45) / len(px), 3)
        # count distinct colors as "is it really rendered, not flat black"
        colors = len(set((r // 16, g // 16, b // 16) for r, g, b in px))
        print("  screenshot non-black ratio:", nonblack, "color buckets:", colors)
    except Exception as e:
        print("  PIL unavailable:", e)
    print("  pageerrors:", errs)
    print("  console errors:", [c[:160] for c in cerrs if "favicon" not in c])
    print("  failed requests:", [f[:160] for f in failed])
    return (not errs and not failed and collapse_ok is not False
            and all(h and a for _, h, a in cam_changes) and len(toggles) >= 3 and not misses
            and reset_nose != "-25°")

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True, args=["--use-gl=swiftshader", "--enable-unsafe-swiftshader"])
    ok = True
    print("=== FILE offline (network disabled) ===")
    ctx = browser.new_context(viewport={"width": 1400, "height": 900}, offline=True)
    page = ctx.new_page()
    ok &= test(page, FILE_URL, True)
    ctx.close()
    if http_ok:
        print("=== HTTP ===")
        ctx = browser.new_context(viewport={"width": 1400, "height": 900})
        page = ctx.new_page()
        ok &= test(page, HTTP_URL, False)
        ctx.close()
    browser.close()
    print("VERIFY:", "PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)
