"""Chronological comparison with the same engine used for live observations."""
import argparse,hashlib,json
from decimal import Decimal as D
from pathlib import Path
from engine import time_ist
from backtest import features
from market import INTERVAL
from v4.arena import BOTS,create,step,metrics,quote
def fold(c,h,f,start,end):
    s=create(c);rules={n:{k:D(v) for k,v in x.items()} for n,x in h["rules"].items()}
    for t in range(start,end,INTERVAL):
        data={sym:dict(features=f[sym][t][0],volume=D(str(f[sym][t][1])),quote=quote(f[sym][t][2][1]),rules=rules[sym],observed=t) for sym in c["symbols"]}
        step(c,s,t,data,historical=True)
    return metrics(c,s),s["observations"]
def evaluate(c,h,sha):
    f=features(h);mid=h["start"]+7*86400000
    a,n=fold(c,h,f,h["start"],mid);b,m=fold(c,h,f,mid,h["end"])
    results={}
    for name in BOTS:
        x,y=a[name],b[name]
        results[name]={"first":x,"recent":y,"qualified":all(z["closed"]>=10 and z["realized_inr"]>0 and z["net_inr"]>0 and (z["profit_factor"] is None or z["profit_factor"]>=1.2) for z in (x,y))}
    results["Cash benchmark"]={"first":{"net_inr":0,"closed":0,"drawdown_inr":0,"equity_inr":550},"recent":{"net_inr":0,"closed":0,"drawdown_inr":0,"equity_inr":550},"qualified":False}
    return dict(start=time_ist(h["start"]),split=time_ist(mid),end=time_ist(h["end"]),history_sha256=sha,capital_per_bot_inr=c["capital_inr"],
        observations_per_fold=[n,m],source=h["source"],method="Same sampled-quote engine for historical and live checks. Previous closed-bar indicators; next bar open proxy with 0.05% full spread, configured fees and slippage, current filters, no historical depth. No intra-candle fills; missed stops may overshoot. Two independently funded seven-day folds. Some historical periods overlap V3.2 tests; not a clean unseen holdout.",results=results)
def write(out,report):
    out.mkdir(parents=True,exist_ok=True);(out/"benchmark.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    lines=["# TradeMind V4 — comparative backtest","",f"{report['start']} to {report['end']}; split {report['split']}. Six independent INR 550 portfolios plus cash reference. 43,200 five-minute closed candles including warm-up.","","| Bot | First week net INR | Recent week net INR | Recent closes | Recent drawdown INR | Gate |","|---|---:|---:|---:|---:|---|"]
    for n,x in sorted(report["results"].items(),key=lambda item:(-item[1]["recent"]["net_inr"],item[1]["recent"]["drawdown_inr"])):
        a,b=x["first"],x["recent"];lines.append(f"| {n} | {a['net_inr']:+.2f} | {b['net_inr']:+.2f} | {b['closed']} | {b['drawdown_inr']:.2f} | {'Pass' if x['qualified'] else 'Not qualified'} |")
    lines+=["","Gate: positive realized and marked net, at least 10 closed trades and profit factor >= 1.2 when losses exist, in both folds. Cash is a reference, not a strategy.","",report["method"],"","Data hash: "+report["history_sha256"],"","[Machine-readable benchmark](benchmark.json) · [Live paper portfolios](dashboard.md)"]
    (out/"benchmark.md").write_text("\n".join(lines)+"\n")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--history",required=True);a=p.parse_args();raw=Path(a.history).read_bytes();h=json.loads(raw);c=json.loads(Path("config.json").read_text())
    r=evaluate(c,h,hashlib.sha256(raw).hexdigest());write(Path("data/v4"),r)
    print((Path("data/v4")/"benchmark.md").read_text(),flush=True)
