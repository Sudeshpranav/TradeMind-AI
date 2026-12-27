"""Isolated virtual portfolios, public data only. No exchange order method.
All execution is simulated at observed quotes; grid uses sampled thresholds, not real resting orders.
"""
import json, math, os, hashlib
from decimal import Decimal as D
from pathlib import Path
from engine import day, time_ist, costs, plan, canonical, config_id
from market import valid, floor_step, ceil_step
from quality import STRATEGIES
BOTS=(*STRATEGIES,"Adaptive spot grid","Range mean reversion")
VERSION="4.0-arena-1"
INTERVAL=300000

def create(c):
    return dict(version=VERSION,config_id=config_id(c),last_poll=0,observations=0,gaps=0,portfolio={n:dict(cash=str(D(str(c["capital_inr"]))/costs(c)[2]),positions=[],trades=[],marks=[],peak=c["capital_inr"],dd=0,halt=False,last_signal={},last_exit=0,grid=None,entries={}) for n in BOTS})

def quote(mid):
    p=D(str(mid)); half=D(".00025")
    return dict(bid=p*(1-half),ask=p*(1+half),ref=p,askqty=D("100000000"),bidqty=D("100000000"))

def close_lot(c,p,pos,q,f,t,reason):
    fee,slip,fx=costs(c);qty=D(pos["qty"]);fill=q["bid"]*(1-slip)
    if not valid(qty,fill,q["ref"],f) or qty>q["bidqty"]:
        pos["pending"]=reason;return False
    sf=qty*fill*fee;net=qty*fill-sf-D(pos["cost"])
    p["cash"]=str(D(p["cash"])+qty*fill-sf)
    p["trades"].append(dict(**pos,exit=str(fill),exit_ms=t,exit_ist=time_ist(t),net=str(net),net_inr=float(net*fx),sell_fee=str(sf),reason=reason))
    p["positions"].remove(pos);p["last_exit"]=t
    return True

def grid_plan(c,p,r,anchor,spacing,risk):
    q,f=r["quote"],r["rules"];fee,slip,fx=costs(c)
    buy=q["ask"]*(1+slip); stop=anchor*(1-3*spacing); target=buy*(1+spacing)
    if buy<=stop or target<=buy:return None
    stopfill=stop*(1-slip); per=buy*(1+fee)-stopfill*(1-fee)
    if per<=0:return None
    cash=D(p["cash"]); cap=D(str(c["capital_inr"]))/fx/3
    qty=floor_step(min(cash/(buy*(1+fee)),cap/(buy*(1+fee)),risk/per,f["hi"],q["askqty"],f["maxN"]/max(q["ref"],buy)), f["step"])
    if not valid(qty,buy,q["ref"],f) or not valid(qty,stopfill,min(stopfill,q["ref"])*D(".998"),f):return None
    if target*(1-slip)*(1-fee)<=buy*(1+fee):return None
    return dict(qty=str(qty),entry=str(buy),stop=str(stop),target=str(target),cost=str(qty*buy*(1+fee)),buy_fee=str(qty*buy*fee),planned_loss=str(qty*per))

def entry(c,p,bot,t,sym,r,pos):
    fee,slip,_=costs(c);q=r["quote"];qty=D(pos["qty"])
    if D(pos["cost"])>D(p["cash"]):raise ValueError("Insufficient cash")
    pos.update(symbol=sym,strategy=bot,entry_ms=t,entry_ist=time_ist(t),mark=str(qty*q["bid"]*(1-slip)*(1-fee)))
    p["positions"].append(pos);p["cash"]=str(D(p["cash"])-D(pos["cost"]))
    d=day(t);p["entries"][d]=p["entries"].get(d,0)+1

def basic_signal(name,a):
    if name in STRATEGIES:return name in a["matches"]
    # Mean reversion is a range-only hypothesis, independent of the original rules.
    close=a.get("close",0)
    return close>0 and abs(a["ema9"]-a["ema21"])/close<=.002 and 30<=a["rsi"]<=42 and a["hist"]<0 and a["rvol"]>=.8 and close<a["ema21"]

def step(c,s,t,data,errors=None,historical=False):
    if s["version"]!=VERSION or s["config_id"]!=config_id(c):raise ValueError("Arena state mismatch")
    if t<=s["last_poll"]:return s
    errors=errors or {};fee,slip,fx=costs(c)
    gap=bool(s["last_poll"] and t-s["last_poll"]>450000)
    if gap:s["gaps"]+=1
    s["last_poll"]=t;s["observations"]+=1
    for name,p in s["portfolio"].items():
        was_open=bool(p["positions"]);stale=False;exited=False
        for pos in list(p["positions"]):
            r=data.get(pos["symbol"])
            if r is None or not 0<=t-r["observed"]<=90000:
                stale=True;pos.setdefault("pending","DATA_GAP_RISK");continue
            q,f=r["quote"],r["rules"];reason=pos.get("pending")
            if not reason:
                if gap:reason="GAP_RISK"
                elif q["bid"]<=D(pos["stop"]):reason="STOP"
                elif q["bid"]>=D(pos["target"]):reason="TARGET"
                elif t-pos["entry_ms"]>=(360 if name=="Adaptive spot grid" else c["max_hold_minutes"])*60000:reason="TIME"
            if reason:
                if close_lot(c,p,pos,q,f,t,reason):exited=True;continue
            pos["mark"]=str(D(pos["qty"])*q["bid"]*(1-slip)*(1-fee))
        if name=="Adaptive spot grid" and not p["positions"] and (gap or exited):
            # When the last lot exits, require a new grid regime next observation.
            p["grid"]=None
        eq=float((D(p["cash"])+sum((D(x["mark"]) for x in p["positions"]),D(0)))*fx)
        p["peak"]=max(p["peak"],eq);p["dd"]=max(p["dd"],p["peak"]-eq)
        if p["dd"]>=c["max_drawdown_inr"]:p["halt"]=True
        d=day(t)
        realized=sum((D(x["net"]) for x in p["trades"] if day(x["exit_ms"])==d),D(0))
        risk=min(D(str(c["risk_inr"]))/fx,D(str(c["daily_loss_inr"]))/fx+min(D(0),realized))-sum((D(x["planned_loss"]) for x in p["positions"]),D(0))
        if gap or errors or stale or p["halt"] or risk<=0 or p["entries"].get(d,0)>=c["max_daily_entries"] or t-p["last_exit"]<c["cooldown_minutes"]*60000:
            eligible=False
        else:eligible=True
        candidates=[]
        for sym in c["symbols"]:
            r=data.get(sym)
            if not r:continue
            a,q=r["features"],r["quote"];end=a["candle_end"]
            is_new=end>p["last_signal"].get(sym,0)
            p["last_signal"][sym]=max(end,p["last_signal"].get(sym,0))
            if not eligible or not is_new or not 0<=t-end<=c["max_signal_age_seconds"]*1000 or not 0<=t-r["observed"]<=90000 or r["volume"]<D(str(c["min_quote_volume_usdt"])):continue
            spread=100*(q["ask"]-q["bid"])/((q["ask"]+q["bid"])/2)
            if spread>D(str(c["max_spread_pct"])):continue
            if name=="Adaptive spot grid":
                if exited or len(p["positions"])>=3 or any(x.get("pending") for x in p["positions"]):continue
                cl=a.get("close",0)
                if cl<=0 or abs(a["ema9"]-a["ema21"])/cl>.0025 or not .0005<=a["atr"]/cl<=.008:continue
                grid=p["grid"]
                if grid and grid["symbol"]!=sym:continue
                spacing=max(D(".0065"),min(D(".015"),D(str(3*a["atr"]/cl)))) if not grid else D(grid["spacing"])
                anchor=q["ask"] if not grid else D(grid["anchor"])
                if grid and q["ask"]>D(grid["next_buy"]):continue
                pplan=grid_plan(c,p,r,anchor,spacing,risk)
                if pplan:
                    # Lower min notional and calmer range preferred, then volume.
                    candidates.append(((-float(r["rules"]["minN"]),-abs(a["ema9"]-a["ema21"])/cl,float(r["volume"])),sym,pplan,anchor,spacing))
            elif not was_open and not p["positions"] and not exited and basic_signal(name,a):
                cfg=c if name in STRATEGIES else {**c,"target_pct":1.5,"min_reward_risk":1.25}
                pp,_=plan(cfg,D(p["cash"]),q,r["rules"],a["atr"],risk)
                if pp:candidates.append(((pp["rr"],a["rvol"]),sym,pp,None,None))
        if candidates:
            _,sym,pp,anchor,spacing=max(candidates,key=lambda x:(x[0],x[1]));r=data[sym]
            entry(c,p,name,t,sym,r,pp)
            if name=="Adaptive spot grid":
                p["grid"]={"symbol":sym,"anchor":str(anchor),"spacing":str(spacing),"next_buy":str(r["quote"]["ask"]*(1-spacing))}
        eq=float((D(p["cash"])+sum((D(x["mark"]) for x in p["positions"]),D(0)))*fx)
        p["peak"]=max(p["peak"],eq);p["dd"]=max(p["dd"],p["peak"]-eq)
        if p["dd"]>=c["max_drawdown_inr"]:p["halt"]=True
        p["marks"].append({"time":time_ist(t),"inr":eq,"stale":stale})
    return s

def metrics(c,s):
    fx=costs(c)[2];out={}
    for n,p in s["portfolio"].items():
        closed=p["trades"];net=sum((D(x["net"]) for x in closed),D(0))*fx
        equity=float((D(p["cash"])+sum((D(x["mark"]) for x in p["positions"]),D(0)))*fx)
        fees=sum((D(x["buy_fee"])+D(x["sell_fee"]) for x in closed),D(0))+sum((D(x["buy_fee"]) for x in p["positions"]),D(0))
        grosswin=sum(float(x["net_inr"]) for x in closed if x["net_inr"]>0);loss=-sum(float(x["net_inr"]) for x in closed if x["net_inr"]<0)
        out[n]=dict(equity_inr=round(equity,4),net_inr=round(equity-c["capital_inr"],4),realized_inr=round(float(net),4),fees_inr=round(float(fees*fx),4),closed=len(closed),win_pct=round(100*sum(x["net_inr"]>0 for x in closed)/len(closed),2) if closed else None,
            drawdown_inr=round(p["dd"],4),profit_factor=round(grosswin/loss,4) if loss else None,open=len(p["positions"]),halt=p["halt"],symbols=sorted(set(x["symbol"] for x in p["positions"])))
    return out

def atomic(path,b):
    tmp=path.with_suffix(path.suffix+".tmp");tmp.write_bytes(b);os.replace(tmp,path)

def observe(c,t,data,errors,folder):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);path=folder/"state.json"
    if path.exists():
        wrapper=json.loads(path.read_text());s=wrapper["state"]
        if hashlib.sha256(canonical(s)).hexdigest()!=wrapper["sha256"]:raise ValueError("Arena checksum mismatch")
    else:s=create(c)
    step(c,s,t,data,errors)
    atomic(path,canonical({"state":s,"sha256":hashlib.sha256(canonical(s)).hexdigest()}))
    m=metrics(c,s);ranked=sorted(m.items(),key=lambda x:(-x[1]["net_inr"],x[1]["drawdown_inr"],x[0]))
    result=dict(version=VERSION,last_observation=time_ist(s["last_poll"]),observations=s["observations"],gaps=s["gaps"],capital_per_bot_inr=c["capital_inr"],bots=m)
    atomic(folder/"summary.json",json.dumps(result,indent=2).encode())
    lines=["# TradeMind V4 — paper bot arena","","Six independent virtual portfolios; INR 550 each. No actual funds or orders. Live observations are best-effort; grid uses observed quote thresholds, not resting exchange orders.","",f"Last observation: {result['last_observation']} · Observations {s['observations']} · Gaps {s['gaps']}","","| Bot | Marked net INR | Realized INR | Closed | Open | Drawdown INR |","|---|---:|---:|---:|---:|---:|"]
    for n,x in ranked:lines.append(f"| {n} | {x['net_inr']:+.2f} | {x['realized_inr']:+.2f} | {x['closed']} | {x['open']} | {x['drawdown_inr']:.2f} |")
    lines+=["| Cash benchmark | 0.00 | 0.00 | 0 | 0 | 0.00 |","","[Two-window historical comparison](benchmark.md) · [Machine-readable results](summary.json)",""]
    atomic(folder/"dashboard.md","\n".join(lines).encode())
    return result
