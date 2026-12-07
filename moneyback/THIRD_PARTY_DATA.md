# Third-party data

| Data | Source | License | Notes |
|---|---|---|---|
| Nickname table (`mb_core/reference_data.py`) | Authored in-house (common English diminutives) | Project license | An external dataset (carltonnorthern/nicknames) was evaluated but has no license file, so it was not used. Replace with a licensed dataset before launch. |
| Common surname ranks | US Census Bureau, 2010 surnames file | Public domain (US government work) | Only rank buckets used. VERIFY against the official file. |
| State unclaimed property files | Per `data_sources.legal_basis` | Per source terms | Only ingested when `legal_approved = true`. Local/dev uses synthetic files only. |
