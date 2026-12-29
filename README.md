# Furby wake-word listener

Run on the Raspberry Pi host as pi. This package includes furby.py with BCM 12 for the encoder, 25 for home, and 23/24 for the motor. The 216-count cycle uses open target 71 and closed target 188. Keep the existing Linux Voice Assistant running. Exit any other Furby motor controller before driving the motor.

## Check the connection

From /home/pi/furby-wake run

```sh
sudo apt install python3-websockets
python3 furby_wake.py --monitor
```

Say your wake word and look for wake_word_detected. Ctrl+C stops the monitor. It never imports lgpio. This uses the local LVA peripheral WebSocket API v1 at ws://127.0.0.1:6055/ and sends no application commands. If it cannot connect, check the installed LVA version, peripheral API settings, port and Docker networking. Keep the unauthenticated API local. For a different local port pass --url ws://127.0.0.1:PORT/ and add the same option to ExecStart before installing the service.

## Run

Keep gears clear. Every motor-enabled start homes and closes the eyes once. A wake event opens the eyes. Idle and conversation end do nothing. Ctrl+C stops the foreground process after any current bounded movement finishes.

```sh
python3 furby_wake.py
```

Exit the foreground copy before installing. The supplied unit assumes user pi, /home/pi/furby-wake and /usr/bin/python3 with lgpio and websockets. It starts at boot, retries lost WebSocket connections without homing again and stays stopped after a hardware error. Inspect the mechanism and logs before restarting.

```sh
sudo install -m 644 furby-wake.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now furby-wake.service
journalctl -u furby-wake.service -f
```

Manually close the eyes for another test with `sudo systemctl kill --signal=SIGUSR1 --kill-who=main furby-wake.service`. To stop and disable use `sudo systemctl disable --now furby-wake.service`.

[Linux Voice Assistant](https://github.com/OHF-Voice/linux-voice-assistant)
