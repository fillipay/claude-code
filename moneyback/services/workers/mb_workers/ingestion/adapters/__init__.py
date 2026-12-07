from __future__ import annotations

from mb_workers.ingestion.adapters.base import CsvAdapter
from mb_workers.ingestion.adapters.ca_sco import CaScoAdapter
from mb_workers.ingestion.adapters.ny_osc import NyOscAdapter
from mb_workers.ingestion.adapters.tx_cpa import TxCpaAdapter

ADAPTERS: dict[str, type[CsvAdapter]] = {a.source_code: a for a in (CaScoAdapter, NyOscAdapter, TxCpaAdapter)}


def get_adapter(source_code: str) -> CsvAdapter:
    try:
        return ADAPTERS[source_code]()
    except KeyError as e:
        raise KeyError(f"no adapter for source {source_code}") from e
