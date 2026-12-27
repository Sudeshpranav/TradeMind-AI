"""Deterministic, long-only paper ledger. No trading endpoint exists."""
from datetime import datetime, timezone, timedelta
from decimal import Decimal as D
from market import dec, floor_step, ceil_step, valid
from hashlib import sha256
import json
from quality import strategy_selection, rank

def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()

def config_id(c):
    return sha256(canonical(c)).hexdigest()

def time_ist(t):
    return datetime.fromtimestamp(t/1000,timezone(timedelta(hours=5,minutes=30))).isoformat(timespec="seconds")

def day(t): return time_ist(t)[:10]

def new(c):
    return dict(schema=1,config_id=config_id(c),cash=str(dec(c["capital_inr"])/dec(c["inr_per_usdt"])),position=None,
                last_candles={},last_poll=0,last_exit=0,started=0,trades=[],events=[],equity=[],gaps=0,peak_inr=c["capital_inr"],max_dd=0,halt=False)

def costs(c):
    return dec(c["fee_pct"])/100,dec(c["slippage_pct"])/100,dec(c["inr_per_usdt"])

def plan(c,cash,q,f,atr,risk):
    fee,slip,fx=costs(c)
    buy=q["ask"]*(1+slip)
    stop=buy-max(dec(atr)*dec(c["atr_multiple"]),buy*dec(c["min_stop_pct"])/100)
    target=buy*(1+dec(c["target_pct"])/100)
    stopfill=stop*(1-slip)
    per=buy*(1+fee)-stopfill*(1-fee)
    reward=target*(1-slip)*(1-fee)-buy*(1+fee)
    if stopfill<=0 or per<=0:
        return None,"Invalid stop"
    low=min(stopfill,q["bid"],q["ref"])*D(".998")
    need=ceil_step(max(f["lo"],f["minN"]/low),f["step"])
    amount=need*buy*(1+fee)
    if reward/per<dec(c["min_reward_risk"]):
        return None,"Reward/risk below threshold"
    qty=floor_step(min(cash/(buy*(1+fee)),risk/per,f["hi"],q["askqty"],f["maxN"]/max(buy,q["ref"])),f["step"])
    if qty<need:
        return None,f"Capital/risk/lot minimum: need ~INR {amount*fx:.2f}"
    if not valid(qty,buy,q["ref"],f) or not valid(qty,stopfill,low,f):
        return None,"Exchange size/notional constraint"
    return dict(qty=str(qty),entry=str(buy),cost=str(qty*buy*(1+fee)),buy_fee=str(qty*buy*fee),
                stop=str(stop),target=str(target),planned_loss=str(qty*per),rr=float(reward/per)),"Eligible"

def realized(s):
    return sum((dec(x["net"]) for x in s["trades"]),D(0))

def log(s,t,action,detail,symbol=""):
    s["events"].append(dict(time=time_ist(t),action=action,symbol=symbol,detail=detail))

def process(c,s,t,data,errors,policy=None):
    if s["config_id"]!=config_id(c): raise ValueError("Config changed; use a new experiment")
    if t<=s["last_poll"]: return s,[]
    fee,slip,fx=costs(c)
    if not s["started"]: s["started"]=t
    if t-s["started"]>=c["trial_days"]*86400000: return s,[]
    previous=s["last_poll"]
    gap=bool(previous and t-previous>450000)
    if gap:
        s["gaps"]+=1; log(s,t,"GAP","Scheduled observation missed; no historical executions invented")
    if policy is not None:
        # Recovery is intentionally conservative. Existing V3.1 cash and positions
        # are retained; only new entries are gated by V3.2.
        s["engine_version"]="3.2"
        s["recovery_streak"]=0 if gap or errors or not previous else min(2,s.get("recovery_streak",0)+1)
        s["validation_enabled"]=sorted(policy.get("enabled",{}))
    s["last_poll"]=t
    for sym,error in errors.items(): log(s,t,"DATA_ERROR",error,sym)
    pos=s["position"]; cash=dec(s["cash"])
    stale=False
    if pos:
        rec=data.get(pos["symbol"])
        if rec is None or t-rec["observed"]>90000:
            stale=True; log(s,t,"STALE_MARK","No fresh data for held pair; no exit simulated",pos["symbol"])
            if policy is not None and not pos.get("exit_requested"):
                pos["exit_requested"]="DATA_GAP_RISK"; pos["gap_uncertain"]=True
        else:
            q,f=rec["quote"],rec["rules"]
            reason=pos.get("exit_requested")
            if policy is not None and gap:
                # Only complete bars strictly after previous observation/entry.
                start=max(previous,pos["entry_ms"])
                inspected=[r for r in rec.get("recent",[]) if r[0]>=start and r[0]+300000<=t]
                missed_stop=any(dec(r[3])<=dec(pos["stop"]) for r in inspected)
                missed_target=any(dec(r[2])>=dec(pos["target"]) for r in inspected)
                pos["gap_uncertain"]=True
                detail=f"Gap of {(t-previous)/60000:.1f} min; {len(inspected)} full candles inspected; stop touch={missed_stop}, target touch={missed_target}; no retroactive fill"
                log(s,t,"GAP_AUDIT",detail,pos["symbol"])
                if not reason:
                    if missed_stop: reason="GAP_STOP_TOUCH"
                    elif missed_target: reason="GAP_TARGET_TOUCH"
                    elif t-pos["entry_ms"]>=c["max_hold_minutes"]*60000: reason="GAP_TIME"
                    else: reason="GAP_RISK"
            if not reason:
                if q["bid"]<=dec(pos["stop"]): reason="STOP"
                elif q["bid"]>=dec(pos["target"]): reason="TARGET"
                elif t-pos["entry_ms"]>=c["max_hold_minutes"]*60000: reason="TIME"
            if reason:
                pos["exit_requested"]=reason
                qty=dec(pos["qty"]); fill=q["bid"]*(1-slip)
                if valid(qty,fill,q["ref"],f) and qty<=q["bidqty"]:
                    sellfee=qty*fill*fee; proceeds=qty*fill-sellfee
                    net=proceeds-dec(pos["cost"]); cash+=proceeds
                    s["trades"].append({**pos,"exit":str(fill),"exit_ms":t,"exit_time":time_ist(t),"sell_fee":str(sellfee),"net":str(net),"net_inr":float(net*fx),"reason":reason})
                    log(s,t,"SELL_PAPER",f"{reason}; net INR {net*fx:+.2f}",pos["symbol"])
                    s["position"]=None; s["cash"]=str(cash); s["last_exit"]=t
                else: log(s,t,"EXIT_BLOCKED","Minimum notional, size, or book depth; retry later",pos["symbol"])
    if s["position"] and not stale:
        p=s["position"]; q=data[p["symbol"]]["quote"]; p["mark"]=str(dec(p["qty"])*q["bid"]*(1-slip)*(1-fee))
    eq=(cash+dec(s["position"]["mark"]) if s["position"] else cash)*fx
    s["peak_inr"]=max(s["peak_inr"],float(eq))
    s["max_dd"]=max(s["max_dd"],s["peak_inr"]-float(eq))
    if s["max_dd"]>=c["max_drawdown_inr"]: s["halt"]=True
    today=[x for x in s["trades"] if day(x["exit_ms"])==day(t)]
    today_net=sum((dec(x["net"]) for x in today),D(0))
    entries=sum(day(x["entry_ms"])==day(t) for x in s["trades"])+int(bool(s["position"] and day(s["position"]["entry_ms"])==day(t)))
    risk=min(dec(c["risk_inr"])/fx,dec(c["daily_loss_inr"])/fx+min(D(0),today_net))
    diagnostics=[]; candidates=[]
    for sym in c["symbols"]:
        if sym not in data:
            diagnostics.append(dict(symbol=sym,status=errors.get(sym,"Missing"),matches=[],volume_usdt=None))
            continue
        rec=data[sym]; a=rec["features"]; q=rec["quote"]; f=rec["rules"]; end=a["candle_end"]
        fresh=end>s["last_candles"].get(sym,0) and 0<=t-end<=c["max_signal_age_seconds"]*1000 and 0<=t-rec["observed"]<=90000
        s["last_candles"][sym]=max(end,s["last_candles"].get(sym,0))
        spread=(q["ask"]-q["bid"])/((q["ask"]+q["bid"])/2)*100
        p,reason=plan(c,cash,q,f,a["atr"],max(D(0),risk))
        if not fresh: status="Candle already seen or stale"
        elif rec["volume"]<dec(c["min_quote_volume_usdt"]): status="Low 24h volume"
        elif spread>dec(c["max_spread_pct"]): status="Wide spread"
        elif not a["matches"]: status="No technical signal"
        elif pos or s["position"]: status="Position occupied or just closed"
        elif s["halt"]: status="Drawdown halt"
        elif policy is not None and not policy.get("enabled"): status="Validation gate: no qualified strategy"
        elif policy is not None and s["recovery_streak"]<2: status="Schedule recovery: need two timely observations"
        elif policy is not None and not strategy_selection(a,policy)[0]: status=strategy_selection(a,policy)[1]
        elif entries>=c["max_daily_entries"] or risk<=0: status="Daily risk or entry cap"
        elif t-s["last_exit"]<c["cooldown_minutes"]*60000: status="Cooldown"
        else:
            status=reason
            if p:
                names=strategy_selection(a,policy)[0] if policy is not None else a["matches"]
                score=rank(a,names,policy,p) if policy is not None else (len(names),a["rvol"])
                candidates.append((score,sym,p,names))
        diagnostics.append(dict(symbol=sym,status=status,matches=a["matches"],volume_usdt=float(rec["volume"]),
                                price=float(q["bid"]),rsi=a["rsi"],ema9=a["ema9"],ema21=a["ema21"],macd=a["macd"],hist=a["hist"],atr=a["atr"],rvol=a["rvol"],min_notional=float(f["minN"]),funding_check=reason,spread_pct=float(spread)))
        if fresh: log(s,t,"SCAN",status+" | "+", ".join(a["matches"]),sym)
    if candidates:
        _,sym,p,matches=max(candidates,key=lambda x:(x[0],x[1]))
        p.update(symbol=sym,strategies=matches,entry_ms=t,entry_time=time_ist(t),id=len(s["trades"])+1)
        q=data[sym]["quote"]; p["mark"]=str(dec(p["qty"])*q["bid"]*(1-slip)*(1-fee))
        cash-=dec(p["cost"]); s["position"]=p; s["cash"]=str(cash)
        log(s,t,"BUY_PAPER","; ".join(matches),sym)
        for d in diagnostics:
            if d["status"]=="Eligible": d["status"]="Virtual entry" if d["symbol"]==sym else "Lower ranked signal"
    if cash<0: raise RuntimeError("Negative cash")
    eq=(cash+(dec(s["position"]["mark"]) if s["position"] else D(0)))*fx
    s["peak_inr"]=max(s["peak_inr"],float(eq)); s["max_dd"]=max(s["max_dd"],s["peak_inr"]-float(eq))
    if s["max_dd"]>=c["max_drawdown_inr"]: s["halt"]=True
    s["equity"].append(dict(time=time_ist(t),inr=float(eq),stale=stale))
    return s,diagnostics

def metrics(c,s):
    fee,slip,fx=costs(c)
    eq=(dec(s["cash"])+(dec(s["position"]["mark"]) if s["position"] else D(0)))*fx
    fees=sum((dec(x["buy_fee"])+dec(x["sell_fee"]) for x in s["trades"]),D(0))
    if s["position"]: fees+=dec(s["position"]["buy_fee"])
    n=len(s["trades"])
    return dict(start_inr=c["capital_inr"],cash_inr=float(dec(s["cash"])*fx),equity_inr=float(eq),net_inr=float(eq-dec(c["capital_inr"])),
      realized_inr=float(realized(s)*fx),fees_inr=float(fees*fx),closed=n,win_pct=100*sum(dec(x["net"])>0 for x in s["trades"])/n if n else None,
      max_drawdown_inr=s["max_dd"],gaps=s["gaps"],engine_version=s.get("engine_version","3.1"),recovery_streak=s.get("recovery_streak"),validated_strategies=s.get("validation_enabled"),position=s["position"]["symbol"] if s["position"] else None,halt=s["halt"],
      last_observation=time_ist(s["last_poll"]) if s["last_poll"] else None,stale_mark=s["equity"][-1]["stale"] if s["equity"] else False)
