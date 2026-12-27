"""Read-only public Binance spot market data; no authenticated operations."""
import json, math, time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D, ROUND_FLOOR, ROUND_CEILING
from urllib.parse import urlencode
from urllib.request import Request, urlopen

BASE = "https://data-api.binance.vision"
INTERVAL = 300000
ALLOWED = {"time", "exchangeInfo", "klines", "ticker/bookTicker", "ticker/24hr", "avgPrice"}

def get(endpoint, **params):
    if endpoint not in ALLOWED:
        raise ValueError("Public market data only")
    url = BASE + "/api/v3/" + endpoint + "?" + urlencode(params)
    req = Request(url, method="GET", headers={"Accept":"application/json","User-Agent":"TradeMind-Paper-Lab/3.2","Cache-Control":"no-cache"})
    with urlopen(req, timeout=12) as response:
        if not response.geturl().startswith(BASE + "/api/v3/"):
            raise ValueError("Unexpected redirect")
        return json.load(response)

def dec(x):
    d = D(str(x))
    if not d.is_finite():
        raise ValueError("Non-finite number")
    return d

def floor_step(q, step):
    return (q / step).to_integral_value(rounding=ROUND_FLOOR) * step

def ceil_step(q, step):
    return (q / step).to_integral_value(rounding=ROUND_CEILING) * step

def parse_rules(obj):
    if obj["status"] != "TRADING" or not obj.get("isSpotTradingAllowed") or "MARKET" not in obj["orderTypes"]:
        raise ValueError("Spot market unavailable")
    filters = {f["filterType"]:f for f in obj["filters"]}
    lots = [filters[k] for k in ("LOT_SIZE","MARKET_LOT_SIZE") if k in filters]
    if "LOT_SIZE" not in filters:
        raise ValueError("Missing lot filter")
    steps = [dec(f["stepSize"]) for f in lots if dec(f["stepSize"]) > 0]
    scale = 10 ** max(0, *[-s.as_tuple().exponent for s in steps])
    step = D(math.lcm(*(int(s*scale) for s in steps))) / scale
    lo = max([step] + [dec(f["minQty"]) for f in lots])
    hi = min(dec(f["maxQty"]) for f in lots if dec(f["maxQty"]) > 0)
    mins, maxs = [], []
    for name in ("MIN_NOTIONAL","NOTIONAL"):
        f = filters.get(name, {})
        if f.get("applyToMarket") or f.get("applyMinToMarket"):
            mins.append(dec(f["minNotional"]))
        if f.get("applyMaxToMarket"):
            maxs.append(dec(f["maxNotional"]))
    if not mins or max(mins) <= 0 or step <= 0 or hi < lo:
        raise ValueError("Unsupported market filters")
    return dict(step=step, lo=lo, hi=hi, minN=max(mins), maxN=min(maxs) if maxs else D("Infinity"))

def valid(qty, price, ref, rules):
    return qty > 0 and rules["lo"] <= qty <= rules["hi"] and qty % rules["step"] == 0 and qty*min(price,ref) >= rules["minN"] and qty*max(price,ref) <= rules["maxN"]

def bars(raw, now):
    result = []
    for r in raw:
        t = int(r[0])
        if int(r[6]) >= now:
            continue
        if t % INTERVAL or int(r[6]) != t+INTERVAL-1:
            raise ValueError("Bad candle timestamps")
        o,h,l,c,v = map(float,r[1:6])
        if not all(map(math.isfinite,(o,h,l,c,v))) or min(o,h,l,c)<=0 or h<max(o,l,c) or l>min(o,h,c) or v<0:
            raise ValueError("Bad OHLCV")
        result.append((t,o,h,l,c,v))
    if len(result)<100 or any(b[0]-a[0]!=INTERVAL for a,b in zip(result,result[1:])):
        raise ValueError("Missing/duplicate candles")
    return result

def ema(xs, alpha):
    out = [xs[0]]
    for x in xs[1:]:
        out.append(alpha*x+(1-alpha)*out[-1])
    return out

def indicators(rows):
    c = [r[4] for r in rows]
    e9,e21,e12,e26 = [ema(c,2/(n+1)) for n in (9,21,12,26)]
    macd = [a-b for a,b in zip(e12,e26)]
    sig = ema(macd,2/10)
    hist = [a-b for a,b in zip(macd,sig)]
    delta = [b-a for a,b in zip(c,c[1:])]
    up = ema([max(0,x) for x in delta],1/14)
    dn = ema([max(0,-x) for x in delta],1/14)
    rsi = [100*u/(u+d) if u+d else 50 for u,d in zip(up,dn)]
    tr = [max(r[2]-r[3],abs(r[2]-p[4]),abs(r[3]-p[4])) for p,r in zip(rows,rows[1:])]
    atr = ema(tr,1/14)[-1]
    v = sum(r[5] for r in rows[-21:-1])/20
    rv = rows[-1][5]/v if v else 0
    high = max(r[2] for r in rows[-21:-1])
    matches = []
    if e9[-1]>e21[-1] and c[-1]>e9[-1] and 50<=rsi[-1]<=70 and hist[-1]>0 and rv>=1.2:
        matches.append("EMA trend")
    if c[-1]>high and 50<=rsi[-1]<=78 and ev_ok(e9,e21) and rv>=1.5 and hist[-1]>0:
        matches.append("Volume breakout")
    if e9[-1]>e21[-1] and rows[-1][3]<=e9[-1] and c[-1]>e9[-1] and c[-1]>rows[-1][1] and 45<=rsi[-1]<=68 and rv>=0.9:
        matches.append("Trend pullback")
    if rsi[-2]<35<=rsi[-1] and c[-1]>c[-2] and hist[-1]>hist[-2] and c[-1]>e21[-1]*0.97 and rv>=1.0:
        matches.append("RSI recovery")
    return dict(close=c[-1],ema9=e9[-1],ema21=e21[-1],rsi=rsi[-1],macd=macd[-1],hist=hist[-1],atr=atr,rvol=rv,matches=matches,candle_end=rows[-1][0]+INTERVAL)

def ev_ok(e9,e21):
    return e9[-1]>e21[-1]

def fetch(symbols):
    packed = json.dumps(symbols,separators=(",",":"))
    start = time.monotonic()
    server = int(get("time")["serverTime"])
    if abs(server-int(time.time()*1000))>120000:
        raise ValueError("Exchange clock stale relative to runner")
    now = lambda: server+int((time.monotonic()-start)*1000)
    info = {x["symbol"]:x for x in get("exchangeInfo",symbols=packed)["symbols"]}
    volumes = {x["symbol"]:dec(x["quoteVolume"]) for x in get("ticker/24hr",symbols=packed)}
    def one(symbol):
        try:
            rules = parse_rules(info[symbol])
            raw = get("klines",symbol=symbol,interval="5m",limit=250)
            closed = bars(raw,now())
            features = indicators(closed)
            ref = get("avgPrice",symbol=symbol)
            book = get("ticker/bookTicker",symbol=symbol)
            if book["symbol"] != symbol:
                raise ValueError("Symbol mismatch")
            quote = dict(bid=dec(book["bidPrice"]),ask=dec(book["askPrice"]),bidqty=dec(book["bidQty"]),askqty=dec(book["askQty"]),ref=dec(ref["price"]))
            if min(quote.values())<=0 or quote["bid"]>quote["ask"]:
                raise ValueError("Invalid book")
            return symbol,dict(rules=rules,features=features,quote=quote,volume=volumes[symbol],observed=now(),recent=closed),None
        except Exception as exc:
            return symbol,None,type(exc).__name__+": "+str(exc)[:200]
    data, errors = {}, {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        for symbol,record,error in pool.map(one,symbols):
            if error: errors[symbol]=error
            else: data[symbol]=record
    if not data:
        raise RuntimeError("No usable Binance pairs: "+str(errors))
    return now(),data,errors
