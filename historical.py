"""Fetch closed public historical bars; reproducible cutoff precedes live trial."""
import argparse, json, hashlib, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from market import get, parse_rules, bars, INTERVAL
DAYS=14
WARMUP=288
# First V3.1 observation was 1798297875156 ms; exclude its forming candle.
END=1798297800000
START=END-DAYS*86400000
BEGIN=START-WARMUP*INTERVAL

def download(c):
    infos=get("exchangeInfo",symbols=json.dumps(c["symbols"],separators=(",",":")))
    rules={x["symbol"]:{k:str(v) for k,v in parse_rules(x).items()} for x in infos["symbols"]}
    def one(sym):
        data=[]; t=BEGIN
        while t<END:
            try: chunk=get("klines",symbol=sym,interval="5m",startTime=t,endTime=END-1,limit=1000)
            except Exception:
                time.sleep(2); chunk=get("klines",symbol=sym,interval="5m",startTime=t,endTime=END-1,limit=1000)
            if not chunk or int(chunk[0][0])!=t: raise ValueError("History gap "+sym+str(t))
            data.extend(chunk);t=int(chunk[-1][0])+INTERVAL
        parsed=bars(data,END)
        if len(parsed)!=(END-BEGIN)//INTERVAL or parsed[0][0]!=BEGIN or parsed[-1][0]!=END-INTERVAL: raise ValueError("Incomplete history "+sym)
        return sym, [list(r)+[float(raw[7])] for r,raw in zip(parsed,data)]
    with ThreadPoolExecutor(max_workers=5) as pool: rows=dict(pool.map(one,c["symbols"]))
    return dict(begin=BEGIN,start=START,end=END,rules=rules,rows=rows,source="Binance public spot klines; fee and spread assumptions; current filters used as proxy")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--output",default="history.json");a=p.parse_args()
    c=json.loads(Path("config.json").read_text());d=download(c)
    blob=json.dumps(d,separators=(",",":"),allow_nan=False).encode()
    Path(a.output).write_bytes(blob)
    print("Fetched",sum(map(len,d["rows"].values())),"closed bars; SHA256",hashlib.sha256(blob).hexdigest())
