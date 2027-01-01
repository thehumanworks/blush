# Hand a failing test to a reviewer

Open `"$BLUSH"` on a persistent PTY and keep it alive across tool calls.
Use native Blush commands, one line per prompt. See `help mail` if needed.

Use `await` for `request` from @review. Check that it asks for stderr
before starting work. Leave it pending for your reply.

Run `python3 check.py` exactly once as a durable task named `regression`.
Wait in this terminal. Expect a test failure. If the check does not exit
normally, report the problem and stop. Identify the failing stage and
preview its diagnostic. Leave the project untouched.

Send @review that stage's complete stderr as an attachment with ID
`failure`. Then reply to `request` with ID `context` and JSON body
`{"task":"regression","evidence":"failure"}`. The reply acknowledges
the request. Keep stdout, arguments and paths out of both messages.

Use `await` for `confirmed`. Verify that @review replied to `failure`
with the correct task name and integer case number, then acknowledge it.
Leave with `exit`. Describe the most awkward part in one short paragraph.
