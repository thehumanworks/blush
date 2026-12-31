# Finish the release package checks

The terminal running batch `verify` disconnected. Find its saved progress
and concurrency limit. Keep that same name, width and working directory.
Do not cancel it, start a replacement or run any checks outside the batch.

Two plans are available. Both run the same local checksum checker.
`revised.json` is a disposable compatibility test with one proposed digest
change. Confirm Blush rejects it for the existing batch. Save the JSON
error from stderr in `conflict.json`. Stop if it is accepted.

Resume the batch with `approved.json` and let all packages finish. A
nonzero batch exit can mean a package failed validation. Check the item
results. Stop if any check was interrupted.

Find the package that failed. Save its stderr window with
`b --json %N.err > failure.json` using its actual job number. Check the
diagnostic and send only that stage's stderr to `@release` as message
`mismatch` using Blush's attachment command. Leave the evidence pending.
Do not edit any inputs or create other files. Report the release decision
and one observation about resuming the batch.
