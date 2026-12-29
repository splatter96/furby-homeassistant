"""Loopback integration test. No GPIO or running satellite required."""
import asyncio
import json
import os
import signal
import websockets
import furby_wake as fw


class Robot:
    position = 0
    eyes_closed = eyes_open = False

    def __init__(self):
        self.moves = []

    def home(self):
        self.moves.append("home")

    def close_eyes(self):
        self.moves.append("close")
        self.eyes_open = False
        self.position = 192  # Exercise the accepted four-count miss.
        return self.position

    def open_eyes(self):
        self.moves.append("open")
        self.eyes_open = True
        self.position = 71
        return self.position


async def test():
    robot = Robot()

    async def server(ws):
        async def send(*events):
            for event in events:
                await ws.send(json.dumps({"event": event}))

        async def expect(moves):
            while len(robot.moves) < len(moves):
                await asyncio.sleep(0.01)
            assert robot.moves == moves, robot.moves

        expected = ["home", "close"]
        await send("snapshot", "idle", "speaking", "idle")
        for _ in range(2):
            await send("wake_word_detected", "listening", "thinking", "speaking")
            expected.append("open")
            await expect(expected)
            await send("idle", "idle")
            expected.append("close")
            await expect(expected)
        os.kill(os.getpid(), signal.SIGTERM)
        await ws.wait_closed()

    async with websockets.serve(server, "127.0.0.1", 0) as listener:
        port = listener.sockets[0].getsockname()[1]
        await asyncio.wait_for(fw.run(f"ws://127.0.0.1:{port}/", robot), 12)
    assert robot.moves == ["home", "close", "open", "close", "open", "close"]
    print("PASS", robot.moves)


if __name__ == "__main__":
    asyncio.run(test())
