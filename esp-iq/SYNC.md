# SYNC — esp-hub-base vendor policy

Consumer: **ESP32.esp-iq**  
Source: `MPunktBPunkt/ESP32.esp-hub` → `esp-hub-base` **1.12.0**  
Pinned revision: `82019757887ecc982de0af0debc51fc22c78f8c9`  
Tool: `tools/hub_base_sync.py` → hub `hub_base_vendor_sync.py`  
Manifest: `hub-base.manifest.json`

## Commands

```bash
python3 esp-iq/tools/hub_base_sync.py check
python3 esp-iq/tools/hub_base_sync.py sync
python3 esp-iq/tools/pack_ui.py          # regenerates src/core/UiPagesGz.h (GENERATED)
```

## Rules

- **BASE_SYNC** — 1:1 from pinned revision; never hand-edit; sync restores.
- **INTENTIONAL_FORK** — none in Phase 1.
- **GENERATED** — `UiPagesGz.h` via `pack_ui.py`; sync will not overwrite.
- Prefer BASE_SYNC over forks. IQ code stays under `src/iq/`.

## Phase 1 note

Hub working tree HEAD may move (`f8c9f93…` observed during Phase 1) while the
manifest pin stays at `8201975…`. check/sync always use the **pin**, not dirty HEAD.
