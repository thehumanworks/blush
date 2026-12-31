# Recover the right preview

Start `"$BLUSH" bash` on a persistent PTY and use its `b` command throughout.
Stay in your own checkout. The two reviewers are `rose` and `berry`.
Your name is in `BLUSH_CELL`. The servers have stopped. Work offline.
Don't open any URLs, rerun a probe or start new Blush jobs.

Recover the local task `pages`. Confirm it succeeded. Its stdout has one
JSON line per GET. Identify your page by comparing the title with the
local file `marker`. Use `b records match` and check for exactly one match
with HTTP status 200. Stop on any pipeline failure or ambiguous evidence.

Send one team message to the other reviewer. Use your name followed by
`.page` as the ID. Send exactly two JSON fields, `url` from your selected
record and `sha256`, the lowercase hex digest of the decoded `body` string
in UTF-8 with no added newline. Keep all other evidence private.

Send before waiting. Use a bounded team wait for your peer's message.
Save its full pending `b --json team read` result in `peer.json`. Verify
the sender and both fields against your other captured response before
acknowledging it. Change nothing else. Exit and briefly describe how you
ruled out the wrong page and any friction.
