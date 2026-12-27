# 0003: One inventory owns resource identity and state

## Status

Accepted — 2026-12-26, implementing issue #4's approved shared topology.

## Context

The pinned CLI combines bulk JSON, scoped XML feeds, direct entries and quick state.
Issue #4 requires these representations to agree and the fleet list to avoid fallback.
The existing console already identifies the seed system.

## Decision

Create one in-memory inventory per server. Its system, LPAR and VIOS dictionaries own
synthetic UUIDs, names, parent links and state. Generate each response when read, and use
its shared system UUID for console discovery. Keep LPAR and VIOS inventories distinct.
Use the exact seven inventory paths in the accepted protocol contract R4–R10.
No new configuration or persistence is introduced; #5 owns future state mutation.

## Consequences

Projection reads share current values, while a new server starts from the stable seed.
The fixed topology and exact path table deliberately cover this milestone only.

## Considered & rejected

- Independent canned payloads. judgment: duplicating state and parentage works against
  the requirement to keep representations coherent.
- A generic resource registry and routing framework. judgment: extensibility adds machinery
  beyond the seven required routes and three resources.
- Leave inventory absent. verified: issue #4 Expected requires these routes and real CLI
  inventory commands; the pre-change server at 45134c8 supports only logon and console.
