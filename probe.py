"""Check GPIO chip access and LVA events without requesting any GPIO line."""
import asyncio
import json
import sys
import lgpio
import websockets

async def probe(url):
    h = lgpio.gpiochip_open(0)
    try:
        print("GPIO chip accessible", lgpio.gpio_get_chip_info(h))
    finally:
        lgpio.gpiochip_close(h)
    async with websockets.connect(url, open_timeout=5, close_timeout=2) as ws:
        msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=8))
        if not isinstance(msg, dict) or not msg.get("event"):
            raise RuntimeError("Expected a peripheral API v1 event")
        print("Received LVA event", msg["event"])

if __name__ == "__main__":
    asyncio.run(probe(sys.argv[1]))
