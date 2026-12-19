import json
from pathlib import Path
import requests

SCRIP_MASTER_URL = (
    "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
)
OUTPUT_FILE = Path("nse_tokens.json")


def main():
  print("Downloading Angel One Scrip Master...")
  resp = requests.get(SCRIP_MASTER_URL, timeout=30)
  resp.raise_for_status()
  rows = resp.json()

  tokens = []
  for row in rows:
    if row.get("exch_seg") != "NSE":
      continue
    trading_symbol = str(row.get("symbol", "")).strip()
    if not trading_symbol.endswith("-EQ"):
      continue
    token = str(row.get("token", "")).strip()
    if not token:
      continue

    tokens.append({
        "symbol": trading_symbol[:-3],
        "trading_symbol": trading_symbol,
        "exchange": "NSE",
        "token": token,
    })

  tokens.sort(key=lambda x: x["symbol"])
  OUTPUT_FILE.write_text(json.dumps(tokens, indent=2), encoding="utf-8")
  print(f"Done! Saved {len(tokens)} NSE stocks to {OUTPUT_FILE.resolve()}")


if __name__ == "__main__":
  main()