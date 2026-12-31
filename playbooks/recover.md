# Recover a build after the submitter disconnected

You're in a new process. An earlier shell submitted two export jobs. Its
receipts are lost. Recover the **release** export, even if the more recent
job is a preview. You have the same mailbox and home as the original shell.

Do not run an export again or submit any new work. Discover the saved
tasks, identify the right one by its key, check its final status and read
its saved stdout. Preserve the complete binary stream. The result may be
larger than the first JSON window.

Write `release.bin` and `receipt.json` in the current directory. The JSON
must contain just the string `key`, integer `id` and integer `code` for
the release export. Do not create or change any other project files.
Report what made this easy or awkward inside Blush in one short paragraph.
