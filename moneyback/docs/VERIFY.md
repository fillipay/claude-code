# Values that need verification before production (`# VERIFY`)

| Where | What |
|---|---|
| `data/seed.yaml` | `legal_basis`/`legal_approved` for CA_SCO, NY_OSC, TX_CPA (set true for synthetic local data only) |
| `data/seed.yaml` | All deep-link URLs (MissingMoney, NAUPA directory, TreasuryDirect, IRS, HUD, PBGC, DoL) and whether name prefill is supported |
| `data/seed.yaml` | State portal URLs for NY and TX; `typical_processing_days` for CA/NY/TX |
| `data/seed.yaml` | IL fee cap 10%, IL/NC finder registration rules |
| `adapters/ca_sco.py` | CA SCO column names, record deep-link format, NAUPA property-code prefix map |
| `adapters/ny_osc.py`, `tx_cpa.py` | Placeholder layouts until the delivered files' layouts are on file |
| `reference_data.py` | Common-surname rank list vs. Census 2010 file; nickname table should be replaced with a licensed dataset |
| BLUEPRINT §1/§4 | Market statistics and the Apple Siri third-party-filer claim (not used in product copy) |
