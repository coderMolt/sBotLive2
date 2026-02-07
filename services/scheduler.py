import asyncio
import threading

_loop = None
_lock = threading.Lock()

def ensure_loop():
    global _loop
    with _lock:
        if _loop is None:
            _loop = asyncio.new_event_loop()
            t = threading.Thread(target=_loop.run_forever, daemon=True)
            t.start()
    return _loop

def spawn(loop, coro):
    return asyncio.run_coroutine_threadsafe(coro, loop)