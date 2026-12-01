"""A simulated battery-management ECU with a UDS server. The logic is independent of CAN, so it can be tested directly."""
import os
import time


class NRC:
    """Negative response codes (ISO 14229-1)."""
    SERVICE_NOT_SUPPORTED = 0x11
    SUBFUNCTION_NOT_SUPPORTED = 0x12
    INCORRECT_LENGTH = 0x13
    CONDITIONS_NOT_CORRECT = 0x22
    REQUEST_SEQUENCE_ERROR = 0x24
    REQUEST_OUT_OF_RANGE = 0x31
    SECURITY_ACCESS_DENIED = 0x33
    INVALID_KEY = 0x35
    EXCEEDED_ATTEMPTS = 0x36
    TIME_DELAY_NOT_EXPIRED = 0x37
    SERVICE_NOT_IN_SESSION = 0x7F


DEFAULT, PROGRAMMING, EXTENDED = 0x01, 0x02, 0x03
S3_TIMEOUT_S = 5.0
KEY_MASK = 0x5A3C96E1          # demo only: real ECUs use a secret algorithm or certificates (0x29)
MAX_ATTEMPTS = 3


class Ecu:
    def __init__(self, clock=time.monotonic, seed_source=None):
        self.clock = clock
        self.seed_source = seed_source or (lambda: int.from_bytes(os.urandom(4), "big") | 1)
        self.dids = {
            0xF190: b"WEVDEMO0000000001",            # VIN (17 characters, fictional)
            0xF187: b"BMS-SIM-001",                  # spare part number
            0x0100: (3600).to_bytes(2, "big"),       # pack voltage, 0.1 V per bit -> 360.0 V
            0x0101: bytes([16]),                     # charge current limit in A (writable)
        }
        self.reset()

    # ---------- state ----------
    def reset(self):
        self.session = DEFAULT
        self.unlocked = False
        self.seed = None
        self.failed_attempts = 0
        self.locked_out = False
        self.last_request = self.clock()

    def _check_s3(self):
        """Fall back to the default session if the tester has been silent too long."""
        if self.session != DEFAULT and self.clock() - self.last_request > S3_TIMEOUT_S:
            self.session, self.unlocked, self.seed = DEFAULT, False, None

    # ---------- entry point ----------
    def handle(self, req):
        """Return the response bytes, or None if no response should be sent."""
        if not req:
            return None
        self._check_s3()
        self.last_request = self.clock()
        sid = req[0]
        handlers = {0x10: self._session, 0x11: self._reset, 0x22: self._read,
                    0x27: self._security, 0x2E: self._write, 0x3E: self._tester_present}
        if sid not in handlers:
            return self._neg(sid, NRC.SERVICE_NOT_SUPPORTED)
        return handlers[sid](req)

    @staticmethod
    def _neg(sid, nrc):
        return bytes([0x7F, sid, nrc])

    # ---------- services ----------
    def _session(self, req):
        if len(req) != 2:
            return self._neg(0x10, NRC.INCORRECT_LENGTH)
        sub = req[1] & 0x7F
        if sub not in (DEFAULT, PROGRAMMING, EXTENDED):
            return self._neg(0x10, NRC.SUBFUNCTION_NOT_SUPPORTED)
        if sub == PROGRAMMING and self.session != EXTENDED:
            return self._neg(0x10, NRC.CONDITIONS_NOT_CORRECT)      # go via extended first
        if sub != self.session:
            self.unlocked, self.seed = False, None                  # a session change re-locks
        self.session = sub
        # P2 = 50 ms, P2* = 5000 ms (sent in 10 ms units)
        return None if req[1] & 0x80 else bytes([0x50, sub, 0x00, 0x32, 0x01, 0xF4])

    def _reset(self, req):
        if len(req) != 2:
            return self._neg(0x11, NRC.INCORRECT_LENGTH)
        if req[1] & 0x7F != 0x01:
            return self._neg(0x11, NRC.SUBFUNCTION_NOT_SUPPORTED)
        self.reset()
        return None if req[1] & 0x80 else bytes([0x51, 0x01])

    def _tester_present(self, req):
        if len(req) != 2:
            return self._neg(0x3E, NRC.INCORRECT_LENGTH)
        if req[1] & 0x7F != 0x00:
            return self._neg(0x3E, NRC.SUBFUNCTION_NOT_SUPPORTED)
        return None if req[1] & 0x80 else bytes([0x7E, 0x00])      # 0x80: suppress response

    def _read(self, req):
        if len(req) != 3:
            return self._neg(0x22, NRC.INCORRECT_LENGTH)
        did = (req[1] << 8) | req[2]
        if did not in self.dids:
            return self._neg(0x22, NRC.REQUEST_OUT_OF_RANGE)
        return bytes([0x62, req[1], req[2]]) + self.dids[did]

    def _security(self, req):
        if self.session == DEFAULT:
            return self._neg(0x27, NRC.SERVICE_NOT_IN_SESSION)
        if len(req) < 2:
            return self._neg(0x27, NRC.INCORRECT_LENGTH)
        sub = req[1]
        if sub == 0x01:                                             # request seed
            if len(req) != 2:
                return self._neg(0x27, NRC.INCORRECT_LENGTH)
            if self.locked_out:
                return self._neg(0x27, NRC.TIME_DELAY_NOT_EXPIRED)
            if self.unlocked:
                return bytes([0x67, 0x01, 0, 0, 0, 0])              # zero seed: already unlocked
            self.seed = self.seed_source() & 0xFFFFFFFF
            return bytes([0x67, 0x01]) + self.seed.to_bytes(4, "big")
        if sub == 0x02:                                             # send key
            if len(req) != 6:
                return self._neg(0x27, NRC.INCORRECT_LENGTH)
            if self.seed is None:
                return self._neg(0x27, NRC.REQUEST_SEQUENCE_ERROR)  # key without asking for a seed
            key = int.from_bytes(req[2:6], "big")
            if key != (self.seed ^ KEY_MASK):
                self.failed_attempts += 1
                self.seed = None                                    # a new seed is needed every try
                if self.failed_attempts >= MAX_ATTEMPTS:
                    self.locked_out = True
                    return self._neg(0x27, NRC.EXCEEDED_ATTEMPTS)
                return self._neg(0x27, NRC.INVALID_KEY)
            self.unlocked, self.seed, self.failed_attempts = True, None, 0
            return bytes([0x67, 0x02])
        return self._neg(0x27, NRC.SUBFUNCTION_NOT_SUPPORTED)

    def _write(self, req):
        if self.session == DEFAULT:
            return self._neg(0x2E, NRC.SERVICE_NOT_IN_SESSION)
        if len(req) < 4:
            return self._neg(0x2E, NRC.INCORRECT_LENGTH)
        did = (req[1] << 8) | req[2]
        if did != 0x0101:
            return self._neg(0x2E, NRC.REQUEST_OUT_OF_RANGE)        # only one writable DID
        if len(req) != 4:
            return self._neg(0x2E, NRC.INCORRECT_LENGTH)
        if not self.unlocked:
            return self._neg(0x2E, NRC.SECURITY_ACCESS_DENIED)
        if not 1 <= req[3] <= 32:
            return self._neg(0x2E, NRC.REQUEST_OUT_OF_RANGE)        # 1..32 A allowed
        self.dids[did] = bytes([req[3]])
        return bytes([0x6E, req[1], req[2]])


def compute_key(seed: int) -> int:
    """The tester side of the demo algorithm."""
    return (seed ^ KEY_MASK) & 0xFFFFFFFF
