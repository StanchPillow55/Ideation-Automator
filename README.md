# research-ops-agent

Governed Research Ops Agent local hackathon fork.

The active application still lives under `multimedia-sourcer/`. The current implementation supports PDF, text, and markdown sources. Workspace and artifact language is exposed through API aliases while intentionally preserving compatibility-oriented internals such as `/v1/packs`, `pack_id`, and the inherited `SlidePack`/`slidepacks` persistence shape.

## Alignment docs

- [Product vision](docs/product/vision.md)
- [System overview](docs/architecture/system-overview.md)
- [Current state handoff](docs/handoffs/current-state.md)