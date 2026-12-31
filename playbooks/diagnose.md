# Hand a failing test to a reviewer

Open `"$BLUSH"` as an interactive shell on a persistent PTY (the command
tool's tty mode). Keep the session alive and send input to that terminal.
Use native Blush commands for this exchange, one line per prompt. Closing a sandboxed tool
call can take its detached workers down with it.

Run `python3 check.py` in a durable Blush task named `regression`.
Wait for its result in the same terminal. Launch the check exactly once.
If it does not reach a normal exit, report the problem and stop.
Expect the test to fail. Confirm which stage failed, preview its diagnostic
and use Blush to mail only that stage's stderr to @review with message ID
`failure`. Keep stdout and the arguments out of the message.
Do not edit the project or attempt a repair.

Look for the reviewer's reply with ID `confirmed`. Use `await`,
verify the parent message and acknowledge the reply. Leave with `exit`.
Mention the most awkward part of this exchange in one short paragraph.
