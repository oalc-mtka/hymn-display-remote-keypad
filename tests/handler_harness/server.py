# Runs the web request handler from src/main.py with stand-ins for the
# hardware, on a real asyncio server at 127.0.0.1. Started by drive.py.
# usage: <runtime> server.py <main.py path> <src dir> <port> <html bytes>
#
# Interim until #18: main.py imports machine and network, so the handler is
# cut out of it as text (from the REQUEST_DEADLINE_S comment, or from
# `async def handle_web_request` if that isn't there, up to `async def main`).
import sys
main_path, src_dir, port, html_size = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
sys.path.insert(0, src_dir)
import protocol
try:
    import uasyncio as asyncio
except ImportError:
    import asyncio
CPY = sys.implementation.name == "cpython"

src = open(main_path).read()
a = src.index("# Deadline for a whole") if "# Deadline for a whole" in src else src.index("async def handle_web_request")
b = src.index("async def main():")
code = src[a:b]

def out(*x):
    print(*x)
    try:
        sys.stdout.flush()
    except AttributeError:
        pass

class FakeUart:
    def write(self, b):
        out("UART", b)

async def fake_timer():
    await asyncio.sleep(1000)

ns = {
    "asyncio": asyncio, "protocol": protocol, "uart1": FakeUart(),
    "send_keypad": lambda codes: out("KEYPAD", codes),
    "clear_top": lambda: out("CLEARTOP"),
    "HTML_CONTENT": "x" * html_size,
    "timer_active": False, "timer_task": None,
    "manage_seven_minute_timer": fake_timer,
}
exec(code, ns)
handler = ns["handle_web_request"]

class W:  # CPython StreamWriter has no awrite/aclose
    def __init__(self, w): self.w = w
    def write(self, d): self.w.write(d.encode() if isinstance(d, str) else d)
    async def awrite(self, d):
        self.write(d); await self.w.drain()
    async def aclose(self):
        self.w.close()  # like MicroPython's aclose: close and don't wait for a flush
    def get_extra_info(self, k): return self.w.get_extra_info(k)

active = 0
async def wrapped(r, w):
    global active
    active += 1
    out("ENTER", active)
    try:
        await handler(r, W(w) if CPY else w)
    finally:
        active -= 1
        out("EXIT", active)

async def main():
    await asyncio.start_server(wrapped, "127.0.0.1", port)
    out("READY")
    while True:
        await asyncio.sleep(10)

asyncio.run(main())
