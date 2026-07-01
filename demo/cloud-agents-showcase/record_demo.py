#!/usr/bin/env python3
"""Record a demo walkthrough video of the Cloud Agents showcase page."""

import asyncio
import shutil
import sys
from pathlib import Path

from playwright.async_api import async_playwright

PAGE = Path(__file__).resolve().parent / "index.html"
OUTPUT_DIR = Path("/opt/cursor/artifacts")
OUTPUT_VIDEO = OUTPUT_DIR / "cloud-agents-demo.webm"


async def record_demo() -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(OUTPUT_DIR),
            record_video_size={"width": 1280, "height": 720},
        )
        page = await context.new_page()
        await page.goto(PAGE.as_uri())

        await page.wait_for_timeout(1500)

        await page.evaluate("window.scrollTo({ top: 400, behavior: 'smooth' })")
        await page.wait_for_timeout(2000)

        await page.evaluate("window.scrollTo({ top: 900, behavior: 'smooth' })")
        await page.wait_for_timeout(2500)

        await page.evaluate("window.scrollTo({ top: 1600, behavior: 'smooth' })")
        await page.wait_for_timeout(3000)

        await page.evaluate("window.scrollTo({ top: 0, behavior: 'smooth' })")
        await page.wait_for_timeout(2000)

        await page.hover("#demo-btn")
        await page.wait_for_timeout(800)
        await page.click("#demo-btn")
        await page.wait_for_timeout(4000)

        video_path = await page.video.path()
        await context.close()
        await browser.close()

    if video_path and Path(video_path).exists():
        shutil.move(str(video_path), str(OUTPUT_VIDEO))

    return OUTPUT_VIDEO


def main() -> int:
    video = asyncio.run(record_demo())
    if video.exists():
        print(f"Demo video saved to {video}")
        return 0
    print("Failed to create demo video", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
