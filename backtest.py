"""Two fixed chronological folds, next-bar open proxy, one portfolio per hypothesis.
Never writes the live ledger. Historical market orders approximated with OHLC,
assumed 0.05% full spread, configured slippage/fees, current exchange filters.
"""
import argparse, hashlib, json
from pathlib import Path
from decimal import Decimal as D
from market import indicators, valid, INTERVAL
from engine import plan, costs, day, config_id, time_ist
from quality import quality, STRATEGIES, POLICY_VERSION, MIN_TRADES

def quote(mid, spread=D(".0005")):
    p=D(str(mid))
    return dict(bid=p*(1-spread/2),ask=p*(1+spread/2),ref=p,askqty=D("1000000000"),bidqty=D("1000000000"))

def features(history):
    result={}
    for sym,rows in history["rows"].items():
        result[sym]={}
        rolling=sum(r[6] for r in rows[:288])
        for i in range(288,len(rows)):
            a=indicators(rows[i-249:i])
            a["close"]=rows[i-1][4]
            result[sym][rows[i][0]]=(a,rolling,rows[i])
            rolling+=rows[i][6]-rows[i-288][6]
    return result

def simulate(c,h,fxs,start,end,allowed,filtered=True,ratings=None):
    fee,slip,fx=costs(c)
    rules={sym:{k:D(v) for k,v in f.items()} for sym,f in h["rules"].items()}
    cash=D(str(c["capital_inr"]))/fx; pos=None; closed=[]; entries={}; realized={}; last_exit=0; peak=float(c["capital_inr"]); dd=0; blocked=0; fees=D(0); last_mark=cash
    for t in range(start,end,INTERVAL):
        exited=False
        # Open-price time exit first, then observe bar's high/low. Both touches
        # => stop first; no optimistic ordering. A queued exit retries at open.
        if pos:
            sym=pos["symbol"]; row=fxs[sym][t][2]; q=quote(row[1]); low=quote(row[3])["bid"]; high=quote(row[2])["bid"]
            px=None; reason=pos.get("pending")
            if reason: px=q["bid"]
            elif t-pos["t"]>=c["max_hold_minutes"]*60000: reason="TIME";px=q["bid"]
            elif low<=D(pos["stop"]):reason="STOP";px=min(q["bid"],D(pos["stop"]))
            elif high>=D(pos["target"]):reason="TARGET";px=D(pos["target"])
            if px is not None:
                fill=px*(1-slip);qty=D(pos["qty"])
                if valid(qty,fill,px,rules[sym]):
                    sf=qty*fill*fee; net=qty*fill-sf-D(pos["cost"]);cash+=qty*fill-sf;fees+=sf
                    closed.append(float(net*fx));d=day(t);realized[d]=realized.get(d,D(0))+net;pos=None;last_exit=t;exited=True
                else:pos["pending"]=reason;blocked+=1
        # Entry at next bar open using only the preceding completed bar.
        d=day(t)
        risk=min(D(str(c["risk_inr"]))/fx,D(str(c["daily_loss_inr"]))/fx+min(D(0),realized.get(d,D(0))))
        if not pos and not exited and dd<c["max_drawdown_inr"] and entries.get(d,0)<c["max_daily_entries"] and risk>0 and t-last_exit>=c["cooldown_minutes"]*60000:
            cand=[]
            for sym in c["symbols"]:
                a,volume,row=fxs[sym][t]
                names=[n for n in a["matches"] if n in allowed]
                if not names or volume<c["min_quote_volume_usdt"] or (filtered and not quality(a)[0]):continue
                q=quote(row[1]);p,_=plan(c,cash,q,rules[sym],a["atr"],risk)
                if p:
                    weight=max(ratings.get(n,0) for n in names) if ratings else 0
                    cand.append((weight,len(names),p["rr"],a["rvol"],sym,p,names))
            if cand:
                *_,sym,p,names=max(cand,key=lambda x:x[:5]);p.update(symbol=sym,t=t,strategies=names)
                pos=p;cash-=D(p["cost"]);fees+=D(p["buy_fee"]);entries[d]=entries.get(d,0)+1
                # Entry bar can itself hit a stop/target. Conservative stop-first.
                row=fxs[sym][t][2];q=quote(row[1]);lo=quote(row[3])["bid"];hi=quote(row[2])["bid"];px=None
                if lo<=D(p["stop"]):reason="STOP";px=min(q["bid"],D(p["stop"]))
                elif hi>=D(p["target"]):reason="TARGET";px=D(p["target"])
                if px is not None:
                    fill=px*(1-slip);qty=D(p["qty"])
                    if valid(qty,fill,px,rules[sym]):
                        sf=qty*fill*fee;net=qty*fill-sf-D(p["cost"]);cash+=qty*fill-sf;fees+=sf;closed.append(float(net*fx));realized[d]=realized.get(d,D(0))+net;pos=None;last_exit=t
                    else:pos["pending"]=reason;blocked+=1
        mark=D(0)
        if pos:
            row=fxs[pos["symbol"]][t][2]
            mark=D(pos["qty"])*quote(row[4])["bid"]*(1-slip)*(1-fee)
        last_mark=cash+mark
        eq=float(last_mark*fx);peak=max(peak,eq);dd=max(dd,peak-eq)
    net=float(last_mark*fx-D(str(c["capital_inr"])))
    wins=sum(x>0 for x in closed);grosswin=sum(x for x in closed if x>0);grossloss=-sum(x for x in closed if x<0)
    n=len(closed)
    return dict(net_inr=round(net,4),realized_inr=round(sum(closed),4),closed=n,win_pct=round(100*wins/n,2) if n else None,
        profit_factor=round(grosswin/grossloss,4) if grossloss else None,mean_closed_inr=round(sum(closed)/n,4) if n else None,drawdown_inr=round(dd,4),
        fees_inr=round(float(fees*fx),4),open_position=pos["symbol"] if pos else None,blocked_exits=blocked)

def qualifies(a,b):
    return all(x["closed"]>=MIN_TRADES and x["net_inr"]>0 and x["realized_inr"]>0 and (x["profit_factor"] is None or x["profit_factor"]>=1.2) and x["blocked_exits"]==0 for x in (a,b))
def evaluate(c,h,sha):
    mid=h["start"]+7*86400000; fxs=features(h); experiments={}; enabled={}
    for n in STRATEGIES:
        a=simulate(c,h,fxs,h["start"],mid,[n])
        b=simulate(c,h,fxs,mid,h["end"],[n])
        passed=qualifies(a,b)
        experiments[n]={"calibration":a,"holdout":b,"qualified":passed}
        if passed:enabled[n]=a["mean_closed_inr"] # ranking frozen from calibration only
        print(n,a["net_inr"],b["net_inr"],"qualified",passed,flush=True)
    baseline={k:simulate(c,h,fxs,a,b,STRATEGIES,filtered=False) for k,a,b in [("calibration",h["start"],mid),("holdout",mid,h["end"])]}
    candidate={k:simulate(c,h,fxs,a,b,enabled,ratings=enabled) for k,a,b in [("calibration",h["start"],mid),("holdout",mid,h["end"])]} if enabled else None
    if candidate and not qualifies(candidate["calibration"],candidate["holdout"]):enabled={}
    return dict(version=POLICY_VERSION,config_id=config_id(c),history_sha256=sha,start_ist=time_ist(h["start"]),split_ist=time_ist(mid),end_ist=time_ist(h["end"]),
        closed_bars_per_pair=len(next(iter(h["rows"].values()))),criteria="At least 10 closed trades per fold, positive realized and marked net, profit factor >= 1.2 when losses exist, no blocked exits; combined portfolio must also pass.",
        assumptions=h["source"]+"; 0.05% assumed full spread; next candle open entries; stop first when both hit; no historical book depth; test period before original live trial; final open marked, not force sold.",
        individual=experiments,baseline=baseline,candidate=candidate,enabled=enabled)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--history",required=True);p.add_argument("--out",default="data/validation.json");a=p.parse_args()
    raw=Path(a.history).read_bytes();h=json.loads(raw);c=json.loads(Path("config.json").read_text())
    r=evaluate(c,h,hashlib.sha256(raw).hexdigest())
    Path(a.out).write_text(json.dumps(r,indent=2,allow_nan=False)+"\n")
    print("QUALIFIED:",r["enabled"],"Baseline:",r["baseline"],flush=True)
