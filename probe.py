import sys
import time
import urllib.parse

import requests

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
}
GOLD = "https://api.btmc.vn/api/BTMCAPI/getpricebtmc?key=3kd8ub1llcg9t45hnoh8hmn7t5hc6hv9c7"

TESTS = [
    ("btmc", GOLD),
    ("btmc_via_btmcvn", GOLD.replace("api.btmc.vn", "btmc.vn")),
    ("sjc", "https://sjc.com.vn/GoldPrice/Services/PriceService.ashx"),
    ("webgia", "https://webgia.com/gia-vang/"),
    ("codetabs_proxy", "https://api.codetabs.com/v1/proxy?quest=" + urllib.parse.quote(GOLD, safe="")),
    ("allorigins", "https://api.allorigins.win/raw?url=" + urllib.parse.quote(GOLD, safe="")),
    ("jina", "https://r.jina.ai/" + GOLD),
    ("vapi_sjc", "https://vapi.vnappmob.com/api/v2/gold/sjc"),
    ("xau", "https://api.gold-api.com/price/XAU"),
    ("vcb", "https://www.vietcombank.com.vn/api/exchangerates?date=19/12/2026"),
]

for name, url in TESTS:
    t = time.time()
    try:
        r = requests.get(url, headers=UA, timeout=15)
        txt = r.content.decode("utf-8", "replace")
        print(f"[PROBE] {name}: {r.status_code} {len(r.content)}B {time.time() - t:.1f}s :: {' '.join(txt[:120].split())}")
    except Exception as exc:
        print(f"[PROBE] {name}: ERR {type(exc).__name__} {' '.join(str(exc)[:120].split())}")
