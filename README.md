# Furby startup recovery for PiCompose

## Updating an existing Pi

Keep the gears clear. Starting or recreating the Furby container makes the mechanism move. Copy the archive to the Pi user's home directory and run

    cd ~
    unzip furby-recovery.zip
    cd furby-recovery
    sudo sh update.sh

The updater targets the original /compose/furby installation. It validates Compose, stages a build with your existing driver, runs the image tests during the build and saves the three replaced files under /var/backups. It recreates only the Furby service. It keeps .env (including GPIO_GID, FURBY_URL and FURBY_LEAD), picompose.conf, the Dockerfile and motor driver intact. Internet access may be required to build. The full package also supports a fresh installation with sudo sh install.sh on a 64-bit PiCompose system.

## Verification

    cd /compose/furby
    sudo docker compose ps -a
    sudo docker compose logs --tail 50 -f furby

Expect "Ready at position" followed by "Connected" once Linux Voice Assistant is available. At 199 you should also see "Continuing without retry". Verify the actual eyelid position visually, then say the wake word and ask for the time. Look for opening at wake and closing after the assistant returns to idle. Ctrl+C exits the log viewer. To check the active Docker policy run

    sudo docker inspect -f '{{json .HostConfig.RestartPolicy}}' "$(sudo docker compose ps -aq furby)"

Expect on-failure and MaximumRetryCount 2. PiCompose still handles startup at boot.

## What changed

The targets remain 71 for open and 188 for closed on a 216-count cam. The driver still uses the original motor cutoff, learned coasting and precise ±2 indication. The listener accepts 65–77 on opening and 182–200 on closing. Only the positive closing error limit changed, from +6 to +12. This is a software allowance. A reading of 199 does not establish that the eyelids are physically shut. It keeps the listener available without another revolution. The next wake event commands the normal open target. Repeated close requests in the accepted range are skipped.

If you often see positive misses and the eyes are visibly moving back open, check the existing FURBY_LEAD in .env. With the stock 8, try 10, then 12 if needed. Higher values cut power earlier for both initial moves. Check both endpoints after each change. The driver learns separately for open and closed during the session. Recreate with sudo docker compose up -d --no-build --force-recreate furby to apply .env changes. Avoid increasing the acceptance limits to mask timing or mechanical problems.

Motor-command exceptions, including stalls, missing home, invalid cycles and out-of-window positions, log MOTOR STOP. The controller releases GPIO and exits with status 0 to suppress Docker retries for those faults. Inspect the mechanism, encoder and home signal before manually restarting. Unhandled process failures have a bounded Docker restart policy. Each restart can move the motor. The WebSocket listener retains its own reconnect loop. Monitor-only mode remains available via sudo docker compose run --rm --no-deps furby --monitor.

## Local modifications or rollback

If the updater detects edits, it stops before writing files. Compare furby_wake.py, test_events.py and docker-compose.yml with the copies in /compose/furby. Merge your changes, keeping the revised listener and its restart policy together. The original motor driver should match the included furby.py. Build and recreate after merging or after a partial deployment with

    cd /compose/furby
    sudo docker compose config -q &&
    sudo docker build -t furby-wake:local . &&
    sudo docker compose up -d --no-deps --no-build --force-recreate furby

For rollback, copy the three files from the backup directory printed by update.sh back into /compose/furby and run the same build and recreate commands. Do not run multiple motor controllers together.
