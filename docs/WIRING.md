# Wiring (Arduino Uno, 12 LEDs)

Firmware drives one traffic head per approach (N, S, E, W), each with red, amber, green LED.
**Use LEDs. Do not connect mains lamps or unprotected relays directly to the Uno.** This is an academic prototype.

| Approach | Red | Amber | Green |
|----------|-----|-------|-------|
| North    | D2  | D3    | D4    |
| South    | D5  | D6    | D7    |
| East     | D8  | D9    | D10   |
| West     | D11 | D12   | A0    |

Status LED: on-board D13 (fast blink = SAFE, steady = RUN, double flash = ESTOP).

Each LED: pin → 220–330 Ω resistor → LED anode, cathode → GND (common ground rail).
For active-low wiring (anode to +5 V, pin sinks current) set `#define TM_ACTIVE_HIGH 0` at the top of
`firmware/TrafficMindFirmware/TrafficMindFirmware.ino` and re-flash.

Notes
- Keep each pin below 20 mA (the Uno's total budget is 200 mA; 12 LEDs, one lit per head at a time, fits).
- D0/D1 are the USB serial pins and are deliberately unused for lamps.
- If you drive real lamps, use an opto-isolated relay board with a separately powered, fused lamp circuit and
  add an independent hardware conflict monitor (e.g. a conflict-monitor unit). The firmware interlock is
  software; it does not replace certified hardware.
- On reset or power-up the board boots into SAFE mode with all heads red and waits for commands; the first valid `SET` moves it to RUN. Pins float for roughly a second during bootloader start-up, so never rely on lamp state during flashing.

Bring-up checklist
1. Flash with `scripts/upload_firmware.sh` (or `.ps1`), with nothing but LEDs attached.
2. Dashboard → Hardware setup → choose the serial port → Connect. The device status must show the firmware version and protocol TM1.
3. Run the connection checks (ping round-trip, heartbeat). Unplug USB: heads must show amber then all red (fail-safe) after the ~3 s watchdog.
4. Send a conflicting request from Signal control (manual): the device must refuse it (NAK) and enter fail-safe.
