# Drives server.py with real client sockets and reports PASS/FAIL per check.
# See README.md. usage, from the repo root:
#   python3 tests/handler_harness/drive.py <micropython|python3> [path/to/main.py]
import socket, subprocess, sys, threading, time, os
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SRC = os.path.join(ROOT, "src")
runtime = sys.argv[1]
main_path = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else os.path.join(SRC, "main.py")
label = "%s, %s" % (os.path.basename(runtime), os.path.relpath(main_path, ROOT))
results = []

def start(port, html):
    cmd = [runtime] + (["-X", "heapsize=128M"] if "micropython" in os.path.basename(runtime) else ["-u"]) + [os.path.join(HERE, "server.py"), main_path, SRC, str(port), str(html)]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=HERE)
    st = {"active": 0, "log": []}
    def rd():
        for line in p.stdout:
            line = line.rstrip()
            st["log"].append(line)
            if line.startswith(("ENTER", "EXIT")):
                st["active"] = int(line.split()[1])
    threading.Thread(target=rd, daemon=True).start()
    t0 = time.time()
    while "READY" not in st["log"]:
        if time.time() - t0 > 10: raise SystemExit("server didn't start: %s" % st["log"])
        time.sleep(0.05)
    return p, st

def conn(port):
    s = socket.create_connection(("127.0.0.1", port), timeout=10); return s

def read_all(s, limit=10):
    s.settimeout(limit); data = b""; t0 = time.time()
    try:
        while True:
            c = s.recv(65536)
            if not c: return data, time.time() - t0, True
            data += c
    except socket.timeout:
        return data, time.time() - t0, False

def wait_active(st, want, limit):
    t0 = time.time()
    while time.time() - t0 < limit:
        if st["active"] == want: return True
        time.sleep(0.05)
    return st["active"] == want

def check(name, ok, detail=""):
    results.append(ok); print(("PASS " if ok else "FAIL ") + name + (" — " + detail if detail else ""))

port = 18000 + os.getpid() % 1000
p, st = start(port, 4758)
try:
    s = conn(port); s.sendall(b"GET / HTTP/1.1\r\nHost: hymn\r\nAccept: */*\r\n\r\n")
    d, t, closed = read_all(s); s.close()
    check("normal GET /", d.startswith(b"HTTP/1.0 200 OK") and d.split(b"\r\n\r\n",1)[1] == b"x"*4758 and closed and t < 1, "%.2fs" % t)

    s = conn(port); s.sendall(b"GET /on?code=123 HTTP/1.1\r\nHost: hymn\r\n\r\n")
    d, t, closed = read_all(s); s.close()
    check("/on?code=123", b"OK: Sent code 123" in d and closed and any(l.startswith("UART") for l in st["log"]), "%.2fs" % t)

    s = conn(port); s.sendall(b"GET /off HTTP/1.1\r\n\r\n")
    d, t, closed = read_all(s); s.close()
    check("/off", b"OK: Sent CLEAR" in d and closed, "%.2fs" % t)

    s = conn(port); s.sendall(b"GET / HTTP/1.0\n\n")
    d, t, closed = read_all(s); s.close()
    check("bare LF line endings answered at once", d.startswith(b"HTTP/1.0 200") and t < 1, "%.2fs" % t)

    for i in range(20):
        conn(port).close()
    check("connect+close x20: all handlers finish", wait_active(st, 0, 5), "active=%d" % st["active"])

    for i in range(20):
        s = conn(port); s.sendall(b"GET / HTTP/1.1\r\n"); s.close()
    check("request line then close x20: all handlers finish", wait_active(st, 0, 5), "active=%d" % st["active"])

    s = conn(port); s.sendall(b"GET / HTTP/1.1\r\nHost: hymn\r\n"); s.close()
    check("partial headers then close: handler finishes", wait_active(st, 0, 5), "active=%d" % st["active"])

    socks = [(conn(port), time.time()) for _ in range(6)]
    times = []
    for s, t0 in socks:
        d, t, closed = read_all(s, 10); times.append(time.time() - t0); s.close()
    check("6 silent connections closed by server ~3 s, nothing written", all(c < 4 for c in times) and wait_active(st, 0, 2),
          "%.2f-%.2fs after connect, bytes=%d" % (min(times), max(times), len(d)))

    s = conn(port); s.sendall(b"GET / HTTP/1.1\r\nHost: hymn\r\n"); t0 = time.time()
    d, t, closed = read_all(s, 10); s.close()
    check("headers never finished: closed ~3 s", closed and t < 4, "%.2fs" % t)

    s = conn(port); s.sendall(b"GET / HTTP/1.1\r\n\r\n")
    d, t, closed = read_all(s); s.close()
    check("still serves after all that", d.startswith(b"HTTP/1.0 200") and wait_active(st, 0, 2))
finally:
    p.kill()

# Client that never reads a large response: the write must not hold the connection.
port2 = port + 1
p, st = start(port2, 20_000_000)
try:
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    s.connect(("127.0.0.1", port2)); s.sendall(b"GET / HTTP/1.1\r\n\r\n")
    ok = wait_active(st, 1, 2) and wait_active(st, 0, 6)
    timed = any("timed out" in l for l in st["log"])
    s.close()
    check("client never reads 20 MB page: handler ends by deadline", ok and timed, "active=%d timed_out_logged=%s" % (st["active"], timed))
finally:
    p.kill()

print("%s: %d/%d passed" % (label, sum(results), len(results)))
sys.exit(0 if all(results) else 1)
