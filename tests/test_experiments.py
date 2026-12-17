import unittest
from autotrader.tick_execution import Tick,Intent,Costs,replay,replay_many
from autotrader.experiments import summary,configs
from autotrader.research_replay import restrict

class ExperimentTests(unittest.TestCase):
    def test_shared_parity(self):
        ticks=[Tick(0,1000,1002),Tick(100,1000,1002),Tick(200,990,992),Tick(400,980,982)]
        a=[Intent(0,1,10,20)]
        b=[Intent(0,-1,10,20)]
        expected={"a":replay(ticks,a),"b":replay(ticks,b)}
        count=[]
        def stream():
            for tick in ticks:
                count.append(tick)
                yield tick
        self.assertEqual(replay_many(stream(),{"a":(a,Costs()),"b":(b,Costs())}),expected)
        self.assertEqual(count,ticks)
    def test_empty(self):
        with self.assertRaises(ValueError):
            replay_many([], {})
    def test_direction(self):
        a=[Intent(0,1,10,20),Intent(1,-1,10,20)]
        self.assertEqual(list(restrict(a,1)),a[:1])
        self.assertEqual(list(restrict(a,-1)),a[1:])
    def test_cost_stress(self):
        r={"result":{"trades":[{"net_points":10},{"net_points":-5}],"marked_points":5,"max_marked_drawdown_points":5,"open_position":False}}
        self.assertEqual(summary(r)["extra_cost_fixed_trades"]["10"],-15)
        self.assertEqual(configs()["EXP-002-STRESS"][3].commission_points,13)
