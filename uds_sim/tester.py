"""A diagnostic tester client: sends UDS requests over ISO-TP and checks the responses."""
from .ecu import compute_key


class NegativeResponse(Exception):
    def __init__(self, sid, nrc):
        super().__init__(f"service 0x{sid:02X} rejected with NRC 0x{nrc:02X}")
        self.sid, self.nrc = sid, nrc


class Tester:
    def __init__(self, link, timeout=1.0):
        self.link, self.timeout = link, timeout

    def request(self, req):
        self.link.send(req)
        while True:
            resp = self.link.recv(self.timeout)
            if resp is None:
                raise TimeoutError(f"no response to 0x{req[0]:02X}")
            if resp[0] == 0x7F and len(resp) >= 3 and resp[2] == 0x78:
                continue                                        # response pending: keep waiting
            if resp[0] == 0x7F:
                raise NegativeResponse(resp[1], resp[2])
            if resp[0] != req[0] + 0x40:
                raise ValueError(f"unexpected response {resp.hex()}")
            return resp

    def session(self, sub):
        return self.request(bytes([0x10, sub]))

    def read_did(self, did):
        return self.request(bytes([0x22, did >> 8, did & 0xFF]))[3:]

    def write_did(self, did, value: bytes):
        return self.request(bytes([0x2E, did >> 8, did & 0xFF]) + value)

    def unlock(self):
        seed = int.from_bytes(self.request(bytes([0x27, 0x01]))[2:6], "big")
        if seed == 0:
            return                                              # already unlocked
        self.request(bytes([0x27, 0x02]) + compute_key(seed).to_bytes(4, "big"))
