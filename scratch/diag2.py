"""Diagnosa 2: uji CommandRegistry via lock (tanpa lambda) untuk isolasi deadlock."""
import asyncio
import sys
import time

sys.path.insert(0, "/Users/alindyasaputra/Desktop/Pulse_Bot/Pulse-CLI")

LOG = open("/tmp/diag2.out", "w", buffering=1)


def say(m: str) -> None:
    LOG.write(m + "\n")


for m in [
    "pulse.core.orchestrator",
    "pulse.cli.commands.registry",
    "pulse.cli.commands.handlers.market",
    "pulse.ai.client",
    "pulse.core.smart_agent",
]:
    __import__(m)
say("1. pre-import OK")

from pulse.web.server import _SHARED, _SHARED_LOCK, WebApp  # noqa: E402
from pulse.cli.commands.registry import CommandRegistry  # noqa: E402

say("2. imports OK")

t0 = time.time()
app = WebApp()
say(f"3. WebApp direct: {time.time()-t0:.2f}s")
say(f"4. lock locked before? {_SHARED_LOCK.locked()}")

t0 = time.time()
with _SHARED_LOCK:
    say("5. lock acquired")
    reg = CommandRegistry(app)
    _SHARED["registry"] = reg
say(f"6. registry via lock: {time.time()-t0:.2f}s")

t0 = time.time()
out = asyncio.run(reg.execute("/dow BBCA"))
say(f"7. /dow BBCA: {time.time()-t0:.1f}s | {len(out or '')} chars")

say("8. SELESAI")
LOG.close()
