#!/usr/bin/env python3
"""
Screenshot utility using Playwright.
Takes screenshots of URLs for the Claude Agent system.
"""

import sys
import asyncio
from pathlib import Path
from urllib.parse import urlparse


async def take_screenshot(
    url: str,
    output_path: str,
    width: int = 1280,
    height: int = 720,
    full_page: bool = False,
    timeout: int = 30000,
) -> bool:
    """
    Take a screenshot of a URL.

    Args:
        url: URL to screenshot
        output_path: Path to save the PNG
        width: Viewport width
        height: Viewport height
        full_page: Capture full scrollable page
        timeout: Page load timeout in milliseconds

    Returns:
        True if successful, False otherwise
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print("Error: Playwright not installed. Run: pip install playwright", file=sys.stderr)
        return False

    # Validate URL
    parsed = urlparse(url)
    if not parsed.scheme:
        url = f"https://{url}"
    elif parsed.scheme not in ("http", "https"):
        print(f"Error: Invalid URL scheme: {parsed.scheme}", file=sys.stderr)
        return False

    try:
        async with async_playwright() as p:
            # Launch browser
            browser = await p.chromium.launch(
                headless=True,
                args=[
                    "--no-sandbox",
                    "--disable-setuid-sandbox",
                    "--disable-dev-shm-usage",
                    "--disable-gpu",
                ],
            )

            # Create context with viewport
            context = await browser.new_context(
                viewport={"width": width, "height": height},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            )

            # Create page
            page = await context.new_page()

            # Navigate to URL
            try:
                await page.goto(url, timeout=timeout, wait_until="networkidle")
            except Exception as e:
                # Try with just domcontentloaded if networkidle times out
                print(f"Warning: {e}, retrying with domcontentloaded...", file=sys.stderr)
                await page.goto(url, timeout=timeout, wait_until="domcontentloaded")

            # Wait a bit for any animations to settle
            await asyncio.sleep(0.5)

            # Take screenshot
            await page.screenshot(
                path=output_path,
                full_page=full_page,
                type="png",
            )

            await browser.close()

            print(f"Screenshot saved to: {output_path}")
            return True

    except Exception as e:
        print(f"Error taking screenshot: {e}", file=sys.stderr)
        return False


def main():
    """CLI entry point."""
    if len(sys.argv) < 3:
        print("Usage: screenshot.py <url> <output_path> [--full-page] [--width=N] [--height=N]")
        print("\nExamples:")
        print("  screenshot.py https://example.com /tmp/screenshot.png")
        print("  screenshot.py example.com /tmp/screenshot.png --full-page")
        print("  screenshot.py example.com /tmp/screenshot.png --width=1920 --height=1080")
        sys.exit(1)

    url = sys.argv[1]
    output_path = sys.argv[2]

    # Parse optional arguments
    full_page = "--full-page" in sys.argv
    width = 1280
    height = 720

    for arg in sys.argv[3:]:
        if arg.startswith("--width="):
            width = int(arg.split("=")[1])
        elif arg.startswith("--height="):
            height = int(arg.split("=")[1])

    # Run screenshot
    success = asyncio.run(
        take_screenshot(
            url=url,
            output_path=output_path,
            width=width,
            height=height,
            full_page=full_page,
        )
    )

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
