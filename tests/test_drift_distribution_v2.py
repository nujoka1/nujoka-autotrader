import math
import unittest
from autotrader.drift_simulation import SCENARIOS
from autotrader.drift_simulation_v2 import generate

class DistributionV2Tests(unittest.TestCase):
    def test_stationary_moments_and_innovation_tails(self):
        # Fixed calibration-only diagnostic subset; not acceptance evidence.
        for i,scenario in enumerate(SCENARIOS):
            with self.subTest(scenario=scenario.name):
                paths=[generate("calibration",i,j) for j in range(128)]
                series=[r+m for r,m in paths]
                values=[x for s in series for x in s]
                mean=math.fsum(values)/len(values)
                variance=math.fsum((x-mean)**2 for x in values)/len(values)
                pairs=[(a,b) for s in series for a,b in zip(s[:-1],s[1:])]
                phi=math.fsum((a-mean)*(b-mean) for a,b in pairs)/math.fsum((a-mean)**2 for a,b in pairs)
                innovations=[(b-scenario.phi*a)/math.sqrt(1-scenario.phi**2) for a,b in pairs]
                tail=sum(abs(z)>4 for z in innovations)/len(innovations)
                self.assertLess(abs(mean),.06)
                self.assertTrue(.85<variance<1.15)
                self.assertLess(abs(phi-scenario.phi),.035)
                if scenario.heavy_tail:
                    self.assertTrue(.001<tail<.008)
                else:
                    self.assertLess(tail,.0005)
