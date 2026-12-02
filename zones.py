"""Supply/Demand zones + bias + shifting (app.py ke analyze() aur shift_analysis() ka port, bina pandas ke)."""
from datetime import datetime, time as dt_time, timedelta, timezone

NEAR_K = 10
SHIFT_FRAC = 0.4
IST = timezone(timedelta(hours=5, minutes=30))


def fs(x):
    x = float(x)
    return int(x) if x == int(x) else round(x, 2)


def strength(score):
    return "Strong" if score >= 70 else "Medium" if score >= 45 else "Weak"


def analyze(rows, spot, pts_supply=0.0, pts_demand=0.0):
    d = sorted(rows, key=lambda r: r["strike"])
    ks = [r["strike"] for r in d]
    diffs = [b - a for a, b in zip(ks, ks[1:]) if b - a > 0]
    step = min(diffs) if diffs else 50.0

    def width(v):
        w = float(v) if v and v > 0 else spot * 0.0006
        return max(round(w) if w >= 1 else round(w, 2), 0.01)
    wside = {"supply": width(pts_supply), "demand": width(pts_demand)}
    colmax = {c: max(max(r[c] for r in d), 1.0) for c in ("call_oi", "put_oi", "call_vol", "put_vol")}
    chgmax = {"call": max(max(abs(r["call_oi_chg"]) for r in d), 1.0),
              "put": max(max(abs(r["put_oi_chg"]) for r in d), 1.0)}
    atm_k = min(ks, key=lambda k: abs(k - spot))

    def make_zone(basis, side, rank, row):
        c = "call" if side == "supply" else "put"
        col = f"{c}_{'vol' if basis == 'vol' else 'oi'}"
        k = float(row["strike"])
        pct = row[col] / colmax[col] * 100
        chg = row[f"{c}_oi_chg"]
        wz = wside[side]
        sh = max(-1.0, min(1.0, chg / chgmax[c])) * wz * SHIFT_FRAC   # naya OI -> zone spot ki taraf khisakta hai
        ctr = k - sh if side == "supply" else k + sh
        lo, hi = round(ctr - wz / 2, 2), round(ctr + wz / 2, 2)
        dist = (lo - spot) if side == "supply" else (spot - hi)
        return {"basis": basis, "side": side, "rank": rank, "strike": fs(k), "pct": round(pct, 1),
                "strength": strength(pct), "oi": row[f"{c}_oi"], "vol": row[f"{c}_vol"], "chg": chg,
                "fresh": chg > 0, "low": lo, "high": hi, "width": wz, "shift": round(ctr - k, 2),
                "dist": round(dist, 1)}

    sets = {"oi": {"supply": [], "demand": []}, "vol": {"supply": [], "demand": []}}
    for basis in ("vol", "oi"):
        for side in ("supply", "demand"):
            col = ("call_" if side == "supply" else "put_") + ("vol" if basis == "vol" else "oi")
            pool = [r for r in d if (r["strike"] >= spot - step if side == "supply" else r["strike"] <= spot + step) and r[col] > 0]
            if not pool:
                continue
            if side == "supply":
                near = [r for r in pool if atm_k <= r["strike"] <= atm_k + NEAR_K * step]
            else:
                near = [r for r in pool if atm_k - NEAR_K * step <= r["strike"] <= atm_k + step]
            near = near or pool
            first = max(near, key=lambda r: r[col])
            if side == "demand":   # ATM ke 3 strike ke andar 75%+ mazboot wala sabse paas
                strong = [r for r in near if abs(r["strike"] - atm_k) <= 3 * step and r[col] >= 0.75 * colmax[col]]
                if strong:
                    first = min(strong, key=lambda r: abs(r["strike"] - atm_k))
            out = [make_zone(basis, side, 1, first)]
            k1, lim = first["strike"], 10 * step
            if side == "supply":
                cand = [r for r in pool if k1 < r["strike"] <= k1 + lim]
            else:
                cand = [r for r in pool if k1 - lim <= r["strike"] < k1]
            cand = [r for r in cand if r[col] >= 0.6 * colmax[col]]
            for rk, r in enumerate(sorted(cand, key=lambda r: -r[col]), start=2):
                out.append(make_zone(basis, side, rk, r))
            sets[basis][side] = out

    supply = (sets["oi"]["supply"] or sets["vol"]["supply"] or [None])[0]
    demand = (sets["oi"]["demand"] or sets["vol"]["demand"] or [None])[0]

    pain = [(s, sum(r["call_oi"] * max(s - r["strike"], 0) + r["put_oi"] * max(r["strike"] - s, 0) for r in d)) for s in ks]
    max_pain = min(pain, key=lambda x: x[1])[0]
    tc, tp = sum(r["call_oi"] for r in d), sum(r["put_oi"] for r in d)
    pcr = tp / max(tc, 1)
    chg_c, chg_p = sum(r["call_oi_chg"] for r in d), sum(r["put_oi_chg"] for r in d)

    pts, why = 0, []
    if pcr >= 1.2: pts += 2; why.append(f"PCR {pcr:.2f} (>1.2) - Put writing zyada, bullish 🟢")
    elif pcr >= 1.0: pts += 1; why.append(f"PCR {pcr:.2f} - halka bullish")
    elif pcr <= 0.7: pts -= 2; why.append(f"PCR {pcr:.2f} (<0.7) - Call writing zyada, bearish 🔴")
    else: pts -= 1; why.append(f"PCR {pcr:.2f} - halka bearish")
    if chg_p > chg_c: pts += 1; why.append("Put OI addition Call se zyada - support ban raha hai 🟢")
    else: pts -= 1; why.append("Call OI addition Put se zyada - resistance ban raha hai 🔴")
    if spot < max_pain: pts += 1; why.append(f"Spot Max Pain ({fs(max_pain)}) se niche - upar kheench sakta hai 🟢")
    elif spot > max_pain: pts -= 1; why.append(f"Spot Max Pain ({fs(max_pain)}) se upar - niche kheench sakta hai 🔴")
    if supply:
        if supply["fresh"]: pts -= 1; why.append(f"Resistance {supply['strike']} par naya Call writing - mazboot 🔴")
        else: pts += 1; why.append(f"Resistance {supply['strike']} par Call unwinding - kamzor 🟢")
    if demand:
        if demand["fresh"]: pts += 1; why.append(f"Support {demand['strike']} par naya Put writing - mazboot 🟢")
        else: pts -= 1; why.append(f"Support {demand['strike']} par Put unwinding - kamzor 🔴")
    if supply and demand:
        ds, dr = spot - demand["strike"], supply["strike"] - spot
        if ds < dr: pts += 1; why.append("Spot support ke zyada paas hai 🟢")
        elif dr < ds: pts -= 1; why.append("Spot resistance ke zyada paas hai 🔴")
    bias = "BULLISH 🟢" if pts >= 3 else "BEARISH 🔴" if pts <= -3 else "SIDEWAYS / RANGE-BOUND 🟡"
    return {"zones": sets, "supply": supply, "demand": demand, "bias": bias, "points": pts,
            "reasons": why, "step": step, "zone_width": wside}


def parse_hist(candles):
    """Upstox candles [time,o,h,l,c,vol,oi] -> [(time, vol, oi)] purane se naye."""
    out = []
    for c in candles:
        t = datetime.fromisoformat(c[0]).astimezone(IST).time()
        out.append((t, float(c[5] or 0), float(c[6] or 0)))
    out.sort(key=lambda x: x[0])
    return out


def shift_analysis(view, hist, cutoff):
    """view: chain rows (strike, call_key, put_key); hist: {key: parse_hist()}; cutoff: dt_time."""
    recs = []
    for r in view:
        for side, kk in (("call", "call_key"), ("put", "put_key")):
            h = hist.get(r.get(kk))
            if not h:
                continue
            before, after = [x for x in h if x[0] < cutoff], [x for x in h if x[0] >= cutoff]
            oi_now = h[-1][2]
            oi_b = before[-1][2] if before else (after[0][2] if after else None)
            if oi_b is None:
                continue
            recs.append({"side": side, "strike": fs(r["strike"]), "vb": sum(x[1] for x in before),
                         "va": sum(x[1] for x in after), "chg": oi_now - oi_b})
    out = {}
    for side in ("call", "put"):
        x = [r for r in recs if r["side"] == side]
        if not x:
            out[side] = None
            continue
        vb = max(x, key=lambda r: r["vb"])
        va = [(r["strike"], r["va"]) for r in sorted(x, key=lambda r: -r["va"])[:2] if r["va"] > 0]
        oa = [(r["strike"], r["chg"]) for r in sorted([r for r in x if r["chg"] > 0], key=lambda r: -r["chg"])[:2]]
        oc = min(x, key=lambda r: r["chg"])
        if len(va) > 1 and va[1][1] < 0.25 * va[0][1]: va = va[:1]
        if len(oa) > 1 and oa[1][1] < 0.25 * oa[0][1]: oa = oa[:1]
        out[side] = {"vol_before_top": [vb["strike"], vb["vb"]] if vb["vb"] > 0 else None,
                     "vol_after_top": [list(t) for t in va], "oi_add_top": [list(t) for t in oa],
                     "oi_cut_top": [oc["strike"], oc["chg"]] if oc["chg"] < 0 else None}
    return out
