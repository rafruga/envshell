# Modified for the independent Rafruwu EnvShell adaptation (2026). See repository NOTICE and CREDITS.md; original notices retained.
import concurrent
import time
import asyncio
import threading
import logging
from concurrent.futures import Future as ConcurrentFuture
from typing import Any

"""
Thanks to @kaipark for the following code.
"""

def create_background_task(target, interval, args=(), kwargs=None):
    if kwargs is None:
        kwargs = {}

    def loop_wrapper():
        if interval > 0:
            while True:
                target(*args, **kwargs)
                time.sleep(interval)
        else:
            target(*args, **kwargs)

    thread = threading.Thread(target=loop_wrapper, daemon=True)
    return thread

class AsyncTaskManager:
    def __init__(self) -> None:
        self._event_loop = asyncio.new_event_loop()
        self._running_tasks = set()
        self._tasks_lock = threading.Lock()
        # Start the asyncio event loop in a background thread
        event_loop_thread = threading.Thread(
            target=self._event_loop_worker,
            args=(self._event_loop,),
            daemon=True,
        )
        event_loop_thread.start()

    def _event_loop_worker(self, loop: asyncio.AbstractEventLoop) -> None:
        asyncio.set_event_loop(loop)
        loop.run_forever()

    def __del__(self) -> None:
        with self._tasks_lock:
            tasks = tuple(self._running_tasks)
        for task in tasks:
            task.cancel()

    def run(self, coroutine: Any) -> ConcurrentFuture: # Type Any is just a fallback
        def done(future: ConcurrentFuture) -> None:
            with self._tasks_lock:
                self._running_tasks.discard(future)
            if future.cancelled():
                return
            exception = future.exception()
            if exception:
                # Do not retain failed tasks or print potentially sensitive command arguments.
                logging.getLogger(__name__).warning("Async task failed: %s", type(exception).__name__)

        future = asyncio.run_coroutine_threadsafe(coroutine, self._event_loop)
        with self._tasks_lock:
            self._running_tasks.add(future)
        future.add_done_callback(done)
        return future


async def run_cmd_async(cmd, return_stderr: bool = False):
    proc = await asyncio.create_subprocess_shell(
        cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    stdout, stderr = await proc.communicate()
    if return_stderr:
        return stdout, stderr
    else:
        return stdout