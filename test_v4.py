import copy,json,tempfile,unittest
from pathlib import Path
from decimal import Decimal as D
from test_engine import C,T,record,F
from test_v32 import rec
from v4.arena import BOTS,create,step,metrics,observe,grid_plan

class ArenaTests(unittest.TestCase):
    def test_independent_portfolios(self):
        s=create(C);self.assertEqual(len(BOTS),6)
        self.assertTrue(all(m["equity_inr"]==550 for m in metrics(C,s).values()))
        step(C,s,T,{"BTCUSDT":rec()})
        p=s["portfolio"]["EMA trend"]
        self.assertEqual(len(p["positions"]),1)
        self.assertLess(metrics(C,s)["EMA trend"]["net_inr"],0)
        self.assertEqual(metrics(C,s)["Volume breakout"]["equity_inr"],550)
        self.assertNotEqual(p["cash"],s["portfolio"]["Volume breakout"]["cash"])
    def test_duplicate(self):
        s=create(C);step(C,s,T,{"BTCUSDT":rec()});old=copy.deepcopy(s)
        step(C,s,T,{"BTCUSDT":rec()});self.assertEqual(s,old)
    def test_gap_fresh_quote(self):
        s=create(C);step(C,s,T,{"BTCUSDT":rec()})
        step(C,s,T+900000,{"BTCUSDT":rec(T+900000,"1.04")})
        p=s["portfolio"]["EMA trend"];self.assertEqual(len(p["positions"]),0)
        self.assertEqual(p["trades"][0]["reason"],"GAP_RISK")
        self.assertEqual(D(p["trades"][0]["exit"]),D("1.04")*D(".9995"))
        self.assertEqual(s["gaps"],1)
    def test_grid_minimum(self):
        p=create(C)["portfolio"]["Adaptive spot grid"]
        r=rec();self.assertIsNone(grid_plan(C,p,r,D(1),D(".0065"),D(".0555")))
        r["rules"]={**F,"minN":D(1)}
        pp=grid_plan(C,p,r,D(1),D(".0065"),D(".0555"))
        self.assertIsNotNone(pp);self.assertLessEqual(D(pp["cost"]),D(550)/D(270))
    def test_no_entry_on_error(self):
        s=create(C);step(C,s,T,{"BTCUSDT":rec()},{"ETHUSDT":"unavailable"})
        self.assertTrue(all(not p["positions"] for p in s["portfolio"].values()))
    def test_restart_and_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp);a=observe(C,T,{"BTCUSDT":rec()},{},folder)
            b=observe(C,T,{"BTCUSDT":rec()},{},folder)
            self.assertEqual(a,b)
            c=observe(C,T+300000,{"BTCUSDT":rec(T+300000,"1.04")},{},folder)
            self.assertEqual(c["bots"]["EMA trend"]["closed"],1)
            f=folder/"state.json";w=json.loads(f.read_text());w["state"]["observations"]=999;f.write_text(json.dumps(w))
            with self.assertRaises(ValueError):observe(C,T+600000,{}, {},folder)
    def test_stale_quote(self):
        s=create(C);r=rec();r["observed"]=T-91000
        step(C,s,T,{"BTCUSDT":r})
        self.assertFalse(s["portfolio"]["EMA trend"]["positions"])
if __name__=="__main__":unittest.main()
