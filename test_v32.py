import copy, unittest
from test_engine import C,T,record
from engine import new,process,metrics
from quality import quality,strategy_selection
from backtest import qualifies,quote
from decimal import Decimal as D
PASS={"enabled":{"EMA trend":.3}}
BLOCK={"enabled":{}}
def rec(t=T,price="1"):
 r=record(t,price);r["features"]["close"]=float(price);r["features"]["atr"]=float(price)*.002;r["features"]["ema9"]=float(price)*.999;r["features"]["ema21"]=float(price)*.998;r["recent"]=[];return r
def tick(s,t=T,p="1",policy=PASS):
 return process(C,s,t,{"BTCUSDT":rec(t,p)}, {},policy)[0]
class V32(unittest.TestCase):
 def test_validation_blocks_new_entries(self):
  s=tick(new(C),policy=BLOCK);self.assertIsNone(s["position"])
  s=tick(s,T+300000,policy=BLOCK);s=tick(s,T+600000,policy=BLOCK);self.assertIsNone(s["position"])
 def test_recovery(self):
  s=tick(new(C));self.assertIsNone(s["position"])
  s=tick(s,T+300000);self.assertIsNone(s["position"])
  s=tick(s,T+600000);self.assertIsNotNone(s["position"])
 def test_gap_resets_recovery(self):
  s=tick(new(C));s=tick(s,T+300000);s=tick(s,T+1200000);self.assertEqual(s["recovery_streak"],0);self.assertIsNone(s["position"])
 def test_gap_exit_uses_fresh_observed_bid(self):
  s,_=process(C,new(C),T,{"BTCUSDT":record()}, {})
  old=copy.deepcopy(s);r=rec(T+900000,"1.01");r["recent"]=[(T+300000,1,1.1,.98,1,300)]
  s,_=process(C,s,T+900000,{"BTCUSDT":r},{},BLOCK)
  self.assertIsNone(s["position"]);self.assertEqual(s["trades"][0]["reason"],"GAP_STOP_TOUCH")
  self.assertEqual(D(s["trades"][0]["exit"]),D("1.01")*(1-D(".0005")))
  self.assertEqual(s["trades"][0]["exit_ms"],T+900000)
  self.assertEqual(s["trades"][0]["cost"],old["position"]["cost"])
 def test_unqualified_policy_still_manages_position(self):
  s,_=process(C,new(C),T,{"BTCUSDT":record()}, {})
  s=tick(s,T+300000,"1.04",BLOCK);self.assertEqual(len(s["trades"]),1)
 def test_weak_trend(self):
  a=rec()["features"];a["ema21"]=2
  self.assertFalse(quality(a)[0])
 def test_no_future_fill(self):
  s,_=process(C,new(C),T,{"BTCUSDT":record()}, {})
  r=rec(T+900000,"1.01");r["recent"]=[(T+900000,1,2,.5,1,300)]
  s,_=process(C,s,T+900000,{"BTCUSDT":r},{},BLOCK)
  self.assertEqual(s["trades"][0]["reason"],"GAP_RISK")
 def test_no_qualification_with_tiny_sample(self):
  a=dict(closed=1,net_inr=2,realized_inr=2,profit_factor=3,blocked_exits=0)
  self.assertFalse(qualifies(a,a))
 def test_spread_proxy(self):
  q=quote(100);self.assertLess(q["bid"],q["ask"]);self.assertEqual(q["ref"],D("100"))

if __name__=="__main__":unittest.main()
