import _thread
import machine
import network
import time
import uasyncio as asyncio

import protocol

# W6100 Default Hardware Pins on EVB Pico2
SPI_NUM = 0
PIN_MISO = 16
PIN_CS = 17
PIN_SCK = 18
PIN_MOSI = 19
PIN_RST = 20

def create_nic():
    """Sets up SPI and the W6100 driver. Does not touch the network yet."""
    spi = machine.SPI(
        SPI_NUM,
        baudrate=20000000,
        polarity=0,
        phase=0,
        sck=machine.Pin(PIN_SCK),
        mosi=machine.Pin(PIN_MOSI),
        miso=machine.Pin(PIN_MISO)
    )

    # Initialize LAN (Wiznet W6100) interface driver
    nic = network.WIZNET6K(spi, machine.Pin(PIN_CS), machine.Pin(PIN_RST))  # type: ignore

    # Tell the network driver and your router that this device is named 'hymn'
    try:
        network.hostname("hymn")
        nic.config(hostname="hymn")
    except:
        pass

    nic.active(True)
    return nic

async def connect_ethernet(nic):
    """Waits for an IP address from DHCP. Waits forever if no cable is plugged in.

    The driver's DHCP call may block for seconds and raise when nothing
    answers. That stalls this asyncio loop, but not the UART relay, which
    runs on the other core.
    """
    print("Connecting to network...")
    while True:
        try:
            nic.ifconfig('dhcp')
        except Exception as e:
            print(f"DHCP failed: {e}. Retrying in 5 s...")
            await asyncio.sleep(5)
            continue
        for _ in range(30):
            if nic.isconnected() or nic.ifconfig()[0] != '0.0.0.0':
                print("Connected! IP Address:", nic.ifconfig()[0])
                return
            await asyncio.sleep(1)
        # No address after 30 s: ask DHCP again (e.g. the cable was plugged in late).

# ========================================================
# HYMN DISPLAY WEB APP (ported from main_wifi.py)
# ========================================================

# --- UART Configuration ---
# UART0 for receiving from an external source (e.g., a physical keypad)
# RX=GPIO1 (Pin 2). Inverting RX to match the physical controller's inverted TX.
uart0 = machine.UART(0, baudrate=9600, rx=machine.Pin(1), invert=machine.UART.INV_RX)

# The C code specifies inverted UART logic.
# UART1: TX=GPIO4 (Pin 6), RX=GPIO5 (Pin 7)
# We will only use the TX pin.
uart1 = machine.UART(1, baudrate=9600, tx=machine.Pin(4), rx=machine.Pin(5), invert=machine.UART.INV_TX | machine.UART.INV_RX)

# UART1 is written from both cores (relay on core 1, web app on core 0).
# The lock keeps one write's bytes together, so a frame is never interleaved.
uart1_lock = _thread.allocate_lock()

def uart1_write(data):
    with uart1_lock:
        uart1.write(data)

def send_keypad(codes):
    """Sends keypad codes over UART1 one byte at a time, 50 ms apart."""
    for code in codes:
        uart1_write(bytes([code]))
        time.sleep_ms(50) # Synchronous sleep is fine for this specific action

def clear_top():
    print("Sending clearTop() sequence...")
    uart1_write(protocol.CLEAR_TOP)


# --- Global State ---
try:
    with open("index.html", "r") as f:
        HTML_CONTENT = f.read()
except OSError as e:
    print(f"Fatal Error: Cannot open index.html. {e}")
    HTML_CONTENT = "<html><body><h1>Error</h1><p>Could not load index.html</p></body></html>"

SEVEN_MINUTES_MS = 7 * 60 * 1000
timer_active = False
timer_task = None

async def manage_seven_minute_timer():
    """An asyncio task that waits 7 minutes and then clears the display."""
    global timer_active
    await asyncio.sleep_ms(SEVEN_MINUTES_MS)
    print("7-minute timer expired. Clearing top display.")
    clear_top()
    timer_active = False

def uart_relay_loop():
    """Relays UART0 to UART1 forever. Runs on core 1 via _thread.

    It runs on its own core so nothing on core 0 (blocking network calls,
    DHCP, web requests) can delay or drop relayed bytes. No print() per byte:
    it is slow and adds lag.
    """
    buf = bytearray(64)
    mv = memoryview(buf)
    while True:
        n = uart0.any()
        if n:
            n = uart0.readinto(buf, min(n, len(buf)))
            if n:
                uart1_write(mv[:n])
        else:
            time.sleep_ms(1)

# Deadline for a whole web request: reading it, acting on it and writing the
# response. A phone on the LAN sends its request in milliseconds. Without a
# deadline, a client that goes silent holds one of lwIP's 5 TCP connections
# forever, and once all 5 are held the page stops loading (#2).
REQUEST_DEADLINE_S = 3

async def handle_web_request(reader, writer):
    """Handles a single incoming web request, then closes the connection."""
    try:
        await asyncio.wait_for(serve_web_request(reader, writer), REQUEST_DEADLINE_S)
    except asyncio.TimeoutError:
        # Must come before `except Exception`: MicroPython's TimeoutError is an
        # Exception subclass. Log only: the deadline can pass after the display
        # was updated and the response written, so don't write anything more.
        print("Web request timed out. Closing connection.")
    except Exception as e:
        print(f"Error handling web request: {e}")
    finally:
        await writer.aclose()

async def serve_web_request(reader, writer):
    """Reads one request and responds to it. Runs under REQUEST_DEADLINE_S.

    Don't add a bare `except:` here: it would swallow the cancellation that
    enforces the deadline.
    """
    global timer_active, timer_task

    request_line = await reader.readline()
    if not request_line:
        return  # The client closed without sending a request.

    # Read and discard headers. readline() returns b"" once the client has
    # closed, so stop on that too, or this loops forever (#2).
    while True:
        line = await reader.readline()
        if not line:
            return
        if line in (b"\r\n", b"\n"):
            break

    request_str = request_line.decode('utf-8')
    addr = writer.get_extra_info('peername')
    print(f"Client connected from {addr}, request: {request_str.strip()}")

    writer.write('HTTP/1.0 200 OK\r\nContent-Type: text/html\r\n\r\n')

    if "GET / " in request_str:
        await writer.awrite(HTML_CONTENT)

    elif "GET /on?code=" in request_str:
        try:
            song_number = protocol.parse_song_number(request_str.split('code=')[1].split(' ')[0])
        except ValueError:
            await writer.awrite("Error: Song Number must be 1 to 999.")
        else:
            if timer_active and timer_task:
                print("New code entered while timer was active. Clearing top display first.")
                timer_task.cancel()
                clear_top()

            print(f"Sending '{song_number}' to both displays...")
            send_keypad(protocol.keypad_bytes(song_number))
            uart1_write(protocol.top_frame(song_number))

            print("Starting 7-minute timer.")
            timer_active = True
            timer_task = asyncio.create_task(manage_seven_minute_timer())

            await writer.awrite(f"OK: Sent code {song_number} to display.")

    elif "GET /off" in request_str:
        print("Received OFF command. Stopping timer and clearing display.")
        if timer_active and timer_task:
            timer_task.cancel()
            clear_top()

        timer_active = False
        send_keypad(protocol.KEYPAD_CLEAR)
        await writer.awrite("OK: Sent CLEAR command.")

    else:
        writer.write('HTTP/1.0 404 Not Found\r\n\r\n')
        await writer.awrite("Not Found")

async def start_network():
    """Brings up Ethernet, then the web server. Retries until it succeeds."""
    # CRITICAL DELAY: Gives power rails, router ports, and hardware time to stabilize on dead standalone boots
    print("Standalone engine booting... Stabilizing rails...")
    await asyncio.sleep(3)

    while True:
        try:
            nic = create_nic()
            break
        except Exception as e:
            print(f"Ethernet setup failed: {e}. Retrying in 5 s...")
            await asyncio.sleep(5)

    await connect_ethernet(nic)

    print("Starting web server...")
    await asyncio.start_server(handle_web_request, '0.0.0.0', 80)

    print("\n🚀 Web Server Active!")
    print("👉 Control Dashboard URL: http://hymn/")

async def main():
    """Main asynchronous function to set up and run all tasks."""
    asyncio.create_task(start_network())

    # Keep the main task running forever
    while True:
        await asyncio.sleep(10)

# ========================================================
# RUN APPLICATION LAUNCH ENGINE
# ========================================================
# Start the UART relay first, on core 1: it must not depend on the network.
_thread.start_new_thread(uart_relay_loop, ())
print("UART relay started on core 1.")

try:
    asyncio.run(main())
except KeyboardInterrupt:
    print("Program stopped.")
