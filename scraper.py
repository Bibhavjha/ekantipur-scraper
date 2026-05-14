"""
Scrape eKantipur entertainment listing (5 articles) and one editorial cartoon.
Requires: pip install playwright && playwright install chromium
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

ENTERTAINMENT_URL = "https://ekantipur.com/entertainment"
CARTOON_URL = "https://ekantipur.com/cartoon"
OUTPUT_PATH = Path(__file__).resolve().parent / "output.json"

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)


def _img_url(img) -> str | None:
    try:
        src = img.get_attribute("src")
        data_src = img.get_attribute("data-src")
        for candidate in (src, data_src):
            if candidate and candidate.strip().startswith("http"):
                return candidate.strip()
        if src and src.strip():
            return src.strip()
        if data_src and data_src.strip():
            return data_src.strip()
    except PlaywrightError:
        pass
    return None


def _safe_text(locator, *, default: str | None = None) -> str | None:
    try:
        if locator.count() == 0:
            return default
        t = locator.inner_text(timeout=5000)
        return t.strip() if t else default
    except PlaywrightError:
        return default


def scrape_entertainment_article(card) -> dict[str, Any]:
    row: dict[str, Any] = {"type": "article"}
    try:
        link = card.locator(".category-description h2 a").first
        row["url"] = link.get_attribute("href")
    except PlaywrightError:
        row["url"] = None

    try:
        row["title"] = _safe_text(card.locator(".category-description h2 a").first)
    except PlaywrightError:
        row["title"] = None

    try:
        authors = []
        for a in card.locator(".author-name a").all():
            try:
                authors.append(a.inner_text(timeout=2000).strip())
            except PlaywrightError:
                continue
        row["authors"] = authors if authors else None
    except PlaywrightError:
        row["authors"] = None

    try:
        row["excerpt"] = _safe_text(card.locator(".category-description > p").first)
    except PlaywrightError:
        row["excerpt"] = None

    try:
        row["read_time"] = _safe_text(card.locator(".time-wrapper span").first)
    except PlaywrightError:
        row["read_time"] = None

    try:
        row["date_bs"] = _safe_text(card.locator(".date-wrapper p").first)
    except PlaywrightError:
        row["date_bs"] = None

    try:
        img = card.locator(".category-image img").first
        row["image_url"] = _img_url(img)
    except PlaywrightError:
        row["image_url"] = None

    try:
        img = card.locator(".category-image img").first
        row["image_alt"] = img.get_attribute("alt")
    except PlaywrightError:
        row["image_alt"] = None

    return row


def scrape_cartoon(wrapper) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "cartoon"}
    try:
        img = wrapper.locator(".cartoon-image img").first
        out["image_url"] = _img_url(img)
    except PlaywrightError:
        out["image_url"] = None

    try:
        img = wrapper.locator(".cartoon-image img").first
        out["image_alt"] = img.get_attribute("alt")
    except PlaywrightError:
        out["image_alt"] = None

    try:
        out["caption"] = _safe_text(wrapper.locator(".cartoon-description > p").first)
    except PlaywrightError:
        out["caption"] = None

    try:
        out["date_bs"] = _safe_text(wrapper.locator(".cartoon-description .date p").first)
    except PlaywrightError:
        out["date_bs"] = None

    try:
        link = wrapper.locator(".cartoon-image figure a").first
        out["full_image_url"] = link.get_attribute("href")
    except PlaywrightError:
        out["full_image_url"] = None

    return out


def main() -> int:
    articles: list[dict[str, Any]] = []
    cartoon: dict[str, Any] | None = None

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            locale="ne-NP",
        )
        page = context.new_page()

        try:
            page.goto(ENTERTAINMENT_URL, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_selector(".category-main-wrapper", timeout=30_000)
            try:
                page.evaluate("window.scrollTo(0, document.body.scrollHeight / 3)")
                page.wait_for_timeout(800)
            except PlaywrightError:
                pass

            main_block = page.locator(".category-main-wrapper").first
            cards = main_block.locator(
                "div.category:has(.category-description h2 a)"
            )

            try:
                n = cards.count()
            except PlaywrightError:
                n = 0

            limit = min(5, n) if n else 0
            for i in range(limit):
                try:
                    card = cards.nth(i)
                    articles.append(scrape_entertainment_article(card))
                except PlaywrightError as e:
                    log.warning("Skipping entertainment card %s: %s", i, e)
                    continue

        except PlaywrightTimeoutError as e:
            log.error("Entertainment page load failed: %s", e)
        except PlaywrightError as e:
            log.error("Entertainment scrape error: %s", e)

        try:
            page.goto(CARTOON_URL, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_selector(".cartoon-main-wrapper .cartoon-wrapper", timeout=30_000)
            try:
                page.evaluate("window.scrollTo(0, 400)")
                page.wait_for_timeout(500)
            except PlaywrightError:
                pass

            wrapper = page.locator(".cartoon-main-wrapper .cartoon-wrapper").first
            cartoon = scrape_cartoon(wrapper)
        except PlaywrightTimeoutError as e:
            log.error("Cartoon page load failed: %s", e)
        except PlaywrightError as e:
            log.error("Cartoon scrape error: %s", e)

        context.close()
        browser.close()

    payload = {
        "source_entertainment": ENTERTAINMENT_URL,
        "source_cartoon": CARTOON_URL,
        "articles": articles,
        "cartoon": cartoon,
    }

    try:
        OUTPUT_PATH.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        log.info("Wrote %s", OUTPUT_PATH)
    except OSError as e:
        log.error("Could not write output: %s", e)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
