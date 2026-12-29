# Furby eyes for PiCompose

For a 64-bit PiCompose satellite with Docker Compose v2 and the working Linux Voice Assistant peripheral API on 127.0.0.1:6055. This is a local Docker build, with no change to the LVA stack. Internet access is needed for the first image build. The listener talks only to the local peripheral API and does not need audio or Home Assistant credentials.

## Install from the Pi user's home directory

Keep Linux Voice Assistant running. Exit any manually started Furby motor programs. Leave the old systemd service installed. The installer will check the image and ask before disabling that service. The mechanism moves when the new container starts.

    cd ~
    unzip furby-docker.zip
    cd furby-docker
    sudo sh install.sh

If you ran the previous listener with --lead 12, use sudo sh install.sh 12 instead. The default is 8. The argument sets the initial coast allowance for both directions of eye movement. The motor always turns forward.

The installer builds furby-wake:local, runs a simulated event test during the build and verifies that the container can open gpiochip0 and receive a local LVA event without driving GPIO outputs. Type yes when ready for the motor to move. The installer stops and disables furby-wake.service if present and starts a separate /compose/furby project. It checks that the container is still running after eight seconds before installing picompose.conf. Existing /compose/furby directories are never overwritten.

## Verify

    cd /compose/furby
    sudo docker compose ps
    sudo docker compose logs -f --tail 40 furby

Expect homing, closed position, and a WebSocket connection. Say Hey Jarvis and ask for the time. The eyes should open on wake_word_detected and close on the subsequent idle. Ctrl+C exits the log viewer. After a normal reboot check the same commands and /var/log/picompose.log. If LVA starts later, the listener reconnects automatically without homing again.

BCM encoder 12, home 25, DRV8833 inputs 23 and 24. Targets are open 71 and closed 188 out of 216. Errors of 3 to 6 counts log a warning. A larger miss, stall or invalid cycle stops the process. Inspect the mechanism before restarting. Docker restart is disabled to avoid a repeated homing loop. PiCompose starts the project at boot. Its image pull and scheduled runs are disabled. Manually restarting or recreating the container also moves the motor.

## Commands from /compose/furby

    sudo docker compose stop
    sudo docker compose up -d --no-build
    sudo docker compose run --rm --no-deps furby --monitor
    sudo docker compose run --rm --no-deps --entrypoint python furby /app/probe.py ws://127.0.0.1:6055/

Monitor and probe do not claim motor pins. Use Ctrl+C to exit monitor. To change the initial lead or URL edit .env and run sudo docker compose up -d --no-build. After changing Python code, rebuild with sudo docker build -t furby-wake:local . and run sudo docker compose up -d --no-build --force-recreate. Do not start the old controller simultaneously.

## Troubleshooting and rollback

If preflight fails, check docker info, ls -l /dev/gpiochip0 and ss -ltn | grep 6055. This targets ARM64 with the Python 3.12 lgpio wheel. The device group ID is recorded in .env. Host networking allows reaching LVA on loopback. Keep the LVA API local.

If initial startup fails after handover, check sudo docker compose logs furby from /compose/furby. Correct the fault, then run sudo docker compose up -d --no-build and check the logs. If picompose.conf is missing, copy it from the extracted archive after verification.

To return to the previous systemd service, run these from /compose/furby. Keep the gears clear.

    sudo docker compose down
    sudo mv /compose/furby "/var/backups/furby-$(date +%Y%m%d-%H%M%S)"
    sudo systemctl enable --now furby-wake.service

Only use the final command if you previously installed the systemd unit. Otherwise start your original foreground script.

[PiCompose configuration](https://github.com/florian-asche/PiCompose#configuration)
