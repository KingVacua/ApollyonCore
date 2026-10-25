# Network lane

**Status:** local admission gate only. Not a deployed network.

`apollyon.network.admit` denies incomplete records and unfamiliar destinations. A complete record for `local:ledger` or `local:board` returns `ALLOW_LOCAL_ONLY`. `socket_opened` is always false. Nothing is executed.

This does not satisfy AP-RULE-003 as an installed boundary. No host, port, or external connector is opened by this file.
