"""Full path: tester -> ISO-TP -> virtual CAN bus -> ECU and back."""
import itertools
import unittest
import can
from uds_sim.server import EcuServer, ECU_RX_ID, ECU_TX_ID
from uds_sim.isotp import IsoTpLink
from uds_sim.tester import Tester, NegativeResponse
from uds_sim.ecu import NRC

_ids = itertools.count()


class TestEndToEnd(unittest.TestCase):
    def setUp(self):
        ch = f"uds-test-{next(_ids)}"                     # fresh virtual bus per test
        self.server = EcuServer(channel=ch)
        self.server.start()
        self.bus = can.Bus(interface="virtual", channel=ch)
        self.t = Tester(IsoTpLink(self.bus, tx_id=ECU_RX_ID, rx_id=ECU_TX_ID))

    def tearDown(self):
        self.bus.shutdown()
        self.server.stop()

    def test_read_vin_multi_frame(self):
        self.assertEqual(self.t.read_did(0xF190), b"WEVDEMO0000000001")   # 20-byte response

    def test_full_write_flow(self):
        self.t.session(0x03)
        self.t.unlock()
        self.t.write_did(0x0101, bytes([24]))
        self.assertEqual(self.t.read_did(0x0101), bytes([24]))

    def test_negative_response_reaches_tester(self):
        with self.assertRaises(NegativeResponse) as ctx:
            self.t.write_did(0x0101, bytes([20]))
        self.assertEqual(ctx.exception.nrc, NRC.SERVICE_NOT_IN_SESSION)

    def test_long_request_multi_frame(self):
        # a 10-byte write request is sent as first frame + consecutive frame; ECU rejects the length
        self.t.session(0x03)
        self.t.unlock()
        with self.assertRaises(NegativeResponse) as ctx:
            self.t.request(bytes([0x2E, 0x01, 0x01]) + bytes(7))
        self.assertEqual(ctx.exception.nrc, NRC.INCORRECT_LENGTH)


if __name__ == "__main__":
    unittest.main()
