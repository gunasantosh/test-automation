import queue
import threading
from typing import Any, Callable

from playwright.sync_api import sync_playwright


class ThreadSafePage:
    """
    Run all Playwright sync API calls on a dedicated thread.

    The Strands agent may invoke tools from a different thread than the one
    that created the Playwright page. This wrapper keeps browser/page creation
    and all later interactions on the same thread.
    """

    def __init__(self, headless: bool = False):
        self._headless = headless
        self._tasks: queue.Queue = queue.Queue()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._worker, daemon=True)
        self._thread.start()
        self._ready.wait()
        if hasattr(self, "_startup_error"):
            raise self._startup_error

    def _worker(self) -> None:
        try:
            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=self._headless)
            self._page = self._browser.new_page()
        except Exception as exc:
            self._startup_error = exc
            self._ready.set()
            return

        self._ready.set()
        while True:
            fn, args, kwargs, result_queue = self._tasks.get()
            if fn is None:
                break
            try:
                result_queue.put((True, fn(*args, **kwargs)))
            except Exception as exc:
                result_queue.put((False, exc))

        self._browser.close()
        self._playwright.stop()

    def _call(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        result_queue: queue.Queue = queue.Queue(maxsize=1)
        self._tasks.put((fn, args, kwargs, result_queue))
        ok, payload = result_queue.get()
        if ok:
            return payload
        raise payload

    def goto(self, url: str) -> None:
        self._call(self._page.goto, url)

    def content(self) -> str:
        return self._call(self._page.content)

    def fill(self, selector: str, text: str) -> None:
        self._call(lambda: self._page.locator(selector).first.fill(text))

    def click(self, selector: str) -> None:
        self._call(lambda: self._page.locator(selector).first.click())

    def count(self, selector: str) -> int:
        return self._call(lambda: self._page.locator(selector).count())

    def is_visible(self, selector: str) -> bool:
        return self._call(lambda: self._page.locator(selector).first.is_visible())

    def inner_text(self, selector: str) -> str:
        return self._call(lambda: self._page.locator(selector).first.inner_text())

    def select_option(self, selector: str, value: str) -> None:
        self._call(lambda: self._page.locator(selector).first.select_option(label=value))

    def aria_snapshot(self) -> str:
        return self._call(lambda: self._page.locator("body").aria_snapshot())

    def title(self) -> str:
        return self._call(self._page.title)

    def screenshot(self, path: str, full_page: bool = True) -> None:
        self._call(lambda: self._page.screenshot(path=path, full_page=full_page))

    def screenshot_element(self, selector: str, path: str) -> None:
        self._call(lambda: self._page.locator(selector).first.screenshot(path=path))

    def close(self) -> None:
        self._tasks.put((None, None, None, None))
        self._thread.join()
