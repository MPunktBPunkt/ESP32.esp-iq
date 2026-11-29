# SYNC — esp-hub-base vendor policy

Consumer: **ESP32.esp-iq**  
Source: `MPunktBPunkt/ESP32.esp-hub` → `esp-hub-base` (target pin **1.12.0**)

## Phase 0 status

Core is **not** vendored yet. Phase 1 will:

1. Copy/sync `esp-hub-base/src/core/` → `esp-iq/src/core/`
2. Fill `hub-base.manifest.json` (BASE_SYNC / INTENTIONAL_FORK / GENERATED)
3. Add `tools/hub_base_sync.py` wrapper (see `esp32.wireguard`)
4. Pack UI via hub `pack_ui_core.py`

## Rules

- Prefer BASE_SYNC over forks.
- Fork only with documented reason (WireGuard needed `network()` / join-extra).
- IQ dump adapter stays under `src/iq/` — never silently patch undoc regs into core.
