import json
from pathlib import Path
import pyotp
from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from SmartApi import SmartConnect

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- ANGEL ONE CREDENTIALS ---
API_KEY = "vRDtTLgH"
CLIENT_CODE = "AAAB833727"
MPIN = "8583"
TOTP_SECRET = "5LYTCEJPWBD4N4XQUG6WMQBLLA"
# -----------------------------

TOKENS_FILE = Path(__file__).parent / "nse_tokens.json"
MAX_SCAN = 100  # Keep moderate to respect Angel One rate limits

smart_api = None
STOCK_UNIVERSE = []


def load_tokens():
    global STOCK_UNIVERSE
    if STOCK_UNIVERSE:
        return STOCK_UNIVERSE
    if not TOKENS_FILE.exists():
        raise FileNotFoundError("nse_tokens.json not found. Run fetch_tokens.py first.")
    STOCK_UNIVERSE = json.loads(TOKENS_FILE.read_text(encoding="utf-8"))[:MAX_SCAN]
    return STOCK_UNIVERSE


def get_client():
    global smart_api
    if smart_api is not None:
        return smart_api
    client = SmartConnect(api_key=API_KEY)
    totp = pyotp.TOTP(TOTP_SECRET).now()
    session = client.generateSession(CLIENT_CODE, MPIN, totp)
    if not session.get("status"):
        raise RuntimeError(f"Angel One login failed: {session}")
    smart_api = client
    return smart_api


def build_plan(item: dict, data: dict, mode: str, price_split: float):
    ltp = float(data.get("ltp", 0) or 0)
    if ltp <= 0:
        return None

    prev_close = float(data.get("close", ltp) or ltp)
    high = float(data.get("high", ltp) or ltp)
    low = float(data.get("low", ltp) or ltp)

    pct = ((ltp - prev_close) / prev_close * 100) if prev_close else 0.0
    span = max(high - low, 0.01)
    range_pos = (ltp - low) / span
    score = int(max(50, min(99, 75 + pct * 3 + (range_pos - 0.5) * 20)))

    side = "BUY" if pct >= 0 else "SELL"
    bucket = "LOW" if ltp < price_split else "HIGH"

    if mode == "swing":
        sl_m, tp1_m, tp2_m = (0.92, 1.25, 1.50) if side == "BUY" else (1.08, 0.75, 0.50)
        when_tag = "ACCUMULATE" if side == "BUY" else "EXIT / SHORT"
    else:
        sl_m, tp1_m, tp2_m = (0.992, 1.012, 1.024) if side == "BUY" else (1.008, 0.988, 0.976)
        near_edge = ((high - ltp) / ltp < 0.0025) if side == "BUY" else ((ltp - low) / ltp < 0.0025)
        when_tag = ("WAIT / HIGH" if near_edge else "BUY NOW") if side == "BUY" else ("WAIT / LOW" if near_edge else "SELL NOW")

    return {
        "symbol": item["symbol"],
        "side": side,
        "bucket": bucket,
        "buildup": "LONG BUILD-UP" if side == "BUY" else "SHORT BUILD-UP",
        "score": score,
        "ltp": round(ltp, 2),
        "pct": round(pct, 2),
        "whenTag": when_tag,
        "trigger": round(ltp, 2),
        "sl": round(ltp * sl_m, 2),
        "tp1": round(ltp * tp1_m, 2),
        "tp2": round(ltp * tp2_m, 2),
    }


@app.get("/api/live-top4")
def live_top4(
    mode: str = Query("intraday", pattern="^(intraday|swing)$"),
    price_split: float = Query(500.0, gt=0),
):
    client = get_client()
    universe = load_tokens()

    low_buy, high_buy, top_sell = [], [], []
    scanned = 0

    for item in universe:
        try:
            res = client.ltpData(item["exchange"], item["trading_symbol"], item["token"])
            data = (res or {}).get("data") or {}
            plan = build_plan(item, data, mode=mode, price_split=price_split)
            if not plan:
                continue
            scanned += 1
            if plan["side"] == "BUY":
                (low_buy if plan["bucket"] == "LOW" else high_buy).append(plan)
            else:
                top_sell.append(plan)
        except Exception:
            continue

    return {
        "source": "angel_one",
        "mode": mode,
        "price_split": price_split,
        "scanned_stocks": scanned,
        "low_price_top4_buy": sorted(low_buy, key=lambda x: x["score"], reverse=True)[:4],
        "high_price_top4_buy": sorted(high_buy, key=lambda x: x["score"], reverse=True)[:4],
        "top4_sell": sorted(top_sell, key=lambda x: x["score"], reverse=True)[:4],
    }