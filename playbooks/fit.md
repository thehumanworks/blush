# Check the release candidate before integration

Two agents left changes in cells `parser` and `compiler`. Both checks
passed independently. The source has moved since those cells began.
Determine whether their changes can ship together. Leave the original
checkout and both agents' work untouched.

Use a persistent PTY to open `"$BLUSH"`. Run `b help cell` to find how to
combine those cells in that order at their original base. Name the new
cell `candidate`. Keep it for review. Do not manually copy files or
commit, merge, fix or retry anything.

Enter the candidate and run `python3 -B check.py` **once** as a durable
task named `verify`. Wait in that session. A normal nonzero exit can be
the answer. Check the status and the measured demand against the limit.
If the command was cancelled or interrupted, stop and report that.

Send just the complete stdout from your candidate task to `@release`
as team message `capacity`. Use Blush's output attachment. Do not paste
it into JSON or send stderr. Keep the receipt available for the release
reviewer and leave the candidate unchanged. Exit the terminal. Report
your recommendation and one concrete observation about the workflow.
