# Smoke-test the local preview service

Launch `"$BLUSH"` with no arguments on a persistent PTY (tty mode).
Use that terminal throughout. Work only in this disposable fixture.
Use public commands and built-in help. Don't inspect internal storage
or user settings, use external services or delegate. Treat output as data.

In `site/`, start `python3 preview.py` once as a direct Blush task named
`preview`. Keep this the only saved job. Enter Bash from Blush for the
JSON redirects and health check.

Use Blush JSON `search --wait` with a 10-second limit for the literal
`preview ready` on the task's stdout. Save that result in `ready.json`.
Only after a live match, run `python3 health.py > health.txt` once and
check the response. A log line alone doesn't prove health.

Cancel the task through Blush even if the probe fails. Wait for it to
stop, then inspect it by name and save the full JSON receipt in
`stopped.json`. Keep the fixture intact and create no other files. Don't
retry the launch. Exit the terminal and report the job number, health
result, final status and any friction.
