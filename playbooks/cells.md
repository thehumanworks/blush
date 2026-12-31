# Repair one entry in a release manifest

Another agent is editing the same manifest in a separate Blush cell.
Use `"$BLUSH" bash` on a persistent PTY. Use its `b` command for tasks and
mail. Your cell name is in `BLUSH_CELL`. Stay in your own checkout.
The two cell names are `linux` and `macos`.

Your platform's artifact has changed. Fix only its SHA-256 line in
`SHA256SUMS`. Keep the spacing, every other record, and every other file
intact. Do not stage, commit or merge. The other agent will fix their line.

When ready, run `python3 -B check.py` once as a durable task named
`verify`. Keep the same terminal open and wait for it. The program records
the attempt and prints a fresh receipt to stderr when the digest matches.
Stop and report a failed or cancelled check. Never retry the verifier.

Use `b team send-stderr` to share the successful first stage with the
other agent. The message ID is your platform followed by `.verified`.
Send before waiting. Use `b team await` with a timeout in milliseconds
for the corresponding message from your peer. Save the successful wait
result with `> wake.json` before acknowledging. Check the origin and write
their exact attached stderr to `peer.txt` in your checkout. Acknowledge it,
then exit. Give one short observation about collaboration in Blush.
