# What to build next

Can a second agent recover the original failure after a repair, without
repeating the work? [Try it locally](handover.md#start-a-fresh-session).
Blush runs ordinary programs and keeps receipts, bounded output and
mail. Each agent owns its reasoning, credentials and retry decisions.

## Priorities

1. **Recover work started inside agent tools.** In [the first trial](https://github.com/thehumanworks/blush/issues/136#issuecomment-8267951281)
   six fresh agents found Blush through `"$BLUSH"` and all six lost
   the background check before an observed start. A tool call may
   end the whole process tree. [#140](https://github.com/thehumanworks/blush/issues/140)
   tests how agents discover foreground checks and what they can
   prove if the tool disappears. Keep recovery of a completed check
   separate from an honest report of missing evidence.
2. **Rehearse the next source build.** Verify one immutable revision on
   both supported systems with [the release gates](release.md#release-gates)
   and [#51](https://github.com/thehumanworks/blush/issues/51). The
   [upgrade drill](../tests/upgrade.py) now carries a pending compiler
   diagnostic through replacement and rollback from [rc.6](https://github.com/thehumanworks/blush/issues/137).
   [#20](https://github.com/thehumanworks/blush/issues/20) still needs
   an upgrade between two published versions.
3. **Defer script discovery** in
   [#90](https://github.com/thehumanworks/blush/issues/90). For a
   known path you can already [review a script and run the checked bytes](../README.md#run-a-reviewed-script).
   The digest covers the script alone. Finding user and project scripts
   and resolving name collisions remain open.

## What works on main

The [command reference](https://thehumanworks.github.io/blush/#commands)
tracks development. See [which build to use](handover.md#which-build-to-use)
before trying these workflows.

- **Recover ordinary work.** [Native Blush](architecture.md#platform-boundary)
  records ordinary foreground pipelines by default so the next agent
  can inspect an unplanned failure. Use [managed Bash](../README.md#move-between-blush-and-bash)
  for arrays, functions and job control. Its ordinary commands bypass
  recording. Use `b task` or `b run` to save work there. A joined
  subprocess can invoke `"$BLUSH"` directly if it loses Bash functions.
  Neither shell retries a failed line in the other language.
- **Return by name.** A [task](../README.md#start-a-task-and-return-by-name)
  uses its request key as a durable name within one home and identity.
  Matching retries recover the receipt. Changed arguments conflict.
  After an edit, use a fresh key to test the new files. The old pass
  describes the earlier run. If the outcome is `Unknown`, check effects
  first. Lost the key? Start at [`home --resume`](../README.md#come-back-to-a-workspace)
  and check older history if needed.
- **Continue a plan.** [Result descriptions](../README.md#learn-the-result-before-launching-work),
  [mixed waits](cells.md#wait-for-a-teammate-or-local-output) and
  [resumable batches](../README.md#resume-a-batch-of-checks) are available.
  Keep the plan and the outer `await` result's `next` selectors. A caller
  must resume unsubmitted work. Check [retention with `home --storage`](../README.md#save-evidence-before-a-job-loses-its-output)
  before relying on saved bytes. A receipt can outlive its capture.

## Before adding features

Decide what the other agent must be able to read or change.

- [Cells](cells.md) separate checkouts and job histories. Ordinary cells
  run with host access. [Linux namespaces](namespaces.md) share the
  kernel. [MicroVMs](microvm.md) add a Linux guest. Both optional launchers
  preserve checkout edits. Networking is open unless you use `--offline`.
- [Team mail](cells.md#share-a-result-with-another-cell) copies evidence
  into a trusted home. Acknowledgement leaves the copy readable.
  To share less, a [grant](grants.md) serves one bounded excerpt over
  pipes. Isolate the recipient separately and give it only the pipes.
  Expiry cannot recall bytes already copied.
- [Web tools](../README.md#search-and-preview-the-web) require a separate
  Blood Browser. Search sends the query to Brave. Challenges can stop it.
  Treat results as untrusted. Two previews can both return HTTP 200.
  Check the final URL and a distinguishing page value as in the
  [preview playbook](../playbooks/preview.md).
