"""Run the shared RecordStore conformance suite against both adapters."""

from pdf_extract_core.adapters.record import RecordStore
from pdf_extract_core.testing.conformance import RecordStoreConformance
from pdf_extract_recordstore_sql import InMemoryRecordStore, SqliteRecordStore


class TestInMemoryRecordStore(RecordStoreConformance):
    def make_record_store(self) -> RecordStore:
        return InMemoryRecordStore()


class TestSqliteRecordStore(RecordStoreConformance):
    def make_record_store(self) -> RecordStore:
        return SqliteRecordStore(":memory:")
