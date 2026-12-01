"""Runs the simulated ECU on a CAN bus in a background thread."""
import threading
import can
from .ecu import Ecu
from .isotp import IsoTpLink, IsoTpError

ECU_RX_ID, ECU_TX_ID = 0x7E0, 0x7E8      # physical request / response IDs


class EcuServer(threading.Thread):
    def __init__(self, channel="uds-sim", ecu=None, interface="virtual"):
        super().__init__(daemon=True)
        self.ecu = ecu or Ecu()
        self.bus = can.Bus(interface=interface, channel=channel)
        self.link = IsoTpLink(self.bus, tx_id=ECU_TX_ID, rx_id=ECU_RX_ID)
        self._stop_event = threading.Event()

    def run(self):
        while not self._stop_event.is_set():
            try:
                req = self.link.recv(timeout=0.05)
                if req:
                    resp = self.ecu.handle(req)
                    if resp:
                        self.link.send(resp)
            except IsoTpError:
                continue                               # drop a broken transfer, keep serving

    def stop(self):
        self._stop_event.set()
        self.join(timeout=1.0)
        self.bus.shutdown()
