"""Texas Comptroller dataset delivered by email request; ops uploads it in admin.

# VERIFY: layout comes with the delivered dataset; placeholder contract until on file.
"""

from __future__ import annotations

from mb_workers.ingestion.adapters.base import ColumnContract, CsvAdapter, PropertyRecordIn, RawRow, Reject


class TxCpaAdapter(CsvAdapter):
    source_code = "TX_CPA"
    state = "TX"
    name_order = "first_last"
    contract = ColumnContract(
        required=frozenset(
            {
                "PROPERTY_ID",
                "OWNER_NAME",
                "OWNER_ADDRESS",
                "OWNER_CITY",
                "OWNER_STATE",
                "OWNER_ZIP",
                "HOLDER",
                "TYPE",
                "AMOUNT",
                "YEAR",
            }
        ),
        optional=frozenset({"CO_OWNER"}),
    )
    property_type_map = {
        "AC": "bank_account",
        "CK": "uncashed_check",
        "IN": "insurance",
        "SC": "securities",
        "PR": "payroll",
        "UT": "utility_deposit",
        "RF": "refund_credit",
        "MS": "other",
    }

    def normalize(self, row: RawRow) -> PropertyRecordIn | Reject:
        return self.build(
            pid=row.get("PROPERTY_ID", ""),
            owner=row.get("OWNER_NAME", ""),
            street=row.get("OWNER_ADDRESS", ""),
            city=row.get("OWNER_CITY", ""),
            st=row.get("OWNER_STATE", ""),
            postal=row.get("OWNER_ZIP", ""),
            holder=row.get("HOLDER", ""),
            ptype=row.get("TYPE", ""),
            amount=row.get("AMOUNT"),
            band=None,
            year=row.get("YEAR"),
            co_owner=row.get("CO_OWNER", ""),
        )
