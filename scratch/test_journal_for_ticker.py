"""Uji langsung SignalJournal.for_ticker() terhadap jurnal nyata."""
import json
import sys
sys.path.insert(0, "/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI")

from pulse.core.signal_journal import SignalJournal

journal = SignalJournal()
print(f"JOURNAL_PATH = {journal.path}")

tickers = ["FAST", "SPTO", "BBCA", "TIDAKADA"]
pass_, fail = 0, 0


def chk(label, cond, extra=""):
    global pass_, fail
    print(("PASS" if cond else "FAIL") + " | " + label + (f" => {extra}" if extra else ""))
    if cond:
        pass_ += 1
    else:
        fail += 1


for t in tickers:
    rows = journal.for_ticker(t, 120)
    print(f"\n--- {t}: {len(rows)} sinyal ---")
    for r in rows[:3]:
        print(f"   {r['date']} gaya={r['gaya']} grade={r['grade']} result={r['result']} R={r['R']}")

    if t == "TIDAKADA":
        chk(f"{t}: emiten tanpa sinyal => []", rows == [], str(rows))
        continue

    if rows:
        # Field wajib untuk overlay chart
        chk(f"{t}: field 'date' ada di setiap baris", all(r.get("date") for r in rows))
        chk(f"{t}: field 'result' ada (boleh None)", all("result" in r for r in rows))
        chk(f"{t}: terurut naik berdasarkan date",
            all(rows[i]["date"] <= rows[i + 1]["date"] for i in range(len(rows) - 1)))
        chk(f"{t}: payload ringan (<=10 field)", all(len(r) <= 10 for r in rows))

print(f"\n=== RESULT: {pass_} passed, {fail} failed ===")
sys.exit(1 if fail else 0)
