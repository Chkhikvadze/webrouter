"""Run the caption downloader with ownership of its helper processes."""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import subprocess


def run_captions(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
    """Collect one download, stopping its helpers before returning or raising."""
    if os.name == "nt":
        from web_router.providers.youtube_windows import WindowsDownload

        return WindowsDownload().run(command, timeout)
    with subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        finally:
            _kill_tree(process.pid)
            if process.poll() is None:
                process.kill()
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


async def arun_captions(command: list[str], timeout: float) -> subprocess.CompletedProcess[bytes]:
    """Collect one async download, including cleanup when its caller cancels."""
    if os.name == "nt":
        from web_router.providers.youtube_windows import WindowsDownload

        download = WindowsDownload()
        task = asyncio.create_task(asyncio.to_thread(download.run, command, timeout))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            download.close()
            with contextlib.suppress(Exception):
                await task
            raise
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout)
    finally:
        _kill_tree(process.pid)
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
        await process.wait()
    return subprocess.CompletedProcess(command, process.returncode or 0, stdout, stderr)


def _kill_tree(pid: int) -> None:
    # yt-dlp's JS runtime inherits its pipes; killing only the parent can leave communicate waiting.
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pid, signal.SIGKILL)
