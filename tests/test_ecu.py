"""Service logic tests: call the ECU directly, no CAN needed."""
import unittest
from uds_sim.ecu import Ecu, NRC, compute_key, S3_TIMEOUT_S


class FakeClock:
    def __init__(self): self.t = 0.0
    def __call__(self): return self.t


SEED = 0x12345678


def neg(sid, nrc):
    return bytes([0x7F, sid, nrc])


class TestEcu(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.ecu = Ecu(clock=self.clock, seed_source=lambda: SEED)

    def h(self, *req):
        return self.ecu.handle(bytes(req))

    def unlock(self):
        self.h(0x10, 0x03)
        self.h(0x27, 0x01)
        return self.h(0x27, 0x02, *compute_key(SEED).to_bytes(4, "big"))

    # sessions
    def test_extended_session_response_has_timing(self):
        self.assertEqual(self.h(0x10, 0x03), bytes([0x50, 0x03, 0x00, 0x32, 0x01, 0xF4]))

    def test_programming_needs_extended_first(self):
        self.assertEqual(self.h(0x10, 0x02), neg(0x10, NRC.CONDITIONS_NOT_CORRECT))
        self.h(0x10, 0x03)
        self.assertEqual(self.h(0x10, 0x02)[:2], bytes([0x50, 0x02]))

    def test_unknown_session_and_bad_length(self):
        self.assertEqual(self.h(0x10, 0x05), neg(0x10, NRC.SUBFUNCTION_NOT_SUPPORTED))
        self.assertEqual(self.h(0x10), neg(0x10, NRC.INCORRECT_LENGTH))

    def test_s3_timeout_returns_to_default(self):
        self.unlock()
        self.clock.t += S3_TIMEOUT_S + 0.1
        self.assertEqual(self.h(0x2E, 0x01, 0x01, 20), neg(0x2E, NRC.SERVICE_NOT_IN_SESSION))

    def test_tester_present_keeps_session_alive(self):
        self.unlock()
        for _ in range(3):
            self.clock.t += S3_TIMEOUT_S - 1
            self.assertEqual(self.h(0x3E, 0x00), bytes([0x7E, 0x00]))
        self.assertEqual(self.h(0x2E, 0x01, 0x01, 20), bytes([0x6E, 0x01, 0x01]))

    def test_suppress_positive_response(self):
        self.assertIsNone(self.h(0x3E, 0x80))

    # read
    def test_read_vin(self):
        self.assertEqual(self.h(0x22, 0xF1, 0x90), b"\x62\xF1\x90WEVDEMO0000000001")

    def test_read_unknown_did(self):
        self.assertEqual(self.h(0x22, 0x12, 0x34), neg(0x22, NRC.REQUEST_OUT_OF_RANGE))

    def test_unknown_service(self):
        self.assertEqual(self.h(0x85, 0x02), neg(0x85, NRC.SERVICE_NOT_SUPPORTED))

    # security access
    def test_security_not_in_default_session(self):
        self.assertEqual(self.h(0x27, 0x01), neg(0x27, NRC.SERVICE_NOT_IN_SESSION))

    def test_seed_and_key(self):
        self.h(0x10, 0x03)
        self.assertEqual(self.h(0x27, 0x01), bytes([0x67, 0x01]) + SEED.to_bytes(4, "big"))
        self.assertEqual(self.h(0x27, 0x02, *compute_key(SEED).to_bytes(4, "big")), bytes([0x67, 0x02]))
        self.assertEqual(self.h(0x27, 0x01), bytes([0x67, 0x01, 0, 0, 0, 0]))   # zero seed when unlocked

    def test_key_without_seed(self):
        self.h(0x10, 0x03)
        self.assertEqual(self.h(0x27, 0x02, 0, 0, 0, 0), neg(0x27, NRC.REQUEST_SEQUENCE_ERROR))

    def test_three_wrong_keys_lock_out(self):
        self.h(0x10, 0x03)
        for expected in (NRC.INVALID_KEY, NRC.INVALID_KEY, NRC.EXCEEDED_ATTEMPTS):
            self.h(0x27, 0x01)
            self.assertEqual(self.h(0x27, 0x02, 1, 2, 3, 4), neg(0x27, expected))
        self.assertEqual(self.h(0x27, 0x01), neg(0x27, NRC.TIME_DELAY_NOT_EXPIRED))

    # write
    def test_write_rules(self):
        self.assertEqual(self.h(0x2E, 0x01, 0x01, 20), neg(0x2E, NRC.SERVICE_NOT_IN_SESSION))
        self.h(0x10, 0x03)
        self.assertEqual(self.h(0x2E, 0x01, 0x01, 20), neg(0x2E, NRC.SECURITY_ACCESS_DENIED))
        self.h(0x27, 0x01)
        self.h(0x27, 0x02, *compute_key(SEED).to_bytes(4, "big"))
        self.assertEqual(self.h(0x2E, 0x01, 0x01, 50), neg(0x2E, NRC.REQUEST_OUT_OF_RANGE))
        self.assertEqual(self.h(0x2E, 0xF1, 0x90, 1), neg(0x2E, NRC.REQUEST_OUT_OF_RANGE))
        self.assertEqual(self.h(0x2E, 0x01, 0x01, 20), bytes([0x6E, 0x01, 0x01]))
        self.assertEqual(self.h(0x22, 0x01, 0x01), bytes([0x62, 0x01, 0x01, 20]))

    def test_session_change_relocks(self):
        self.unlock()
        self.h(0x10, 0x01)
        self.h(0x10, 0x03)
        self.assertEqual(self.h(0x2E, 0x01, 0x01, 20), neg(0x2E, NRC.SECURITY_ACCESS_DENIED))

    def test_reset_clears_state(self):
        self.unlock()
        self.assertEqual(self.h(0x11, 0x01), bytes([0x51, 0x01]))
        self.assertEqual(self.h(0x2E, 0x01, 0x01, 20), neg(0x2E, NRC.SERVICE_NOT_IN_SESSION))


if __name__ == "__main__":
    unittest.main()
