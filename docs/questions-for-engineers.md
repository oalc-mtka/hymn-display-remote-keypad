# Questions for the Engineers

Questions about the Hymn Display Board hardware and firmware that the Remote Keypad code depends on. Answers go into the README (wiring, protocol) or an ADR, and resolve the matching [`needs-info` issues](https://github.com/oalc-mtka/hymn-display-remote-keypad/issues?q=is%3Aopen+label%3Aneeds-info).

1. **Wiring.** *Answered by the schematic.* The Remote Keypad reads the bench on GP1 and writes to the Top Display drivers on GP4. Whether it sits in the line depends on the P2 selector, or on Rev D the Remote Access Switch. See [README, "Wiring"](../README.md#wiring).
2. **Remote Access Switch.** *Answered by the schematic and a bench test.* With the switch off, the bench line goes around the Remote Keypad, straight to the Top Display. Question 9 asks the engineers to confirm the Rev D wiring.
3. **Bench Display Timeout.** Does the bench firmware run its own 7-minute Display Timeout? (See [ADR 0002](adr/0002-remote-keypad-keeps-its-own-timeout.md).)
4. **Send key.** The Remote Keypad sends a keypad code for each digit but never sends the Send code (`0x5D`). On the schematic, though, GP4 reaches only the Top Display drivers (CONN2–CONN5), and nothing goes back out on CONN1. If that holds on Rev D, the Bottom Display never gets any keypad code, Send included. Should the Remote Keypad send keypad codes at all?
5. **Zero.** Does sending 0 (from the bench) blank the Top Display?
6. **Overlapping byte values.** Two Top Display segment bytes have the same values as keypad codes: the 7-segment "1" is `0x06`, the same as the Clear key, and "9" is `0x67`, the same as keypad "2". On the schematic, the Top Displays are the only receivers on the UART1 line, so they get the keypad codes as well as the frames. Do they ignore keypad codes? If not, every `/on` and `/off` could garble what they show.
7. **Sent twice.** Why is every Top Display frame and every blanking sequence sent twice? Is it for reliability, or does the receiver need it?
8. **Firmware source.** Where is the C firmware source for the Hymn Display Board? Can it go in the repo, or be linked from it?
9. **Rev D and the schematic.** The schematic we have ("Display WIFI Distribution Module") is an earlier revision than the SD700 Rev D boards. On Rev D:
   - Is the Remote Access Switch wired like P2, with its three wires on bench data, the driver inputs and GP4?
   - Does R108 ("Populate Only With No PICO") join bench data to the driver inputs?
   - Does the switch also touch RUN or the Remote Keypad's power? The [installer's guide](installers-guide.md) and [song leader guide](song-leader-guide.md) say to turn it off and on to restart the Remote Keypad. If it only reroutes the data line, that does nothing, and the guides (and the Remote Access Switch entry in `CONTEXT.md`) need changing.
   - What are the hand-added parts for? These are the jumper to RUN/RESET, the wire on Pico pin 39 (VSYS), the red wire on the bottom, and the diode fitted in place of the PL1 fuse.
10. **Bit 7 of the Top Display frame.** Every output jack gets the same bytes, so the wiring can't pick a display. What does bit 7 do? For example, does each Top Display take only the three bytes with its own bit 7 value?
11. **GP26–GP28 pull-ups.** On the schematic, R108–R110 pull GP26–GP28 up to VSYS (about 4.7 V) through 10 kΩ. We believe the RP2350's ADC pins aren't 5 V-tolerant. Are these resistors fitted on Rev D, and do the P3–P5 inputs still exist?
12. **Design files.** Can the schematic, and a Rev D schematic or PCB layout if one exists, go in the repo?
13. **Boot delay.** `main()` sleeps 3 s at boot to "stabilise rails" before anything else runs, so the bench pass-through starts late on every power-up. Is that delay needed? If not, [#5](https://github.com/oalc-mtka/hymn-display-remote-keypad/issues/5) removes it. If it is, the pass-through should start before it.
14. **Sensing the Remote Access Switch.** Could the Remote Keypad read the switch position, for example on a spare GPIO? With the switch off, the phone page still reports success while the Top Display doesn't change. Knowing the position would let the page say so ([#9](https://github.com/oalc-mtka/hymn-display-remote-keypad/issues/9)).
15. **Two boards on one network.** Does any Locality have two Hymn Display Boards on the same network? Every Remote Keypad answers as `hymn.local`, so two would clash and each would need its own name.

## Network scenarios to check

The engineers asked the code review to cover these two cases.

- **The network comes up after the Remote Keypad starts.** It doesn't recover today. `nic.ifconfig('dhcp')` raises `OSError` after about 10 s, nothing catches it, and the program stops. With the switch on, the bench then can't reach the Top Display either. [#1](https://github.com/oalc-mtka/hymn-display-remote-keypad/issues/1) fixes this, and its done-when list includes this case.
- **The network drops and comes back while it's running.** No code watches the link, so recovery is left to the W6100 driver and lwIP's DHCP client. This is untested. Test two cases: a short unplug, and an unplug longer than the router's DHCP lease. After each, check that the web page loads and the bench still reaches the Top Display.
