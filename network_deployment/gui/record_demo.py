"""Record a ~10s agent-at-the-console demo of the gui_mockup seat.

Drives http://127.0.0.1:9180/ in headless Chromium with Playwright's video
recorder. A fake cursor div (parent document, pointer-events:none) makes the
"agent" pointer visible; clicks are real page.mouse clicks at the same spot.
"""
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("demo_video")
OUT.mkdir(parents=True, exist_ok=True)

CURSOR_JS = """
(() => {
  const c = document.createElement('div');
  c.id = '__seatCursor';
  c.style.cssText = 'position:fixed;left:640px;top:400px;width:16px;height:16px;'
    + 'border-radius:50%;background:rgba(110,175,255,.95);border:2px solid #fff;'
    + 'box-shadow:0 0 10px rgba(110,175,255,.9);z-index:2147483647;'
    + 'pointer-events:none;transform:translate(-50%,-50%)';
  document.body.appendChild(c);
  window.__glide = (x, y, ms) => new Promise(res => {
    const x0 = parseFloat(c.style.left), y0 = parseFloat(c.style.top);
    const t0 = performance.now();
    const step = t => {
      const p = Math.min(1, (t - t0) / ms);
      const e = p < .5 ? 2*p*p : 1 - Math.pow(-2*p + 2, 2) / 2;
      c.style.left = (x0 + (x - x0) * e) + 'px';
      c.style.top  = (y0 + (y - y0) * e) + 'px';
      p < 1 ? requestAnimationFrame(step) : res();
    };
    requestAnimationFrame(step);
  });
  window.__pulse = () => {
    const p = document.createElement('div');
    p.style.cssText = 'position:fixed;left:' + c.style.left + ';top:' + c.style.top
      + ';width:12px;height:12px;border-radius:50%;border:2px solid rgba(110,175,255,.9);'
      + 'z-index:2147483646;pointer-events:none;transform:translate(-50%,-50%)';
    document.body.appendChild(p);
    p.animate(
      [{width:'12px',height:'12px',opacity:1},{width:'46px',height:'46px',opacity:0}],
      {duration:320}
    ).onfinish = () => p.remove();
  };
})();
"""


def glide_click(page, x, y, ms=500):
    page.evaluate(f"window.__glide({x}, {y}, {ms})")
    page.evaluate("window.__pulse()")
    page.mouse.click(x, y)


def center(page, selector):
    box = page.locator(selector).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(
        viewport={"width": 1280, "height": 800},
        record_video_dir=str(OUT),
        record_video_size={"width": 1280, "height": 800},
    )
    page = ctx.new_page()
    page.goto("http://127.0.0.1:9180/", wait_until="networkidle")
    page.evaluate(CURSOR_JS)

    # Scene 1 — Customer tab: the work order chat, cursor drifts as if reading.
    page.evaluate("window.__glide(430, 320, 900)")
    time.sleep(0.5)
    page.evaluate("window.__glide(470, 480, 900)")
    time.sleep(0.6)

    # Scene 2 — Terminal: open the tab, click into the shell, run two commands.
    tx, ty = center(page, 'button[data-v="term"]')
    glide_click(page, tx, ty)
    time.sleep(1.4)  # ttyd iframe connect
    glide_click(page, 640, 420, ms=450)
    time.sleep(0.3)
    page.keyboard.type("ls /config", delay=55)
    page.keyboard.press("Enter")
    time.sleep(0.9)
    page.keyboard.type("cat /config/deployed_5qi", delay=45)
    page.keyboard.press("Enter")
    time.sleep(1.3)

    # Scene 3 — Network: the commissioning board, SERVICE LIVE 5/5.
    nx, ny = center(page, 'button[data-v="net"]')
    glide_click(page, nx, ny)
    page.evaluate("window.__glide(640, 430, 900)")
    time.sleep(3.2)

    page.close()
    video_path = page.video.path()
    ctx.close()
    browser.close()

print(video_path)
