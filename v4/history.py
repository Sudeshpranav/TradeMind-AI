"""Extend an earlier verified public candle export up to current closed bar."""
import argparse,json,hashlib,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from market import get,bars,parse_rules,INTERVAL
def extend(old,c,end=None):
    if end is None:end=int(get("time")["serverTime"])//INTERVAL*INTERVAL
    start=end-14*86400000;begin=start-288*INTERVAL
    infos=get("exchangeInfo",symbols=json.dumps(c["symbols"],separators=(",",":")))
    rules={x["symbol"]:{k:str(v) for k,v in parse_rules(x).items()} for x in infos["symbols"]}
    def one(sym):
        rows=list(old["rows"].get(sym,[])) if old else []
        if rows and rows[0][0]>begin:rows=[]
        t=rows[-1][0]+INTERVAL if rows else begin
        while t<end:
            chunk=get("klines",symbol=sym,interval="5m",startTime=t,endTime=end-1,limit=1000)
            if not chunk or int(chunk[0][0])!=t:raise ValueError("Missing candles "+sym)
            for r in chunk:
                if int(r[6])!=int(r[0])+INTERVAL-1 or int(r[6])>=end:raise ValueError("Unclosed candle "+sym)
                rows.append([int(r[0]),*map(float,r[1:6]),float(r[7])])
            t=int(chunk[-1][0])+INTERVAL
        rows=[r for r in rows if begin<=r[0]<end]
        if len(rows)!=(end-begin)//INTERVAL or rows[0][0]!=begin or any(b[0]-a[0]!=INTERVAL for a,b in zip(rows,rows[1:])):raise ValueError("Incomplete history "+sym)
        if any(min(r[1:5])<=0 or r[2]<max(r[1],r[3],r[4]) or r[3]>min(r[1],r[2],r[4]) or min(r[5:])<0 for r in rows):raise ValueError("Bad OHLC "+sym)
        return sym,rows
    with ThreadPoolExecutor(max_workers=5) as pool:rows=dict(pool.map(one,c["symbols"]))
    return dict(begin=begin,start=start,end=end,rules=rules,rows=rows,source="Binance public closed spot candles, current exchange filters used as historical proxy")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--previous");p.add_argument("--out",required=True);a=p.parse_args()
    old=json.loads(Path(a.previous).read_text()) if a.previous else None
    c=json.loads(Path("config.json").read_text());d=extend(old,c);raw=json.dumps(d,separators=(",",":"),allow_nan=False).encode();Path(a.out).write_bytes(raw)
    print("Downloaded/verified",sum(map(len,d["rows"].values())),"bars; end",d["end"],"SHA",hashlib.sha256(raw).hexdigest(),flush=True)
