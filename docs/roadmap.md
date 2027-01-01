# What to build next

Can a second agent recover the original failure after a repair, without
repeating the work? [Try it locally](handover.md#start-a-fresh-session).
Blush runs ordinary programs and keeps receipts, bounded output and
mail. Each agent owns its reasoning, credentials and retry decisions.

## Priorities

1. **Keep the two-platform pin usable.** [rc.7](release.md#source-candidate-for-010-rc7)
   passed the [release gates](release.md#release-gates) for source builds.
   The [candidate record](https://github.com/thehumanworks/blush/issues/51)
   separates that decision from publishing binaries. A public upgrade
   between two published versions remains open in
   [#20](https://github.com/thehumanworks/blush/issues/20).
2. **Keep checking first use.** On [three public C projects](https://github.com/thehumanworks/blush/issues/140#issuecomment-8268354440),
   six fresh agents recovered the exact compiler error with
   [one call](../README.md#run-a-check-from-an-agent-tool). Six more
   reported the missing evidence when the whole tool stopped. Compare
   that with [the initial failures](https://github.com/thehumanworks/blush/issues/136#issuecomment-8267951281)
   before changing discovery or the default task behavior. For error
   messages, [compare first corrections on six rejected commands](https://github.com/thehumanworks/blush/issues/147#issuecomment-8270254017).
   The [interactive comparison](https://github.com/thehumanworks/blush/issues/151#issuecomment-8270636779)
   found no reason to change ordinary help or add output to `b parse`.
   Before adding a readiness signal, [identify a terminal client](https://github.com/thehumanworks/blush/issues/155)
   that can act on it while draining output.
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
- **Queue a guest check.** A [bound task](cells.md#keep-the-receipt-on-the-host)
  keeps its receipt on the host. In a [comparison with 40 matched scenarios](https://github.com/thehumanworks/blush/issues/162#issuecomment-8272610846)
  agents used either documented form successfully. Only the bound task
  detected the replacement checkout before starting the guest.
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
