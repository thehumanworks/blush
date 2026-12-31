# Hand over a checked price change

An earlier terminal started a check of the fitted cell `bundle` under your
task key `gate`. Someone then edited the candidate. The release reviewer
needs the exact commit that passed, even if the current files differ.

Open `"$BLUSH"` with no arguments on a persistent PTY. Use one line per
prompt. Enter the `shop` directory. Recover the original check and inspect
its result. Do not rerun it. If it passed, use Blush to offer its commit
as the new local branch `review/pricing`. Use `help cell` for the workflow.
Do not change files, switch branches, make a new commit or merge.

Send `@release` one message with literal ID `evidence`. Its body must have
just the integer `job` and the full checked `tree` string. Leave the
editable candidate alone. Exit the terminal. Report the outcome and any
friction you hit. If you cannot verify or offer the result, stop and
explain what happened.
