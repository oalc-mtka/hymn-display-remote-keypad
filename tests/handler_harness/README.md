# Web request handler harness

An interim test for the web request handler in `src/main.py`, until [#18](https://github.com/oalc-mtka/hymn-display-remote-keypad/issues/18) makes the handler importable. It checks the [#2](https://github.com/oalc-mtka/hymn-display-remote-keypad/issues/2) bug: connections that end early or go silent must not leave the handler stuck.

Not run in CI yet. That is part of #18.

## What it does

- `server.py` cuts the handler out of `main.py` as text, because `main.py` imports `machine` and `network` and can't run on a laptop. It runs that code with stand-ins for the UART, `send_keypad`, `clear_top` and the 7-minute timer, which only print. It serves on a real asyncio server at `127.0.0.1` and prints `ENTER n` / `EXIT n` as requests start and finish.
- `drive.py` starts `server.py` in a separate process on the runtime you name, connects real client sockets, and prints PASS/FAIL for each check. The server is a separate process because on CPython the old bug freezes the whole server. Exits non-zero if any check fails.

Checks: normal `/`, `/on?code=123` and `/off`; bare `\n` line endings; connect-and-close ×20; request line then close ×20; headers cut short; 6 silent connections closed within about 3 s with nothing written; headers never finished; still serves afterwards; a client that never reads a 20 MB reply.

## Running it

From the repo root, with MicroPython's Unix port (the release the firmware is built on) and CPython:

```bash
python3 tests/handler_harness/drive.py micropython
python3 tests/handler_harness/drive.py python3
```

Add a path to test another copy of `main.py`, for example the version before a fix:

```bash
git show <commit>:src/main.py > /tmp/old_main.py
python3 tests/handler_harness/drive.py micropython /tmp/old_main.py
```

Before the #2 fix, expect 8 of the 11 checks to fail (measured on MicroPython). With it, all pass. A run with the fix takes about 12 s; without it, about 2 minutes, because the checks wait out their timeouts.

## Limits

- **Fragile.** It finds the handler by looking for fixed text in `main.py`. Renaming the `REQUEST_DEADLINE_S` comment, `handle_web_request` or `async def main` breaks it.
- **Not the board's network stack.** The Unix port and CPython use the laptop's TCP stack, so the tests never hit lwIP's limit of 5 connections. They show that handlers finish and connections close, not that the board recovers. The bench tests in #2 cover that.
- **Stand-ins, not hardware.** No real UART timing; `send_keypad`'s 50 ms sleeps are skipped.
- **CPython adapter.** CPython's stream writer has no `awrite`/`aclose`, so `server.py` wraps it. Its `aclose` closes without waiting for the buffer to empty, like MicroPython's.
- **Run it on its own.** It uses fixed local ports based on the process ID, so two runs at once could clash.
