"""California State Controller's Office public bulk download.

# VERIFY: column names below follow the published CA SCO download layout as understood
# at authoring time. Re-check against the live file's header before enabling the source;
# schema drift detection fails the run if they differ.
"""

from __future__ import annotations

from mb_workers.ingestion.adapters.base import ColumnContract, CsvAdapter, PropertyRecordIn, RawRow, Reject

NAUPA_PREFIX_MAP = {  # VERIFY against NAUPA standard property codes
    "AC": "bank_account",
    "CK": "uncashed_check",
    "CT": "court_deposit",
    "IN": "insurance",
    "SC": "securities",
    "CS": "securities",
    "UT": "utility_deposit",
    "SD": "safe_deposit_box",
    "MS": "other",
    "GC": "gift_card",
    "TR": "other",
    "PR": "payroll",
}


class CaScoAdapter(CsvAdapter):
    source_code = "CA_SCO"
    state = "CA"
    name_order = "last_first"
    contract = ColumnContract(
        required=frozenset(
            {
                "PROPERTY_ID",
                "PROPERTY_TYPE",
                "CASH_REPORTED",
                "OWNER_NAME",
                "OWNER_STREET_1",
                "OWNER_CITY",
                "OWNER_STATE",
                "OWNER_ZIP",
                "HOLDER_NAME",
            }
        ),
        optional=frozenset(
            {
                "OWNER_STREET_2",
                "OWNER_STREET_3",
                "OWNER_COUNTRY_CODE",
                "SHARES_REPORTED",
                "NAME_OF_SECURITIES_REPORTED",
                "NO_OF_OWNERS",
                "CURRENT_CASH_BALANCE",
                "NUMBER_OF_PENDING_CLAIMS",
                "NUMBER_OF_PAID_CLAIMS",
                "HOLDER_STREET_1",
                "HOLDER_STREET_2",
                "HOLDER_STREET_3",
                "HOLDER_CITY",
                "HOLDER_STATE",
                "HOLDER_ZIP",
                "CUSIP",
                "DATE_REPORTED",
            }
        ),
    )
    property_type_map = NAUPA_PREFIX_MAP
    record_url_template = (
        "https://claimit.ca.gov/app/claim-search?propertyId={pid}"  # VERIFY deep-link format
    )

    def normalize(self, row: RawRow) -> PropertyRecordIn | Reject:
        amount = row.get("CURRENT_CASH_BALANCE") or row.get("CASH_REPORTED")
        return self.build(
            pid=row.get("PROPERTY_ID", ""),
            owner=row.get("OWNER_NAME", ""),
            street=row.get("OWNER_STREET_1", ""),
            city=row.get("OWNER_CITY", ""),
            st=row.get("OWNER_STATE", ""),
            postal=row.get("OWNER_ZIP", ""),
            holder=row.get("HOLDER_NAME", ""),
            ptype=row.get("PROPERTY_TYPE", ""),
            amount=amount,
            band=None,
            year=row.get("DATE_REPORTED"),
        )
