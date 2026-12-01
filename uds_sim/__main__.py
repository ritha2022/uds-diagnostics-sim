"""Demo: python -m uds_sim  -- a tester runs a short diagnostic session against the simulated ECU."""
import can
from .server import EcuServer, ECU_RX_ID, ECU_TX_ID
from .isotp import IsoTpLink
from .tester import Tester, NegativeResponse

NAMES = {0x11: "serviceNotSupported", 0x13: "incorrectMessageLength", 0x22: "conditionsNotCorrect",
         0x31: "requestOutOfRange", 0x33: "securityAccessDenied", 0x35: "invalidKey",
         0x36: "exceededNumberOfAttempts", 0x7F: "serviceNotSupportedInActiveSession"}


def step(title, fn):
    try:
        result = fn()
        print(f"  OK   {title}" + (f": {result}" if result is not None else ""))
    except NegativeResponse as e:
        print(f"  NRC  {title}: 0x{e.nrc:02X} {NAMES.get(e.nrc, '')}")


def main():
    server = EcuServer(channel="uds-demo")
    server.start()
    bus = can.Bus(interface="virtual", channel="uds-demo")
    t = Tester(IsoTpLink(bus, tx_id=ECU_RX_ID, rx_id=ECU_TX_ID))
    print("Tester 0x7E0  <->  simulated BMS ECU 0x7E8 on a virtual CAN bus\n")
    step("Read VIN (0x22 F190, multi-frame)", lambda: t.read_did(0xF190).decode())
    step("Read pack voltage (0x22 0100)", lambda: f"{int.from_bytes(t.read_did(0x0100), 'big') / 10:.1f} V")
    step("Write charge limit in default session", lambda: t.write_did(0x0101, bytes([20])))
    step("Enter extended session (0x10 03)", lambda: t.session(0x03).hex(" "))
    step("Write charge limit while locked", lambda: t.write_did(0x0101, bytes([20])))
    step("Security access, seed and key (0x27)", t.unlock)
    step("Write charge limit 20 A (0x2E 0101)", lambda: t.write_did(0x0101, bytes([20])) and None)
    step("Read it back", lambda: f"{t.read_did(0x0101)[0]} A")
    step("Write an out-of-range value (50 A)", lambda: t.write_did(0x0101, bytes([50])))
    step("Unsupported service (0x85)", lambda: t.request(bytes([0x85, 0x02])))
    step("ECU reset (0x11 01)", lambda: t.request(bytes([0x11, 0x01])).hex(" "))
    bus.shutdown()
    server.stop()


if __name__ == "__main__":
    main()
