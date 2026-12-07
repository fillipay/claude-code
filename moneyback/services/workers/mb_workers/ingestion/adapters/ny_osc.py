"""New York Office of the State Comptroller owner-name file (request-based, SFTP).

# VERIFY: NY provides the file layout with the approved request. The contract below is
# a placeholder layout used by the synthetic generator until the real layout is on file.
NY publishes amount bands rather than exact amounts in some extracts (§7.5).
"""

from __future__ import annotations

from mb_workers.ingestion.adapters.base import ColumnContract, CsvAdapter, PropertyRecordIn, RawRow, Reject


class NyOscAdapter(CsvAdapter):
    source_code = "NY_OSC"
    state = "NY"
    name_order = "last_first"
    delimiter = "|"
    contract = ColumnContract(
        required=frozenset(
            {
                "OUF_ID",
                "LAST_NAME",
                "FIRST_NAME",
                "CITY",
                "STATE",
                "ZIP",
                "REPORTED_BY",
                "PROPERTY_CODE",
                "AMOUNT_RANGE",
                "YEAR_REPORTED",
            }
        ),
        optional=frozenset({"MIDDLE_NAME", "ADDRESS"}),
    )
    property_type_map = {
        "AC": "bank_account",
        "CK": "uncashed_check",
        "IN": "insurance",
        "SC": "securities",
        "PR": "payroll",
        "UT": "utility_deposit",
        "MS": "other",
    }

    def normalize(self, row: RawRow) -> PropertyRecordIn | Reject:
        last = row.get("LAST_NAME", "")
        owner = (
            f"{last}, {row.get('FIRST_NAME', '')} {row.get('MIDDLE_NAME', '')}".strip(", ") if last else ""
        )
        return self.build(
            pid=row.get("OUF_ID", ""),
            owner=owner if row.get("FIRST_NAME") else last,
            street=row.get("ADDRESS", ""),
            city=row.get("CITY", ""),
            st=row.get("STATE", ""),
            postal=row.get("ZIP", ""),
            holder=row.get("REPORTED_BY", ""),
            ptype=row.get("PROPERTY_CODE", ""),
            amount=None,
            band=row.get("AMOUNT_RANGE") or None,
            year=row.get("YEAR_REPORTED"),
        )
