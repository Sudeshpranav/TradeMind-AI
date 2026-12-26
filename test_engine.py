import copy, json, unittest
from decimal import Decimal as D
from pathlib import Path
from engine import new, process, plan, metrics, config_id
from market import parse_rules, valid, bars, indicators, get

C=json.loads(Path("config.json").read_text())
T=1800000300000
F=dict(step=D(".1"),lo=D(".1"),hi=D("100000"),minN=D("5"),maxN=D("Infinity"))
def record(t=T,price="1",matches=None,rule=None):
    p=D(price)
    return dict(rules=rule or F,quote=dict(bid=p,ask=p+D(".0001"),ref=p,bidqty=D("100000"),askqty=D("100000")),
        observed=t,volume=D("10000000"),features=dict(candle_end=t,atr=.002,matches=["EMA trend"] if matches is None else matches,
        rvol=2,ema9=1,ema21=.99,rsi=55,macd=.01,hist=.002))
def tick(s,t=T,p="1",matches=None,c=C,rule=None):
    return process(c,s,t,{"BTCUSDT":record(t,p,matches,rule)},{})

class Engine(unittest.TestCase):
    def test_paper_entry_and_cost(self):
        s,d=tick(new(C))
        self.assertIsNotNone(s["position"])
        self.assertLess(D(s["cash"]),D("1"))
        self.assertLess(metrics(C,s)["equity_inr"],550)
        self.assertTrue(valid(D(s["position"]["qty"]),D(s["position"]["entry"]),D(1),F))
    def test_target(self):
        s,_=tick(new(C))
        s,_=tick(s,T+300000,"1.04")
        self.assertEqual(s["trades"][0]["reason"],"TARGET")
        self.assertGreater(metrics(C,s)["net_inr"],0)
        self.assertIsNone(s["position"])
    def test_stop(self):
        s,_=tick(new(C))
        s,_=tick(s,T+300000,".985")
        self.assertEqual(s["trades"][0]["reason"],"STOP")
        self.assertLess(metrics(C,s)["net_inr"],0)
    def test_blocked_exit(self):
        s,_=tick(new(C))
        s,_=tick(s,T+300000,".5")
        self.assertEqual(s["position"]["exit_requested"],"STOP")
        self.assertEqual(len(s["trades"]),0)
        s,_=tick(s,T+600000,".95")
        self.assertEqual(len(s["trades"]),1)
    def test_small_budget(self):
        c={**C,"capital_inr":450}
        s,_=tick(new(c),c=c)
        self.assertIsNone(s["position"])
    def test_duplicate(self):
        s,_=tick(new(C)); old=copy.deepcopy(s)
        s,_=tick(s)
        self.assertEqual(old,s)
    def test_gap(self):
        s,_=tick(new(C),matches=[])
        s,_=tick(s,T+900000,matches=[])
        self.assertEqual(s["gaps"],1)
    def test_stale_signal(self):
        r=record(); r["features"]["candle_end"]=T-181000
        s,_=process(C,new(C),T,{"BTCUSDT":r},{})
        self.assertIsNone(s["position"])
    def test_stale_position(self):
        s,_=tick(new(C))
        s,_=process(C,s,T+300000,{},{"BTCUSDT":"error"})
        self.assertTrue(metrics(C,s)["stale_mark"])
    def test_single_position(self):
        r=record()
        s,_=process(C,new(C),T,{"BTCUSDT":r,"ETHUSDT":r},{})
        self.assertEqual(sum(e["action"]=="BUY_PAPER" for e in s["events"]),1)
    def test_daily_limit(self):
        c={**C,"max_daily_entries":1,"cooldown_minutes":0}
        s,_=tick(new(c),c=c)
        s,_=tick(s,T+300000,"1.04",c=c)
        s,_=tick(s,T+600000,c=c)
        self.assertIsNone(s["position"])
    def test_restart(self):
        s,_=tick(new(C))
        r=json.loads(json.dumps(s))
        s,_=tick(s,T+300000,"1.04"); r,_=tick(r,T+300000,"1.04")
        self.assertEqual(s,r)
    def test_trial_expiry(self):
        s,_=tick(new(C)); old=copy.deepcopy(s)
        s,_=tick(s,T+C["trial_days"]*86400000)
        self.assertEqual(s,old)
    def test_config_change(self):
        with self.assertRaises(ValueError): tick(new(C),c={**C,"capital_inr":600})
    def test_get_guard(self):
        with self.assertRaises(ValueError): get("order")
    def test_market_filters(self):
        obj=dict(status="TRADING",isSpotTradingAllowed=True,orderTypes=["MARKET"],filters=[
            dict(filterType="LOT_SIZE",stepSize=".001",minQty=".002",maxQty="100"),
            dict(filterType="MARKET_LOT_SIZE",stepSize=".002",minQty=".002",maxQty="10"),
            dict(filterType="NOTIONAL",applyMinToMarket=True,minNotional="5",applyMaxToMarket=False)])
        f=parse_rules(obj)
        self.assertEqual(f["step"],D(".002")); self.assertFalse(valid(D(".003"),D("2000"),D("2000"),f))
    def test_closed_bars_and_features(self):
        raw=[]
        for n in range(150):
            t=n*300000; p=100+n*.1
            raw.append([t,p,p+.5,p-.5,p+.1,100,t+299999])
        b=bars(raw,149*300000)
        self.assertEqual(len(b),149)
        self.assertGreater(indicators(b)["atr"],0)
        with self.assertRaises(ValueError): bars(raw[:20]+raw[21:],149*300000)
    def test_drawdown_halt(self):
        s,_=tick(new(C)); s,_=tick(s,T+300000,".5")
        self.assertTrue(s["halt"])
    def test_no_signal(self):
        s,_=tick(new(C),matches=[])
        self.assertIsNone(s["position"])

if __name__=="__main__": unittest.main()
