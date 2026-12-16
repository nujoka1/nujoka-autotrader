import unittest
import lzma
from datetime import datetime,timedelta,timezone
from decimal import Decimal as D
from autotrader.history import decode_hour,minute_samples,RECORD,csv_bytes
from autotrader.paper import Quote

H=datetime(2024,1,15,12,tzinfo=timezone.utc)
def blob(*rows):
    return lzma.compress(b"".join(RECORD.pack(ms,ask,bid,1.,1.) for ms,ask,bid in rows))

class HistoryTests(unittest.TestCase):
    def test_scale_and_time(self):
        q=list(decode_hour(blob((123,110002,110000)),H))[0]
        self.assertEqual(q.bid,D("1.1"))
        self.assertEqual(q.ask,D("1.10002"))
        self.assertEqual(q.time,H+timedelta(milliseconds=123))
    def test_reverse(self):
        with self.assertRaises(ValueError):
            list(decode_hour(blob((2,110002,110000),(1,110002,110000)),H))
    def test_wrong_offset(self):
        with self.assertRaises(ValueError):
            list(decode_hour(blob((3600000,110002,110000)),H))
    def test_trailing_bytes(self):
        with self.assertRaises(ValueError):
            list(decode_hour(blob((0,110002,110000))+b"junk",H))
    def test_crossed(self):
        with self.assertRaises(ValueError):
            list(decode_hour(blob((0,110000,110002)),H))
    def test_sample(self):
        q=list(decode_hour(blob((0,110002,110000),(10,110003,110001),(60000,110004,110002)),H))
        self.assertEqual(list(minute_samples(q)),[q[1],q[2]])
    def test_gap(self):
        q=list(decode_hour(blob((0,110002,110000),(120000,110004,110002)),H))
        with self.assertRaises(ValueError):
            list(minute_samples(q))
    def test_csv(self):
        self.assertTrue(csv_bytes([Quote(H,D("1"),D("1.01"))]).startswith(b"timestamp,bid,ask\n"))
