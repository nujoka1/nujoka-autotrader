import unittest
from autotrader.ml_baseline import Sample,samples,partition,fit,predict,metrics,experiment,PERIOD
def bars(n):
    return [(i*PERIOD,1000+i*20,1000+i*20,1000+i*20,1000+i*20,1) for i in range(n)]
class MLTests(unittest.TestCase):
    def test_horizon(self):
        r=list(samples(bars(25)))
        self.assertEqual(len(r),1)
        self.assertEqual(r[0].available_ms,21*PERIOD)
        self.assertEqual(r[0].label_end_ms,25*PERIOD)
        self.assertEqual(r[0].y,1)
    def test_gap(self):
        b=bars(25)
        self.assertEqual(list(samples(b[:23]+b[24:])),[])
    def test_purge(self):
        a=Sample(1,4,(0,)*5,0)
        b=Sample(2,5,(0,)*5,1)
        c=Sample(5,9,(0,)*5,1)
        self.assertEqual(partition([a,b,c],5),([a],[c]))
    def test_fit(self):
        a=[Sample(i,i+1,(float(i%2),)*5,i%2) for i in range(20)]
        m=fit(a)
        self.assertGreater(predict(m,a[1].x),predict(m,a[0].x))
        self.assertEqual(m,fit(a))
    def test_metrics(self):
        a=[Sample(1,2,(0,)*5,0),Sample(2,3,(0,)*5,1)]
        m=metrics(a,[.1,.9])
        self.assertEqual(m["accuracy"],1)
        self.assertAlmostEqual(m["brier"],.01)
    def test_single_class_rejected(self):
        with self.assertRaises(ValueError):
            fit([Sample(1,2,(0,)*5,0)])
    def test_future_features(self):
        a=bars(25)
        b=a.copy()
        t,*_=b[-1]
        b[-1]=(t,500,500,500,500,1)
        x,y=list(samples(a))[0],list(samples(b))[0]
        self.assertEqual(x.x,y.x)
        self.assertNotEqual(x.y,y.y)
