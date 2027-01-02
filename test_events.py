"""Loopback integration test. No GPIO or running satellite required."""
import asyncio
import json
import os
import signal
import unittest
from unittest.mock import patch, MagicMock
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
        self.position = 199 if len(self.moves) == 2 else 192
        return self.position

    def open_eyes(self):
        self.moves.append("open")
        self.eyes_open = True
        self.position = 71
        return self.position


class RecoveryTests(unittest.TestCase):
    def test_exact_miss_with_duplicate(self):
        r = Robot()
        with self.assertLogs("furby", level="WARNING") as logs:
            fw.initialize(r)
        self.assertIn("settled at 199 (+11 counts)", logs.output[0])
        fw.move(r, "closed")
        self.assertEqual(r.moves, ["home", "close"])
        fw.move(r, "open")
        self.assertEqual(r.position, 71)

    def test_bounds(self):
        for action, low, high in (("open", 65, 77), ("closed", 182, 200)):
            for position in range(217):
                self.assertEqual(fw.acceptable(action, position-fw.TARGETS[action]),
                                 low <= position <= high)

    def test_motion_stop(self):
        for case in ("stall", "cycle", "overshoot", "undershoot", "no reference"):
            with self.subTest(case=case):
                ctx = MagicMock()
                robot = ctx.__enter__.return_value
                robot.position = 5
                if case == "stall":
                    robot.home.side_effect = RuntimeError("stalled encoder")
                elif case == "cycle":
                    robot.close_eyes.side_effect = RuntimeError("Home after 205 counts")
                elif case == "no reference":
                    robot.position = None
                else:
                    robot.close_eyes.return_value = 201 if case == "overshoot" else 181
                with self.assertLogs("furby", level="ERROR") as record:
                    fw.serve(fw.URL, ctx)
                self.assertIn("MOTOR STOP", record.output[0])
                robot.home.assert_called_once()
                ctx.__exit__.assert_called_once()
                self.assertLessEqual(robot.close_eyes.call_count, 1)

    def test_unrelated_crash_propagates(self):
        ctx = MagicMock()
        ctx.__enter__.return_value = None
        with patch.object(fw, "listen", side_effect=ValueError("test crash")):
            with self.assertRaisesRegex(ValueError, "test crash"):
                fw.serve(fw.URL, ctx)

    def test_motion_fault_after_startup(self):
        async def send(url, request, monitor):
            request("open")
            await asyncio.sleep(3)
            raise AssertionError("worker failed to stop")

        r = Robot()
        with patch.object(fw, "listen", send), patch.object(r, "open_eyes", return_value=78):
            with self.assertRaisesRegex(fw.MotionFault, "Missed open target"):
                asyncio.run(fw.run(fw.URL, r))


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
    unittest.main()
