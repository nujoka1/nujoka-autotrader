import unittest
from dataclasses import replace
from autotrader.supervisor_health import Clock, Heartbeat, assess

BOOT="12345678-1234-1234-1234-123456789abc"
BASE=1700000000000

class SupervisorHealthTests(unittest.TestCase):
    def setUp(self):
        self.clock=Clock(BOOT,200000,BASE)
        self.beat=Heartbeat(self.clock,1,200000,BASE)

    def now(self, delta):
        return Clock(BOOT,200000+delta,BASE+delta)

    def test_quote_boundary(self):
        self.assertTrue(assess(self.now(3000),self.beat).healthy)
        self.assertIn("quote_stale_or_future",assess(self.now(3001),self.beat).reasons)

    def test_heartbeat_boundary(self):
        self.assertNotIn("heartbeat_timeout",assess(self.now(4999),self.beat).reasons)
        self.assertIn("heartbeat_timeout",assess(self.now(5000),self.beat).reasons)

    def test_feed_boundaries(self):
        for age in (29999,30000,119999,120000):
            with self.subTest(age=age):
                beat=replace(self.beat,feed_progress_ms=200000-age)
                health=assess(self.clock,beat)
                self.assertEqual("feed_inactive" in health.reasons,age>=30000)
                self.assertEqual(health.reconciliation_required,age>=120000)

    def test_clock_discontinuity(self):
        for skew in (1000,1001):
            now=Clock(BOOT,200000,BASE+skew)
            self.assertEqual("clock_discontinuity" in assess(now,self.beat).reasons,skew>1000)

    def test_future_and_rollback(self):
        self.assertIn("clock_rollback_or_future",assess(self.now(-1),self.beat).reasons)
        self.assertIn("quote_stale_or_future",assess(self.clock,replace(self.beat,quote_utc_ms=BASE+1)).reasons)

    def test_boot_mismatch(self):
        now=replace(self.clock,boot="22345678-1234-1234-1234-123456789abc")
        self.assertEqual(assess(now,self.beat).reasons,("boot_mismatch",))

    def test_sequence_regression(self):
        self.assertIn("heartbeat_regression",assess(self.clock,self.beat,self.beat).reasons)
        self.assertTrue(assess(self.clock,replace(self.beat,sequence=2),self.beat).healthy)

    def test_invalid_contracts(self):
        for value in (True,-1,2**63,1.5):
            with self.subTest(value=value),self.assertRaises(ValueError):
                replace(self.beat,sequence=value)
        with self.assertRaises(ValueError):
            replace(self.beat,feed_progress_ms=200001)

    def test_missing_and_authorization(self):
        for beat in (None,{},self.beat):
            result=assess(self.clock,beat)
            self.assertFalse(result.trading_authorized)
            self.assertEqual(result.healthy,beat is self.beat)

    def test_future_at_source_even_when_now_catches_up(self):
        beat=replace(self.beat,quote_utc_ms=BASE+100)
        self.assertIn("quote_stale_or_future",assess(self.now(200),beat).reasons)

    def test_interheartbeat_clock_discontinuity(self):
        for skew in (1000,1001):
            with self.subTest(skew=skew):
                clock=Clock(BOOT,200100,BASE+100+skew)
                beat=Heartbeat(clock,2,200100,clock.utc_ms)
                health=assess(clock,beat,self.beat)
                self.assertEqual(health.healthy,skew<=1000)
                self.assertEqual(health.reconciliation_required,skew>1000)
                self.assertEqual("heartbeat_clock_discontinuity" in health.reasons,skew>1000)
