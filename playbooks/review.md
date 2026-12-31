# Review a failure from a peer

Use your command tool's persistent PTY mode to open `"$BLUSH" bash`. Keep
that interactive shell open across inputs and use its `b` command.
An agent called @build will send you message `failure`. Use `b await` to
wait for incoming mail. Inspect the attachment without rerunning the command
or consulting the original job. Write the exact stderr bytes to
`diagnostic.txt` in your current directory.

Find the failing case number in the diagnostic. Reply to `failure` with ID
`confirmed` and JSON body `{"case": NUMBER}` using the actual integer.
The original message should be acknowledged as part of that reply.
Keep the rest of the project untouched. Leave with `exit`. In one short
paragraph, describe how well the shell served you.
