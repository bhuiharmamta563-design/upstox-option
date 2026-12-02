"""Veer Zone Web - FastAPI backend (Upstox data) + static HTML frontend.
Run: uvicorn main:app --host 0.0.0.0 --port 8000
Env: UPSTOX_ACCESS_TOKEN (roz naya)
"""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, time as dt_time
from urllib.parse import quote

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import zones as Z

load_dotenv()
TOKEN = os.getenv("UPSTOX_ACCESS_TOKEN", "")
H = lambda: {"Accept": "application/json", "Authorization": f"Bearer {TOKEN}"}
BASE = "https://api.upstox.com/v2"

INDEXES = {
    "Nifty 50": "NSE_INDEX|Nifty 50", "Bank Nifty": "NSE_INDEX|Nifty Bank",
    "Fin Nifty": "NSE_INDEX|Nifty Fin Service", "Midcap Nifty": "NSE_INDEX|NIFTY MID SELECT",
    "Nifty Next 50": "NSE_INDEX|Nifty Next 50", "Sensex": "BSE_INDEX|SENSEX", "Bankex": "BSE_INDEX|BANKEX",
}
STOCKS = ["RELIANCE", "TATAPOWER", "TATASTEEL", "TMPV", "HDFCBANK", "ICICIBANK", "SBIN", "INFY", "TCS",
          "AXISBANK", "KOTAKBANK", "ITC", "LT", "BHARTIARTL", "MARUTI", "BAJFINANCE", "ADANIENT", "ADANIPORTS",
          "WIPRO", "HINDUNILVR", "SUNPHARMA", "M&M", "ONGC", "COALINDIA", "VEDL", "JSWSTEEL", "HINDALCO",
          "NTPC", "POWERGRID", "BANKBARODA", "PNB", "TITAN", "DLF", "HCLTECH", "TECHM", "INDUSINDBK"]

app = FastAPI(title="Veer Zone Web")
_stock_keys = {}


def enc(k):
    return quote(k, safe="")


def get(url, **kw):
    if not TOKEN:
        raise HTTPException(500, "UPSTOX_ACCESS_TOKEN set nahi hai")
    try:
        r = requests.get(url, headers=H(), timeout=20, **kw)
        data = r.json()
    except Exception as e:
        raise HTTPException(502, f"Upstox se connect nahi hua: {str(e)[:120]}")
    if data.get("status") != "success":
        errs = data.get("errors") or []
        msg = data.get("message") or (errs[0].get("message") if errs and isinstance(errs[0], dict) else "unknown")
        raise HTTPException(r.status_code if r.status_code >= 400 else 502, f"Upstox: {msg}")
    return data


@app.get("/api/instruments")
def instruments():
    return {"indexes": INDEXES, "stocks": STOCKS}


@app.get("/api/resolve")
def resolve(symbol: str):
    s = symbol.upper().strip()
    if s in _stock_keys:
        return {"key": _stock_keys[s]}
    d = get(f"{BASE}/instruments/search", params={"query": s, "exchanges": "NSE", "segments": "EQ", "records": 10})
    items = [i for i in d.get("data", []) if i.get("instrument_type") == "EQ"]
    exact = [i for i in items if str(i.get("trading_symbol", "")).upper() == s]
    hit = (exact or items or [None])[0]
    if not hit:
        raise HTTPException(404, f"{s} nahi mila")
    _stock_keys[s] = hit["instrument_key"]
    return {"key": hit["instrument_key"]}


@app.get("/api/expiries")
def expiries(key: str):
    d = get(f"{BASE}/option/contract?instrument_key={enc(key)}")
    exp = sorted({i["expiry"] for i in d.get("data", []) if i.get("expiry")})
    out = [e for e in exp if e >= str(date.today())]
    if not out:
        raise HTTPException(404, "Is instrument ki expiry list khali hai")
    return {"expiries": out}


def max_pain(rows):
    best, best_loss = None, None
    for t in rows:
        k = t["strike"]
        loss = sum(r["call_oi"] * max(0, k - r["strike"]) + r["put_oi"] * max(0, r["strike"] - k) for r in rows)
        if best_loss is None or loss < best_loss:
            best, best_loss = k, loss
    return best


@app.get("/api/chain")
def chain(key: str, expiry: str, n: int = 10, zs: float = 0, zd: float = 0):
    d = get(f"{BASE}/option/chain?instrument_key={enc(key)}&expiry_date={expiry}")
    rows, spot = [], 0
    for it in d.get("data", []):
        spot = it.get("underlying_spot_price") or spot
        c, p = it.get("call_options") or {}, it.get("put_options") or {}
        cm, pm = c.get("market_data") or {}, p.get("market_data") or {}
        cg, pg = c.get("option_greeks") or {}, p.get("option_greeks") or {}
        rows.append({
            "strike": it.get("strike_price"),
            "call_vol": cm.get("volume", 0), "call_oi": cm.get("oi", 0),
            "call_oi_chg": cm.get("oi", 0) - cm.get("prev_oi", 0),
            "call_iv": cg.get("iv", 0), "call_ltp": cm.get("ltp", 0),
            "put_ltp": pm.get("ltp", 0), "put_iv": pg.get("iv", 0),
            "put_oi": pm.get("oi", 0), "put_oi_chg": pm.get("oi", 0) - pm.get("prev_oi", 0),
            "put_vol": pm.get("volume", 0),
            "call_key": c.get("instrument_key"), "put_key": p.get("instrument_key"),
        })
    rows = [r for r in rows if r["strike"] is not None]
    rows.sort(key=lambda r: r["strike"])
    if not rows:
        raise HTTPException(404, "Option chain khali aayi")
    tc, tp = sum(r["call_oi"] for r in rows), sum(r["put_oi"] for r in rows)
    mp = max_pain(rows)
    atm_i = min(range(len(rows)), key=lambda i: abs(rows[i]["strike"] - spot))
    view = rows[max(0, atm_i - n): atm_i + n + 1]
    top = lambda f, k: [r["strike"] for r in sorted(view, key=lambda r: -r[f])[:k]]
    poi = max(view, key=lambda r: r["call_oi"] + r["put_oi"])["strike"]
    ana = Z.analyze(rows, spot, zs, zd)
    return {
        "ana": ana,
        "spot": spot, "atm": rows[atm_i]["strike"], "rows": view,
        "pcr": round(tp / tc, 2) if tc else None, "max_pain": mp,
        "poi": poi, "top_call_oi": top("call_oi", 3), "top_put_oi": top("put_oi", 3),
        "fresh_call": max(view, key=lambda r: r["call_oi_chg"])["strike"],
        "fresh_put": max(view, key=lambda r: r["put_oi_chg"])["strike"],
    }


@app.get("/api/candles")
def candles(key: str):
    d = get(f"{BASE}/historical-candle/intraday/{enc(key)}/1minute")
    cs = (d.get("data") or {}).get("candles") or []
    out = [{"t": c[0], "o": c[1], "h": c[2], "l": c[3], "c": c[4]} for c in reversed(cs)]
    return {"candles": out[-150:]}


@app.get("/api/shift")
def shift(key: str, expiry: str, n: int = 10, cutoff: str = "09:16"):
    """Cutoff se pehle/baad volume aur OI kahan shift hua (har option ki 1-min history se)."""
    try:
        hh, mm = cutoff.split(":")
        cut = dt_time(int(hh), int(mm))
    except Exception:
        raise HTTPException(400, "cutoff HH:MM mein do")
    c = chain(key, expiry, n)
    keys = [k for r in c["rows"] for k in (r["call_key"], r["put_key"]) if k]
    if not keys:
        raise HTTPException(404, "Option ke instrument key nahi mile")

    def one(k):
        try:
            d = get(f"{BASE}/historical-candle/intraday/{enc(k)}/1minute")
            cs = (d.get("data") or {}).get("candles") or []
            return k, Z.parse_hist(cs) if cs else None
        except Exception:
            return k, None
    with ThreadPoolExecutor(max_workers=6) as ex:
        hist = {k: h for k, h in ex.map(one, keys) if h}
    if not hist:
        raise HTTPException(502, "Option ki aaj ki history nahi aayi (market band ho sakta hai)")
    res = Z.shift_analysis(c["rows"], hist, cut)
    res.update({"cut": cutoff, "n_ok": len(hist), "n_all": len(keys)})
    return res


app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")


@app.get("/")
def home():
    return FileResponse(os.path.join(os.path.dirname(__file__), "static", "index.html"))
