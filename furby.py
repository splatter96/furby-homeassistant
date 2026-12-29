"""Blocking control of a single-channel Furby mechanism using lgpio."""
import csv
import time
from contextlib import ExitStack
from threading import Event, Lock

import lgpio as gpio

IN1, IN2, CYCLE = 23, 24, 216


class Furby:
    """Claim BCM GPIOs on construction. Call home() before moving the eyes.

    Movement methods block and return the settled encoder position. Use a
    context manager or call close() when done. GPIO callbacks use a separate
    lock so encoder updates continue while a motion command is running.
    """

    def __init__(self, *, enc=12, home_pin=25, csv_path=None, lead=8):
        if len({enc, home_pin, IN1, IN2}) != 4 or not all(
                pin in range(2, 28) for pin in (enc, home_pin)):
            raise ValueError("Use distinct BCM GPIOs 2..27, excluding motor pins 23 and 24.")
        if not isinstance(lead, int) or not 1 <= lead <= 20:
            raise ValueError("lead must be an integer from 1 to 20")
        self._targets = self._load_targets(csv_path)
        self._leads = {"open": lead, "closed": lead}
        self._enc, self._home_pin = enc, home_pin
        self._motion = Lock()
        self._lock = Lock()
        self._found = Event()
        self._reset()
        self._closed = False
        with ExitStack() as stack:
            self._h = gpio.gpiochip_open(0)
            stack.callback(gpio.gpiochip_close, self._h)
            for pin in (IN2, IN1):
                gpio.gpio_claim_output(self._h, pin, 0)
                stack.callback(gpio.gpio_write, self._h, pin, 0)
            for pin in (enc, home_pin):
                gpio.gpio_claim_alert(self._h, pin, gpio.BOTH_EDGES, gpio.SET_PULL_UP)
                cb = gpio.callback(self._h, pin, gpio.BOTH_EDGES, self._edge)
                stack.callback(cb.cancel)
            self._resources = stack.pop_all()

    def _reset(self):
        self._found.clear()
        self._total = 0
        self._zero = self._last = self._released = None
        self._ready = False
        self._fault = None

    def _check(self):
        if self._closed:
            raise RuntimeError("Furby has been closed")

    def __enter__(self):
        self._check()
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        """Release hardware after any current command finishes. Safe to repeat."""
        with self._motion:
            if not self._closed:
                self._closed = True
                self._resources.close()

    @staticmethod
    def _load_targets(path):
        if not path:
            return {'open': 71, 'closed': 188}
        marks = {}
        labels = {'eyes_open_end': 'open', 'eyes_closed': 'closed'}
        with open(path, newline='', encoding='utf-8-sig') as f:
            reader = csv.DictReader(f)
            reader.fieldnames = [name.strip() for name in reader.fieldnames or []]
            for row in reader:
                key = labels.get(row['label'].strip().lower())
                if key is None or row['cycle'].strip() != str(CYCLE):
                    continue
                if (int(row['IN1']), int(row['IN2'])) != (IN1, IN2):
                    raise ValueError('Motor direction differs from calibration.')
                marks[key] = int(row['position'])
        if len(marks) != 2 or not all(0 <= v < CYCLE for v in marks.values()):
            raise ValueError('Need valid eyes_open_end and eyes_closed rows with cycle=216.')
        return marks

    def _edge(self, chip, pin, level, ns):
        with self._lock:
            if pin == self._enc:
                if level == 1:
                    self._total += 1
                return
            if level == 1:
                if self._released is None:
                    self._released = ns
                return
            if level != 0:
                return
            release, self._released = self._released, None
            if not self._ready or release is None or ns - release < 20_000_000:
                return
            if self._zero is not None:
                distance = self._total - self._zero
                if ns - self._last < 120_000_000 or distance < 12:
                    return
                if distance != CYCLE:
                    self._fault = f'Home after {distance} counts, expected {CYCLE}. Check signals and call home() again.'
                    return
            self._last, self._zero = ns, self._total
            self._found.set()

    def _read(self):
        with self._lock:
            if self._fault:
                raise RuntimeError(self._fault)
            pos = None if self._zero is None else self._total - self._zero
            if pos is not None and pos > CYCLE:
                raise RuntimeError('Exceeded 216 counts without a new home edge. Stopped. Call home() again.')
            return self._total, pos

    @property
    def position(self):
        """Current count since home, or None before homing."""
        self._check()
        return self._read()[1]

    def _at(self, state, pos):
        if pos is None:
            return False
        delta = (pos - self._targets[state] + CYCLE // 2) % CYCLE - CYCLE // 2
        return abs(delta) <= 2

    @property
    def eyes_open(self):
        return self._at("open", self.position)

    @property
    def eyes_closed(self):
        return self._at("closed", self.position)

    def home(self):
        """Move forward to the next home contact. Coast is counted after zero."""
        with self._motion:
            self._check()
            with self._lock:
                self._reset()
                self._released = 0 if gpio.gpio_read(self._h, self._home_pin) else None
                self._ready = True
            try:
                self._seek()
                return self.position
            except BaseException:
                with self._lock:
                    self._reset()
                raise

    def _seek(self):
        start = progress = time.monotonic()
        previous = 0
        try:
            gpio.gpio_write(self._h, IN1, 1)
            while not self._found.wait(0.005):
                now = time.monotonic()
                total = self._read()[0]
                if total != previous:
                    progress, previous = now, total
                if now - progress > 0.30:
                    raise RuntimeError('No encoder progress for 300 ms. Check motor and encoder.')
                if now - start > 3 or total > CYCLE + 12:
                    raise RuntimeError('Home not found within travel/time limit. Check switch.')
        finally:
            gpio.gpio_write(self._h, IN1, 0)
        time.sleep(0.25)

    def _jog(self, ms):
        try:
            # Exactly one finite pulse. IN2 stays low throughout.
            gpio.tx_pulse(self._h, IN1, ms * 1000, 1000, 0, 1)
            deadline = time.monotonic() + 0.30
            while gpio.tx_busy(self._h, IN1, gpio.TX_PWM):
                if time.monotonic() > deadline:
                    raise RuntimeError('Pulse timeout')
                time.sleep(0.002)
        finally:
            gpio.gpio_write(self._h, IN1, 0)
        time.sleep(0.10)

    def _travel(self, stop_at):
        # Compare lifetime counts, so the move continues through home without pausing.
        start = progress = time.monotonic()
        prev = self._read()[0]
        try:
            gpio.gpio_write(self._h, IN1, 1)
            while True:
                total = self._read()[0]
                if total >= stop_at:
                    break
                now = time.monotonic()
                if total != prev:
                    prev, progress = total, now
                if now - progress > 0.25 or now - start > 3:
                    raise RuntimeError('Motion timeout or stalled encoder.')
                time.sleep(0.001)
        finally:
            gpio.gpio_write(self._h, IN1, 0)
        time.sleep(0.13)
        return self._read()[0] - stop_at

    def open_eyes(self):
        """Move to eyes_open_end (default 71)."""
        return self._move("open")

    def close_eyes(self):
        """Move to eyes_closed (default 188)."""
        return self._move("closed")

    def _move(self, state):
        with self._motion:
            self._check()
            total, pos = self._read()
            if pos is None:
                raise RuntimeError("Call home() before moving the eyes.")
            if self._at(state, pos):
                return pos
            distance = (self._targets[state] - pos) % CYCLE
            goal = total + distance
            if distance > self._leads[state]:
                coast = self._travel(goal - self._leads[state])
                if distance >= 30:
                    self._leads[state] = max(1, min(20, coast))
            # Correct shortfalls only. Never chase an overshoot around the cam.
            for _ in range(4):
                before, _ = self._read()
                if before >= goal:
                    break
                self._jog(10)
                if self._read()[0] == before:
                    break
            return self.position
