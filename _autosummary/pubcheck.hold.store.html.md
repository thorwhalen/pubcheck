# pubcheck.hold.store

The local store of holds: the ledger of what was held and the one-time approvals.

Files in the private state folder (the log’s folder), keyed by the hold’s key. The ledger
keeps the target and the desk item’s URL (the held text is dropped once resolved); an
approval is a timestamp, used up by [`consume_approval()`](#pubcheck.hold.store.consume_approval).

### Module Attributes

| [`APPROVAL_SECONDS`](#pubcheck.hold.store.APPROVAL_SECONDS)   | How long an approval stays valid, in seconds.   |
|---------------------------------------------------------------------|-------------------------------------------------|

### Functions

| [`consume_approval`](#pubcheck.hold.store.consume_approval)(key, \*[, now])   | Whether `key` was approved (and not expired); the approval is used up either way.                                                  |
|-------------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------|
| [`grant_approval`](#pubcheck.hold.store.grant_approval)(key, \*[, now])     | Record an approval for `key` (see [`pubcheck.hold.approve()`](pubcheck.hold.html.md#pubcheck.hold.approve)). |

### pubcheck.hold.store.APPROVAL_SECONDS *= 604800*

How long an approval stays valid, in seconds.

### pubcheck.hold.store.consume_approval(key, `*`, now=None)

Whether `key` was approved (and not expired); the approval is used up either way.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### pubcheck.hold.store.grant_approval(key, `*`, now=None)

Record an approval for `key` (see [`pubcheck.hold.approve()`](pubcheck.hold.html.md#pubcheck.hold.approve)).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)
