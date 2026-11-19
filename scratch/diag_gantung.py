"""Diagnosa: cari titik gantung pada jalur /api/command/stream.

Menjalankan pre-import lengkap (seperti blok __main__ server), lalu mengukur
waktu tiap tahap. Output ke /tmp/diag.out agar tidak terganggu buffering shell.
"""
import asyncio
import sys
import time

sys.path.insert(0, "/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI")

LOG = open("/tmp/diag.out", "w", buffering=1)


def say(msg: str) -> None:
    LOG.write(msg + "\n")


PRE_IMPORT = [
    "pulse.core.data.market_scanner",
    "pulse.core.data.stockbit",
    "pulse.core.orchestrator",
    "pulse.cli.commands.registry",
    "pulse.cli.commands.handlers.ai_chat",
    "pulse.cli.commands.handlers.flow",
    "pulse.cli.commands.handlers.market",
    "pulse.cli.commands.handlers.screening",
    "pulse.cli.commands.handlers.system",
    "pulse.cli.commands.handlers.technical",
    "pulse.ai.client",
    "pulse.core.smart_agent",
]

say("A. pre-import...")
for m in PRE_IMPORT:
    t0 = time.time()
    __import__(m)
    d = time.time() - t0
    if d > 0.4:
        say(f"   lambat {m}: {d:.1f}s")
say("B. pre-import selesai")

from pulse.web.server import get_registry, get_web_app  # noqa: E402

t0 = time.time()
app = get_web_app()
say(f"C. get_web_app: {time.time()-t0:.2f}s | base_url={app.ai_client.base_url} model={app.ai_client.model}")

t0 = time.time()
reg = get_registry()
say(f"D. get_registry: {time.time()-t0:.2f}s")

for cmd in ("/dow BBCA", "/bandar BBCA"):
    t0 = time.time()
    try:
        out = asyncio.run(reg.execute(cmd))
        say(f"E. {cmd}: {time.time()-t0:.1f}s | {len(out or '')} chars")
    except Exception as exc:
        say(f"E. {cmd}: ERROR setelah {time.time()-t0:.1f}s -> {exc}")

say("F. SELESAI")
LOG.close()
