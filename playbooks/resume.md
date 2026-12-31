# Resume a release decision after a disconnect

The previous reader saved the first stderr window of local task `sample`
in `bookmark.json` and disconnected. Keep that file intact. Do not launch
any work or repeat the sample.

The release team has since sent a budget. Append `team:budget` and
`task:sample` in that order to the bookmark's outer `next` array in memory.
Use all those selectors together with `b --json await 30000`. Continue
with each returned outer `next` as separate arguments until it is empty.
Save every new result in order as one complete JSON object per line in
`wakes.jsonl`. This is the only file to create or change.

Check the task completed successfully. Each stderr byte is one unsigned
latency in milliseconds. Count samples above 200 ms across all windows,
including the bookmark. Read the team message from `@release`. Leave the
local message with the same ID untouched. Ship if the slow count is at
most the team's `max_slow`. Reply to the team message with ID `verdict` and
JSON body `{"slow": COUNT, "ship": BOOLEAN}`. Report the decision and one
observation about resuming the wait.
