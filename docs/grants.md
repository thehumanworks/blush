# Give another process a read-only excerpt

A reviewer needs 128 bytes of a build failure. The rest of the log contains
private paths. On the trusted side, inspect the exact bytes first. In this
example the error starts at byte 900 of job 41's stderr.

```sh
blush --json output %41 err 900 128
printf 'read 0 32\nread 32 96\n' | blush grant %41 err 900 128 60000
```

The second command demonstrates the exchange from a trusted shell. For a
live handoff, the **owner** starts `blush grant JOB STREAM OFFSET LENGTH TTL_MS`
with two dedicated pipes. Connect the isolated client's outgoing requests to
the reader's stdin and its incoming responses to the reader's stdout. The
owner keeps the process handle and drains stderr separately. Never merge it
into the response pipe. See [the pipe client](../tests/grants.py) for a
working example.

## Protocol

The owner fixes a completed job's `out` or `err`, a zero-based byte offset,
an exact length of 1 to 65536 bytes and a positive lifetime in milliseconds.
The grant can cover either side of a retention gap. Crossing the gap, a
partial read, a live job or an unknown result fails before serving requests.
An existing snapshot survives eviction of the original capture.

Each request is one line of at most 128 bytes, `read OFFSET LENGTH`, with
unsigned decimal numbers separated by single spaces. Offsets start at zero
**inside the excerpt**. Length must be positive and fit entirely. Each reply
is one JSON line with the requested `offset`, exclusive `next` and standard
`base64` bytes. For example, reading three bytes containing `abc` gives

```json
{"offset":0,"next":3,"base64":"YWJj"}
```

An invalid request, out-of-range read or expiry ends the session with
status 1 and an owner-side diagnostic. The client sees EOF. Closing the
request pipe normally ends the reader after pending requests.

## Trust and lifecycle

- The owner must already have access to the home. A routing label such as
  `BLUSH_AS=reviewer` grants no isolation. An unrestricted program running
  as the same OS user can access the original home directly. Provide a
  separate OS account or sandbox outside Blush, with only the two pipes.
  Never give the recipient control of the launch arguments or process.
- The reader copies the selected bytes into memory once. Its request loop
  has only clock and stdio effects. It accepts no paths, job IDs, executable
  commands or alternate streams. It creates no listener, token or on-disk
  snapshot. Anyone holding the pipes can use them or forward the data.
- Review and redact the excerpt before granting it. The reader returns the
  original bytes verbatim. Base64 is an encoding and provides no secrecy.
- The monotonic lifetime starts when the snapshot is ready. Expiry prevents
  new authorizations. An idle or blocked reader can remain resident. To
  **revoke**, terminate and reap the reader using the owner's process
  handle. Always do this at teardown, including after a client disconnects.
  No future request can succeed once the process exits. Bytes already
  authorized, buffered or copied cannot be recalled.
- Stderr reports grant scope and requested ranges as JSON, without payloads.
  A read event records a request within scope, never proof of delivery.
  A failed write to this channel stops the reader before it sends the
  corresponding response. The owner decides whether to retain these events. No audit file is created
  by Blush. Reaping the reader releases the in-memory copy. The original
  capture keeps its usual retention policy.

## Check the recipient boundary

On Linux with unprivileged user namespaces available, run this in a checkout
with a local Blush build.

```sh
nix develop -c python3 tests/grants.py ./blush --sandbox
```

The release exercise runs the client in Bubblewrap with the Nix Python
runtime mounted read-only, a fresh temporary directory and no shared home
or checkout. It reads a binary subrange over the two pipes. The test covers
filesystem visibility and the grant protocol. It does not isolate networking.
The normal CI suite runs the pipe client without requiring user namespaces.
