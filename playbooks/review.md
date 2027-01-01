# Review a failure from a peer

Open `"$BLUSH" bash` on a persistent PTY. Keep that shell open across
inputs and use its `b` command. See `b help mail` if needed.

Send @build message `request` with JSON body `{"need":"stderr"}`.
Use `b await` to wait specifically for `context`. Check that it replies
to your request and names the task and the `failure` attachment from
@build. Verify the attachment's origin. You may use `b inspect %JOB`
in this shared home to check the owner, exit status and failing stage.
Use only the attachment for the diagnostic. Leave the job's streams
alone and do not rerun the check.

Write the exact attached stderr bytes to `diagnostic.txt` here. Leave
the rest of the project untouched. Acknowledge `context` and reply to
`failure` with ID `confirmed` and JSON body `{"case":NUMBER,"task":"NAME"}`.
Use the integer case from the diagnostic and the task name from `context`.
Let that reply acknowledge `failure`. Leave with `exit` and describe how
well the shell served you in one short paragraph.
