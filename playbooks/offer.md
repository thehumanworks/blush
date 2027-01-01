# Hand over a checked price change

An earlier terminal checked the fitted cell `bundle` under your task key
`gate`. A later check ran on the same files. Someone then edited the
candidate. The release reviewer needs the exact commit checked by `gate`.

Open `"$BLUSH"` with no arguments on a persistent PTY. Use one line per
prompt. Enter the `shop` directory. Recover `gate` and inspect its result.
Do not rerun either check. If `gate` passed, use Blush to offer its commit
as the new local branch `review/pricing`. Verify that the branch points
directly to that commit. Use `help cell` for the workflow. Do not change
files, switch branches, make a new commit or merge.

Send `@release` one message with literal ID `evidence`. Its JSON body must
contain only the integer `job` and the full `tree` and `commit` strings
from `gate`. Leave the editable candidate alone. Exit the terminal. Report
the outcome and any friction you hit. If you cannot verify or offer the
result, stop and explain what happened.
