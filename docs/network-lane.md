# Network lane

**Status:** local admission gate only. Not a deployed network.

`apollyon.network.admit` denies incomplete records and unfamiliar destinations. A complete record for `local:ledger` or `local:board` returns `ALLOW_LOCAL_ONLY`. `socket_opened` is always false. Nothing is executed.

- Required fields must be non-empty strings. `None`, a non-map value, a null, a number, a list, or a blank string is treated as incomplete and denied with the field listed in `missing`.
- `status` must be the exact string `ACCEPTED_DESIGN`. A wrong type or value is denied as incomplete. `destination_identity` and `direction` must be strings; wrong types are denied, as are unfamiliar destinations and unknown directions.
- Bad shapes return a plain denial dictionary and never raise a traceback. Decisions are deterministic for the same input, and `missing` follows the documented field order.
- No numeric size, count, or rate limit is documented for this admission gate. It imports no network module, opens no socket, reads no environment token, and starts no thread. Tests use patched socket functions only.

This does not satisfy AP-RULE-003 as an installed boundary. No host, port, or external connector is opened by this file.
