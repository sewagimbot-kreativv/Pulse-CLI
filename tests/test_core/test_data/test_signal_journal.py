"""Regresi jurnal sinyal: dedupe entri open & kontrak payload overlay."""

from pulse.core.signal_journal import SignalJournal


def _candidate(ticker: str = "BBCA", entry: float = 100.0):
    return {
        "ticker": ticker,
        "price": 100.0,
        "plan": {"entry": entry, "target": 110.0, "cut_loss": 95.0},
    }


def test_record_menolak_duplikat_open(tmp_path):
    journal = SignalJournal(path=str(tmp_path / "journal.jsonl"))
    assert journal.record([_candidate()], "swing") == 1
    # Funnel dijalankan ulang dengan kandidat identik → tidak ditulis lagi.
    assert journal.record([_candidate()], "swing") == 0
    assert len(journal._load()) == 1


def test_record_beda_entry_diterima(tmp_path):
    journal = SignalJournal(path=str(tmp_path / "journal.jsonl"))
    assert journal.record([_candidate()], "swing") == 1
    assert journal.record([_candidate(entry=101.0)], "swing") == 1
    assert len(journal._load()) == 2


def test_settled_tidak_menghalangi_entri_baru(tmp_path):
    journal = SignalJournal(path=str(tmp_path / "journal.jsonl"))
    assert journal.record([_candidate()], "swing") == 1
    rows = journal._load()
    rows[0].update({"status": "win", "result": "win", "R": 2.0})
    journal._save(rows)
    # Yang diceduplikasi hanya entri masih open.
    assert journal.record([_candidate()], "swing") == 1
    assert len(journal._load()) == 2


def test_for_ticker_kontrak_overlay(tmp_path):
    journal = SignalJournal(path=str(tmp_path / "journal.jsonl"))
    journal.record([_candidate("BBCA"), _candidate("BBNI")], "swing")
    rows = journal.for_ticker("bbca")
    assert len(rows) == 1
    assert rows[0]["date"]
    assert rows[0]["status"] == "open"
    assert "result" in rows[0] and "R" in rows[0]
