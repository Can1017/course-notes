# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright"]
# ///
"""Smoke-test a static build or the published reader with an isolated Chrome profile."""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright


def slow_start(browser, base):
    """Hold the manifest and fail the first index requests in a separate tab."""
    p = browser.new_page()
    errors, held = [], []
    p.on("pageerror", lambda error: errors.append(str(error)))
    p.route("**/manifest.json", lambda route: held.append(route))
    p.route("**/search_index.json", lambda route: route.fulfill(status=503, body=""))
    p.goto(base, wait_until="domcontentloaded")
    p.fill("#search-input", "密码学基础")
    assert held
    held[0].continue_()
    p.get_by_text("暂时无法载入搜索索引", exact=False).wait_for()
    p.unroute("**/search_index.json")
    p.get_by_text("暂时无法载入搜索索引", exact=False).click()
    p.locator(".sd-meta").filter(has_text="应用密码学").first.wait_for()
    assert not errors, errors
    p.close()
    print("PASS slow manifest and search retry", flush=True)


def check(browser, base, screenshots):
    page = browser.new_page(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page.set_default_timeout(30000)
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    read = base.rstrip("/") + "/#read/cryptography/crypto-"
    page.goto(base)
    page.wait_for_selector("#search-input")
    for query in ("密码学基础", "应用密码学"):
        page.fill("#search-input", query)
        page.locator(".sd-meta").filter(has_text="应用密码学").first.wait_for()
        page.fill("#search-input", "")
    page.goto(read + "cheat-sheet/web/s-40b853d7")
    page.wait_for_selector(".table-wrap.wide-table")
    page.wait_for_url("**/web/s-98022436")
    assert page.locator(".table-wrap.wide-table").first.evaluate(
        "el => {el.scrollLeft = 160; return el.scrollLeft > 0}")
    page.goto(read + "full-handbook/web")
    page.wait_for_selector("#article-prose .exam-q-answer:nth-of-type(19)", state="attached")
    assert page.locator(".exam-q-answer").count() == 19
    assert not page.locator(".exam-q-answer[open]").count()
    page.goto(read + "mock-exam/web/s-2db66332")
    page.wait_for_selector("#s-2db66332")
    assert page.locator(".exam-q-answer").count() == 19
    assert page.locator(".exam-q-answer[open]").count() == 1
    assert not page.locator("#s-76fb260c-2").is_visible()
    assert page.locator(".exam-q-answer[open] .exam-q-title").inner_text().strip() == "4.2"
    page.evaluate("document.fonts.ready")
    for width in [320, 360, 390, 430, 1280]:
        page.set_viewport_size({"width": width, "height": 844})
        page.evaluate("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
        result = page.evaluate("""() => {
          const card = document.querySelector('.exam-q-answer[open]');
          const edge = card.getBoundingClientRect().right;
          const runs = [...card.querySelectorAll('.math.inline')];
          const outside = runs.filter(el => el.getBoundingClientRect().right > edge+1);
          const scrollable = runs.filter(el => el.scrollWidth>el.clientWidth+1 &&
            getComputedStyle(el).overflowX === 'auto' && el.clientWidth > 0);
          for(const el of scrollable) {
            el.scrollLeft=el.scrollWidth;
            if(!el.scrollLeft) throw Error('Unreachable formula');
            el.scrollLeft=0;
          }
          return [outside.length, scrollable.length, card.scrollWidth - card.clientWidth];
        }""")
        print("answer width, clipped, scrollable, overflow", width, result, flush=True)
        if screenshots and width == 390:
            page.locator(".exam-q-answer[open] .wide-math").first.evaluate(
                "el=>el.scrollIntoView({block:'center',behavior:'instant'})")
            page.screenshot(path=screenshots / "mobile.png")
        assert not result[0] and result[2] <= 1
        if width <= 390:
            assert result[1] >= 1
    toggle = page.locator(".exam-q-toggle-all")
    toggle.click()
    assert page.locator(".exam-q-answer[open]").count() == 19
    toggle.click()
    assert not page.locator(".exam-q-answer[open]").count()
    assert not page.locator(".katex-error").count()
    print("PASS search, aliases, tables, answer cards and formula widths", flush=True)

    def wait_pdf(doc, n):
        page.wait_for_url(read + doc + "/pdf/p" + str(n))
        page.wait_for_selector(f'.pdf-sheet[data-page="{n}"] canvas')
        assert page.input_value("#pdf-page-input") == str(n)
        assert doc in page.input_value("#rb-doc-select")

    page.set_viewport_size({"width": 390, "height": 844})
    for doc, n in (("core-notes", 3), ("mock-exam", 5)):
        page.goto(read + doc + "/pdf/p" + str(n))
        wait_pdf(doc, n)
    page.go_back()
    wait_pdf("core-notes", 3)
    page.go_forward()
    wait_pdf("mock-exam", 5)
    page.reload()
    wait_pdf("mock-exam", 5)
    page.goto(read + "core-notes/pdf")
    wait_pdf("core-notes", 3)
    page.set_viewport_size({"width": 1280, "height": 880})
    page.locator("#pdf-view-spread").click()
    page.goto(read + "mock-exam/pdf/p4")
    wait_pdf("mock-exam", 4)
    page.wait_for_selector('#pdf-spread-wrap .pdf-sheet[data-page="3"] canvas')
    assert page.url.endswith("/pdf/p4")
    page.keyboard.press("ArrowRight")
    wait_pdf("mock-exam", 5)
    assert not errors, errors
    print("PASS deep links, history, reload, saved page and spreads", flush=True)
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            slow_start(browser, args.base)
            check(browser, args.base, args.screenshots)
        finally:
            browser.close()
