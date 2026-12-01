# uds-diagnostics-sim

![tests](https://github.com/ritha2022/uds-diagnostics-sim/actions/workflows/ci.yml/badge.svg)

A simulated **battery-management ECU** and a **diagnostic tester** that talk real **UDS (ISO 14229)** over **ISO-TP** on a virtual CAN bus. Everything runs on a laptop, so diagnostics behaviour can be developed and tested without hardware.

## The problem

Workshops, end-of-line testers and engineers use **UDS** to read data from ECUs, change settings and flash software. Every request must follow strict rules: the right **session**, **security access** before anything dangerous, correct **negative response codes** when something is wrong, and **timeouts** that drop the ECU back to a safe state. Getting these rules wrong means a tester that can't talk to the ECU, or an ECU that lets anyone change it.

## Demo

```
python -m uds_sim
```

```
Tester 0x7E0  <->  simulated BMS ECU 0x7E8 on a virtual CAN bus

  OK   Read VIN (0x22 F190, multi-frame): WEVDEMO0000000001
  OK   Read pack voltage (0x22 0100): 360.0 V
  NRC  Write charge limit in default session: 0x7F serviceNotSupportedInActiveSession
  OK   Enter extended session (0x10 03): 50 03 00 32 01 f4
  NRC  Write charge limit while locked: 0x33 securityAccessDenied
  OK   Security access, seed and key (0x27)
  OK   Write charge limit 20 A (0x2E 0101)
  OK   Read it back: 20 A
  NRC  Write an out-of-range value (50 A): 0x31 requestOutOfRange
  NRC  Unsupported service (0x85): 0x11 serviceNotSupported
  OK   ECU reset (0x11 01): 51 01
```

## What the ECU supports

| Service | ID | Behaviour |
|---|---|---|
| Diagnostic session control | 0x10 | Default (01), programming (02, only from extended), extended (03); returns P2 = 50 ms and P2* = 5000 ms |
| ECU reset | 0x11 | Hard reset (01): back to default session, locked |
| Read data by identifier | 0x22 | VIN `F190`, part number `F187`, pack voltage `0100`, charge limit `0101` |
| Security access | 0x27 | Seed (01) and key (02); extended session only; 3 wrong keys lock it out |
| Write data by identifier | 0x2E | Charge limit `0101` only, 1–32 A; needs extended session **and** unlocked security |
| Tester present | 0x3E | Keeps the session alive; sub-function 0x80 suppresses the response |

**Session timeout (S3):** after 5 seconds without a request, the ECU returns to the default session and locks itself again.

**Negative responses** follow ISO 14229: `0x11` service not supported, `0x12` sub-function not supported, `0x13` wrong length, `0x22` conditions not correct, `0x24` request sequence error, `0x31` request out of range, `0x33` security access denied, `0x35` invalid key, `0x36` exceeded attempts, `0x37` time delay not expired, `0x7F` service not supported in active session.

## How it's built

```
Tester ──▶ ISO-TP ──▶ virtual CAN bus (python-can) ──▶ ISO-TP ──▶ ECU
 0x7E0                                                          0x7E8
```

- **`ecu.py`:** the UDS server logic. It knows nothing about CAN, so every rule can be tested directly and quickly.
- **`isotp.py`:** single, first, consecutive and flow-control frames, so the 17-character VIN (a 20-byte response) travels as multiple CAN frames.
- **`tester.py`:** the client; it raises a clear `NegativeResponse` for any NRC and waits through "response pending" (0x78).
- **`server.py`:** runs the ECU on the bus in a background thread.

Because it uses python-can, the same code can run on a real bus by changing the interface, for example `can.Bus(interface="socketcan", channel="can0")`.

## Tests

`python -m unittest discover -s tests -v` runs 20 tests, also automatically on every push:
- **ECU logic (16):** session rules, S3 timeout, tester present, suppressed responses, DIDs, seed and key, lock-out after three wrong keys, write permissions and ranges, re-locking on session change and reset
- **End to end (4):** a multi-frame VIN read over the virtual bus, the full unlock-and-write flow, negative responses reaching the tester, and a multi-frame request

## Note on security

The seed-to-key algorithm here is a **simple demo** (XOR with a constant) so the flow is easy to follow. It is not secure. Production ECUs keep a secret algorithm in protected memory or, better, use **0x29 authentication** with certificates.

## Run it yourself

```
pip install -r requirements.txt
python -m uds_sim
python -m unittest discover -s tests -v
```

## Author

Haritha A Sivanantham · [Portfolio](https://ritha2022.github.io) · [GitHub](https://github.com/ritha2022)
