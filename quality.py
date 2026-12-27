"""Static quality thresholds fixed before calibration/holdout evaluation."""
STRATEGIES=("EMA trend","Volume breakout","Trend pullback","RSI recovery")
POLICY_VERSION="3.2-quality-v1"
MIN_TRADES=10

def quality(a):
    if not a.get("matches"): return False,"No technical signal"
    if not a.get("close",0)>0: return False,"Missing close"
    atr_pct=100*a["atr"]/a["close"]
    if not .06<=atr_pct<=.8: return False,"ATR outside 0.06–0.8% band"
    if a["close"]<a["ema21"] or a["ema9"]<=a["ema21"]: return False,"Weak trend"
    if a["rvol"]<1.1: return False,"Relative volume below 1.1"
    return True,"Quality pass"

def strategy_selection(a,policy):
    valid,reason=quality(a)
    if not valid:return [],reason
    enabled=policy.get("enabled",{})
    names=[x for x in a["matches"] if x in enabled]
    if not names:return [],"No historically qualified strategy"
    return names,"Quality and validation pass"

def rank(a,names,policy,p):
    return (max(policy["enabled"][n] for n in names),len(names),p["rr"],a["rvol"])
