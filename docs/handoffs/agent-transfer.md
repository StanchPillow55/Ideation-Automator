# Rules for anyone continuing this work

- Shape the product around workflow and artifacts, not chat.
- Every generated claim must point back to its source text.
- No final brief without human review.
- Model output must match a schema before it is stored.
- Persistent state lives outside the GPU machine.

The files that break most easily are `api/models.py`, `api/tasks.py`, `api/services/export.py` and `api/db.py`. What works and what comes next is in [current-state.md](current-state.md).
