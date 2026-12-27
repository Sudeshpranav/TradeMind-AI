"""One bounded forward-test observation; persistence is committed by the runner."""
import argparse, csv, json, os, time
from pathlib import Path
from hashlib import sha256
from datetime import datetime
from html import escape
from market import fetch
from engine import canonical, new, process, metrics, config_id
from quality import POLICY_VERSION, STRATEGIES

ROOT=Path(__file__).resolve().parent
DATA=ROOT/"data"

def atomic(path, raw):
    temp=path.with_suffix(path.suffix+".tmp")
    temp.write_bytes(raw)
    os.replace(temp,path)

def load(c):
    p=DATA/"state.json"
    if not p.exists(): return new(c)
    wrapper=json.loads(p.read_text())
    s=wrapper["state"]
    if sha256(canonical(s)).hexdigest()!=wrapper["sha256"]:
        raise ValueError("State integrity failure: restore a previous verified Git revision")
    if s["config_id"]!=new(c)["config_id"]:
        raise ValueError("State/config mismatch")
    return s

def save(s):
    atomic(DATA/"state.json",canonical(dict(state=s,sha256=sha256(canonical(s)).hexdigest())))

def write_csv(path, records, keys):
    temp=path.with_suffix(".tmp")
    with temp.open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=keys,extrasaction="ignore")
        writer.writeheader()
        for r in records: writer.writerow(r)
    os.replace(temp,path)

def dashboard(c,s,diagnostics):
    m=metrics(c,s)
    atomic(DATA/"summary.json",json.dumps(m,indent=2).encode())
    atomic(DATA/"scanner.json",json.dumps(diagnostics,indent=2).encode())
    write_csv(DATA/"trades.csv",s["trades"],["id","symbol","strategies","entry_time","exit_time","qty","entry","exit","stop","target","buy_fee","sell_fee","net_inr","reason"])
    write_csv(DATA/"events.csv",s["events"],["time","symbol","action","detail"])
    write_csv(DATA/"equity.csv",s["equity"],["time","inr","stale"])
    values=[c["capital_inr"]]+[x["inr"] for x in s["equity"]]
    low=min(values)-0.1; high=max(values)+0.1
    points=" ".join(f"{55+i*815/max(1,len(values)-1):.1f},{205-(value-low)*155/(high-low):.1f}" for i,value in enumerate(values))
    if len(values)==1: points+=" 870,127.5"
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 245"><rect width="900" height="245" rx="12" fill="#111827"/><text x="55" y="27" fill="#e2e8f0" font-size="18" font-family="sans-serif">Virtual marked equity (INR)</text><path d="M55 50H870 M55 127.5H870 M55 205H870" stroke="#374151" fill="none"/><text x="5" y="55" fill="#94a3b8" font-size="11">{high:.2f}</text><text x="5" y="209" fill="#94a3b8" font-size="11">{low:.2f}</text><polyline points="{points}" stroke="#34d399" stroke-width="2.5" fill="none"/><text x="55" y="230" fill="#94a3b8" font-size="12">Start</text><text x="810" y="230" fill="#94a3b8" font-size="12">Latest</text></svg>'
    atomic(DATA/"equity.svg",svg.encode())
    def fmt(v): return "—" if v is None else f"{v:.2f}" if isinstance(v,float) else str(v)
    def cell(v): return str(v).replace("|","\\|").replace("\n"," ")
    lines=["# TradeMind AI V3.2 — Paper performance","","> Virtual money only. Fees/slippage modeled, INR conversion fixed. No real orders. Delays can miss both stops and targets.","",
           f"Last observation (IST): **{m['last_observation'] or 'Awaiting first observation'}**","",
           "| Metric | Value |","|---|---:|"]+[f"| {k.replace('_',' ').title()} | {fmt(v)} |" for k,v in m.items()]
    lines+=["","![Equity chart](equity.svg)","","[V4 bot comparison](v4/dashboard.md) · [Historical validation report](validation.json) · New entries require validated strategies and timely observations.","","## Latest market scan","","| Pair | Status | Strategies | RSI | RVOL | Min USDT | Capital / risk check |","|---|---|---|---:|---:|---:|---|"]
    for d in diagnostics:
        lines.append("| "+" | ".join(map(cell,[d["symbol"],d["status"],", ".join(d["matches"]) or "—",fmt(d.get("rsi")),fmt(d.get("rvol")),fmt(d.get("min_notional")),d.get("funding_check","—")]))+" |")
    lines+=["","## Recent virtual trades","","| Pair | Exit | Strategy | Net INR |","|---|---|---|---:|"]
    for x in reversed(s["trades"][-20:]):
        lines.append(f"| {x['symbol']} | {x['reason']} | {', '.join(x['strategies'])} | {x['net_inr']:+.2f} |")
    if not s["trades"]: lines.append("| — | No exits yet | — | — |")
    lines+=["","[Trades CSV](trades.csv) · [Events CSV](events.csv) · [Equity CSV](equity.csv) · [Summary JSON](summary.json) · [Scanner JSON](scanner.json)",""]
    atomic(DATA/"dashboard.md","\n".join(lines).encode())

def load_policy(c):
    # Fail closed for missing or incompatible validation, but continue managing
    # any existing virtual position. The report never changes the ledger cash.
    try:
        p=json.loads((DATA/"validation.json").read_text())
        if p.get("version")!=POLICY_VERSION or p.get("config_id")!=config_id(c): raise ValueError("Validation version/config mismatch")
        e=p.get("enabled",{})
        if not isinstance(e,dict) or any(n not in STRATEGIES or not isinstance(v,(int,float)) or not v>0 for n,v in e.items()): raise ValueError("Invalid validation weights")
        return p
    except (OSError,ValueError,TypeError) as exc:
        print("Validation unavailable; new entries disabled:",exc)
        return {"enabled":{}}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--probe",action="store_true",help="Market data test only, no ledger writes")
    parser.add_argument("--init",action="store_true",help="Initial empty dashboard only; refuses to overwrite state")
    parser.add_argument("--check-expiry",action="store_true",help="Exit 10 when experiment is expired")
    args=parser.parse_args()
    c=json.loads((ROOT/"config.json").read_text())
    DATA.mkdir(exist_ok=True)
    s=load(c)
    expired=bool(time.time()>=datetime.fromisoformat(c["trial_deadline_utc"]).timestamp() or (s["started"] and int(time.time()*1000)-s["started"]>=c["trial_days"]*86400000))
    if args.check_expiry: return 10 if expired else 0
    if args.init:
        if (DATA/"state.json").exists(): raise ValueError("Existing state")
        dashboard(c,s,[]); return 0
    if expired and not args.probe:
        print("Trial ended; no further paper fills."); return 10
    t,data,errors=fetch(c["symbols"])
    print("LIVE public Binance GET probe:",len(data),"/",len(c["symbols"]),"usable pairs",errors,flush=True)
    if args.probe:
        for symbol,d in data.items():
            print(symbol,"volume",d["volume"],"min",d["rules"]["minN"],"candle",d["features"]["candle_end"])
        return 0 if not errors else 1
    if t<=s["last_poll"]: raise ValueError("Duplicate or backwards market clock")
    s,diagnostics=process(c,s,t,data,errors,policy=load_policy(c))
    save(s); dashboard(c,s,diagnostics)
    from v4.arena import observe
    arena=observe(c,t,data,errors,DATA/"v4")
    print("V4 paper arena:",json.dumps(arena))
    print(json.dumps(metrics(c,s),indent=2))
    return 0

if __name__=="__main__": raise SystemExit(main())
