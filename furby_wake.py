#!/usr/bin/env python3
"""Open on wake and close when Linux Voice Assistant returns to idle."""
import argparse
import asyncio
import json
import logging
import signal
from contextlib import nullcontext

import websockets
from websockets.exceptions import WebSocketException

LOG = logging.getLogger("furby")
URL = "ws://127.0.0.1:6055/"  # root is v1, including before versioned paths


async def listen(url, request, monitor):
    delay = 1
    # Keep this across reconnects so a replayed idle can finish a wake session.
    active = False
    while True:
        try:
            async with websockets.connect(url, open_timeout=5, close_timeout=1) as ws:
                LOG.info("Connected to %s", url)
                delay = 1
                async for raw in ws:
                    try:
                        msg = json.loads(raw)
                    except (ValueError, TypeError):
                        continue
                    if not isinstance(msg, dict):
                        continue
                    event = msg.get("event")
                    if monitor:
                        LOG.info("Event: %s", event)
                    if event == "wake_word_detected":
                        data = msg.get("data")
                        word = data.get("wake_word_id") if isinstance(data, dict) else None
                        LOG.info("Wake word detected: %s", word or "unknown")
                        active = True
                        if not monitor:
                            request("open")
                    elif event == "idle" and active:
                        # The reply can already be available while TTS is still playing.
                        # Wait for the satellite to be ready for the next wake word.
                        active = False
                        LOG.info("Assistant idle after wake word. Closing eyes.")
                        if not monitor:
                            request("closed")
        except (OSError, asyncio.TimeoutError, WebSocketException) as exc:
            LOG.warning("LVA connection: %s", exc)
        LOG.info("Reconnecting in %s s", delay)
        await asyncio.sleep(delay)
        delay = min(delay * 2, 30)


# The driver's precise +/-2 indication is unchanged. The listener can
# continue after a small miss. Only forward overshoot on closing has a
# wider window. This does not confirm that the eyelids are physically shut.
TARGETS = {"closed": 188, "open": 71}
MAX_MISS = 6
MAX_CLOSED_OVERSHOOT = 12


class MotionFault(RuntimeError):
    """Inhibit unattended restarts after a motor or feedback failure."""


def motor_call(fn, *args):
    try:
        return fn(*args)
    except Exception as exc:
        # Keep hardware failures distinct from unrelated process failures.
        raise MotionFault(str(exc)) from exc


def acceptable(action, error):
    upper = MAX_CLOSED_OVERSHOOT if action == "closed" else MAX_MISS
    return -MAX_MISS <= error <= upper


def initialize(robot):
    LOG.info("Homing once and closing eyes for the first wake word")
    robot.home()
    move(robot, "closed")
    LOG.info("Ready at position %s", robot.position)


def move(robot, action):
    target = TARGETS[action]
    current = robot.position  # propagates lost reference / cycle faults
    if current is None:
        raise RuntimeError("Missing home reference")
    # Apply the same window here and after movement. A duplicate close
    # at 199 must not cause another 205 counts of forward travel.
    if acceptable(action, current - target):
        LOG.info("Already near %s target at %s. Skipping repeat motion.", action, current)
        return
    pos = robot.open_eyes() if action == "open" else robot.close_eyes()
    error = pos - target
    if not acceptable(action, error):
        raise RuntimeError(f"Missed {action} target {target} at {pos} ({error:+d}). Check mechanism.")
    if abs(error) > 2:
        LOG.warning("%s target %d, settled at %d (%+d counts). Continuing without retry.",
                    action, target, pos, error)
    else:
        LOG.info("Eyes %s at %s", action, pos)


async def run(url, robot):
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    queue = asyncio.Queue(maxsize=1)
    loop.add_signal_handler(signal.SIGTERM, stop.set)
    loop.add_signal_handler(signal.SIGINT, stop.set)

    def request(action):
        if stop.is_set():
            return
        # Coalesce commands while moving. Never interrupt a motor command,
        # but let the newest event replace an obsolete pending target.
        if not queue.empty():
            queue.get_nowait()
            queue.task_done()
        queue.put_nowait(action)

    if robot is not None:
        loop.add_signal_handler(signal.SIGUSR1, request, "closed")
        await asyncio.to_thread(motor_call, initialize, robot)
        if stop.is_set():
            return

    async def worker():
        while True:
            action = await queue.get()
            try:
                if stop.is_set():
                    return
                await asyncio.to_thread(motor_call, move, robot, action)
            finally:
                queue.task_done()

    watcher = asyncio.create_task(listen(url, request, robot is None))
    stopping = asyncio.create_task(stop.wait())
    motor = asyncio.create_task(worker()) if robot is not None else None
    tasks = [watcher, stopping] + ([motor] if motor else [])
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        stop.set()
        watcher.cancel()
        stopping.cancel()
        if motor and queue.empty():
            queue.put_nowait(None)
        # Finish any bounded motion before the Furby context releases GPIO.
        await asyncio.gather(*tasks, return_exceptions=True)


def serve(url, context):
    try:
        with context as robot:
            asyncio.run(run(url, robot))
    except MotionFault:
        # Docker on-failure must not re-home after a known motor fault.
        # The context has released the GPIO lines before this clean stop.
        LOG.exception("MOTOR STOP: inspect mechanism and feedback before manual restart. "
                      "Automatic restart inhibited (exit 0).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--monitor", action="store_true", help="Log events without accessing GPIO")
    parser.add_argument("--url", default=URL)
    parser.add_argument("--lead", type=int, default=8, help="Initial motor cutoff lead in counts (1-20)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if args.monitor:
        context = nullcontext()
    else:
        from furby import Furby
        context = Furby(lead=args.lead)
    serve(args.url, context)
