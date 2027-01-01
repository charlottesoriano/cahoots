"""Run the notification worker as its own process: `uv run python -m worker`."""
import asyncio
import logging
import signal

from services.notification_worker import run_worker


async def main() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    # Ctrl+C, or the host asking the process to stop. signal.signal also works on
    # Windows, where loop.add_signal_handler doesn't
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: loop.call_soon_threadsafe(stop.set))
    await run_worker(stop)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(main())
