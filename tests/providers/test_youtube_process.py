"""Caption timeouts and cancellation must stop the downloader's helper tree."""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

import pytest

from web_router import AsyncWebRouter, DeadlineExceededError, WebRouter

VIDEO = "https://youtu.be/jNQXAC9IVRw"
pytestmark = pytest.mark.skipif(os.name != "posix", reason="fixture uses a Unix executable")


@pytest.fixture
def slow_downloader(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    marker = tmp_path / "survived"
    helper = f"import time,pathlib;time.sleep(1);pathlib.Path({str(marker)!r}).touch();time.sleep(4)"
    script = (
        f"#!{sys.executable}\nimport subprocess,sys,time,pathlib\n"
        f"subprocess.Popen([sys.executable, '-c', {helper!r}])\n"
        f"pathlib.Path({str(tmp_path / 'started')!r}).touch()\n"
        "time.sleep(5)\n"
    )
    executable = tmp_path / "yt-dlp"
    executable.write_text(script)
    executable.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    return marker


def test_sync_timeout_stops_helpers_without_waiting_for_their_pipes(slow_downloader: Path) -> None:
    with WebRouter() as router:
        router.get_extract_provider("youtube-captions")
        started = time.monotonic()
        with pytest.raises(DeadlineExceededError):
            router.extract(VIDEO, provider="youtube-captions", timeout=0.3)
    assert time.monotonic() - started < 2
    assert (slow_downloader.parent / "started").exists()
    time.sleep(1)
    assert not slow_downloader.exists()


@pytest.mark.parametrize("cancel", [False, True], ids=["deadline", "cancellation"])
async def test_async_call_stops_helpers(slow_downloader: Path, cancel: bool) -> None:
    async with AsyncWebRouter() as router:
        router.get_extract_provider("youtube-captions")
        task = asyncio.create_task(router.extract(VIDEO, provider="youtube-captions", timeout=2 if cancel else 0.3))
        started = time.monotonic()
        if cancel:
            async with asyncio.timeout(1):
                while not (slow_downloader.parent / "started").exists():
                    await asyncio.sleep(0.01)
            task.cancel()
        with pytest.raises(asyncio.CancelledError if cancel else DeadlineExceededError):
            await task
    assert time.monotonic() - started < 2
    assert (slow_downloader.parent / "started").exists()
    await asyncio.sleep(1)
    assert not slow_downloader.exists()
