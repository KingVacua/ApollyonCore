# Dashboard binding

**Status:** `UNBOUND`
**Checked:** 2026-10-24
**Not a deployment.** Not authentication.

The Computer-task dashboard artifact was not in Project Files, Google Drive, GitHub, or Gmail. Task notification links are not the artifact body.

`apollyon.board.build_snapshot` writes a local JSON snapshot with schema `vacuainterval.board_snapshot.v0`. It does not open a network connection and does not execute a recommendation.

A later bind requires the artifact body, a field map, and a separate approval. Binding is not proof the UI is live.
