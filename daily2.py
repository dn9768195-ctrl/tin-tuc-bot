import html
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import requests

from bot import (
    DEFAULT_CITY,
    DELAY_BETWEEN,
    FORECAST_URL,
    GEO_URL,
    MAX_STATE,
    UPDATE_WINDOW_MINUTES,
    VN_TZ,
    WEATHER_DESC,
    WEEKDAYS,
    collect_candidates,
    ensure_utf8_output,
    format_item,
    load_keys,
    pack_messages,
    pick_diverse,
    tg_send,
)

STATE_FILE = Path("state2.json")
DOMESTIC_PER_RUN = 3
FOREIGN_PER_RUN = 3
# báo quốc tế đăng ít hơn báo trong nước -> lấy bài trong 12 giờ, mỗi bài chỉ đăng 1 lần
FOREIGN_MAX_AGE_HOURS = 12
MAX_TITLE_LEN = 120

SPORTS_FEEDS = [
    ("https://tuoitre.vn/rss/the-thao.rss", False),
    ("https://thanhnien.vn/rss/the-thao.rss", False),
    ("https://dantri.com.vn/rss/the-thao.rss", False),
    ("https://vietnamnet.vn/rss/the-thao.rss", False),
]

FOREIGN_SPORTS_FEEDS = [
    "https://feeds.bbci.co.uk/sport/rss.xml",
    "https://feeds.bbci.co.uk/sport/football/rss.xml",
    "https://www.theguardian.com/football/rss",
    "https://www.skysports.com/rss/12040",
]

FOREIGN_NAMES = {
    "bbc.co.uk": "BBC Sport",
    "bbc.com": "BBC Sport",
    "theguardian.com": "The Guardian",
    "espn.com": "ESPN",
    "skysports.com": "Sky Sports",
}

TRANS_URL = "https://clients5.google.com/translate_a/t"
MYMEMORY_URL = "https://api.mymemory.translated.net/get"

GOLD_URL = "https://api.btmc.vn/api/BTMCAPI/getpricebtmc?key=3kd8ub1llcg9t45hnoh8hmn7t5hc6hv9c7"
XAU_URL = "https://api.gold-api.com/price/XAU"
VCB_API = "https://www.vietcombank.com.vn/api/exchangerates?date={date}"
ER_URL = "https://open.er-api.com/v6/latest/USD"

GOLD_LABELS = {
    "VÀNG MIẾNG SJC (Vàng SJC)": "Vàng miếng SJC",
    "NHẪN TRÒN TRƠN (Vàng Rồng Thăng Long)": "Vàng nhẫn BTMC",
}
# GitHub Actions (Azure) không kết nối được api.btmc.vn -> dự phòng webgia.com
WEBGIA_SJC_URL = "https://webgia.com/gia-vang/sjc/"
WEBGIA_BTMC_URL = "https://webgia.com/gia-vang/bao-tin-minh-chau/"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
FX_CODES = [("USD", "USD"), ("EUR", "EUR"), ("JPY", "JPY"), ("CNY", "CNY")]

PLAIN_HEADERS = {"User-Agent": "TelegramNewsBot/1.0 (RSS reader)", "Accept": "*/*"}


def load_state():
    return load_keys(STATE_FILE)


def save_state(keys):
    keys = keys[-MAX_STATE:]
    STATE_FILE.write_text(json.dumps(keys, ensure_ascii=False, indent=1), encoding="utf-8")


def get_weather(city):
    try:
        geo = requests.get(
            GEO_URL,
            params={"name": city, "count": 1, "language": "vi", "format": "json"},
            headers=PLAIN_HEADERS,
            timeout=15,
        )
        geo.raise_for_status()
        results = geo.json().get("results") or []
        if not results:
            print(f"[WARN] Không tìm thấy thành phố {city!r}")
            return None
        loc = results[0]
        resp = requests.get(
            FORECAST_URL,
            params={
                "latitude": loc["latitude"],
                "longitude": loc["longitude"],
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "timezone": "Asia/Ho_Chi_Minh",
                "forecast_days": 2,
            },
            headers=PLAIN_HEADERS,
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        cur = data.get("current") or {}
        daily = data.get("daily") or {}
        if cur.get("temperature_2m") is None:
            return None
        days = []
        dates = daily.get("time") or []
        for i in range(len(dates)):
            def pick(key):
                vals = daily.get(key) or []
                return vals[i] if i < len(vals) else None

            days.append(
                {
                    "date": dates[i],
                    "code": pick("weather_code"),
                    "tmax": pick("temperature_2m_max"),
                    "tmin": pick("temperature_2m_min"),
                    "rain": pick("precipitation_probability_max"),
                }
            )
        return {
            "name": loc.get("name") or city,
            "temp": cur.get("temperature_2m"),
            "feels": cur.get("apparent_temperature"),
            "humidity": cur.get("relative_humidity_2m"),
            "wind": cur.get("wind_speed_10m"),
            "code": cur.get("weather_code"),
            "days": days,
        }
    except Exception as exc:
        print(f"[WARN] Không lấy được thời tiết: {exc}")
        return None


def format_weather(now, w):
    if not w:
        return "<b>THỜI TIẾT</b>\n(Không lấy được thông tin thời tiết hôm nay.)"
    place = html.escape(w["name"], quote=False)
    lines = [f"<b>THỜI TIẾT — {place}</b>"]
    cur = f"Bây giờ: {round(w['temp'])}°C"
    desc = WEATHER_DESC.get(w["code"])
    if desc:
        cur += f", {desc}"
    extra = []
    if w.get("feels") is not None:
        extra.append(f"cảm giác như {round(w['feels'])}°C")
    if w.get("humidity") is not None:
        extra.append(f"độ ẩm {round(w['humidity'])}%")
    if w.get("wind") is not None:
        extra.append(f"gió {round(w['wind'])} km/h")
    if extra:
        cur += f" ({', '.join(extra)})"
    lines.append(cur + ".")
    labels = ["Hôm nay", "Ngày mai"]
    for i, d in enumerate(w.get("days") or []):
        label = labels[i] if i < len(labels) else d["date"]
        parts = []
        ddesc = WEATHER_DESC.get(d.get("code"))
        if ddesc:
            parts.append(ddesc)
        if d.get("tmin") is not None and d.get("tmax") is not None:
            parts.append(f"{round(d['tmin'])}–{round(d['tmax'])}°C")
        if d.get("rain") is not None:
            parts.append(f"khả năng mưa {round(d['rain'])}%")
        try:
            dd = datetime.strptime(d["date"], "%Y-%m-%d")
            day_txt = f"{label} ({dd:%d/%m})"
        except Exception:
            day_txt = label
        if parts:
            lines.append(f"{day_txt}: " + ", ".join(parts) + ".")
    lines.append("Nguồn thời tiết: Open-Meteo.com")
    return "\n".join(lines)


def trieu(vnd_str):
    # BTMC trả đồng/chỉ (13050000) -> "130,5" triệu đồng/lượng (1 lượng = 10 chỉ)
    try:
        return f"{int(float(vnd_str)) / 100_000:.1f}".replace(".", ",")
    except Exception:
        return None


def get_gold():
    result = {"items": [], "xau": None, "time": None}
    try:
        resp = requests.get(GOLD_URL, headers=PLAIN_HEADERS, timeout=20)
        resp.raise_for_status()
        rows = (resp.json().get("DataList") or {}).get("Data") or []
    except Exception as exc:
        print(f"[WARN] Không lấy được giá vàng BTMC: {exc}")
        rows = []
    best = {}
    for r in rows:
        nkey = next((k for k in r if k.startswith("@n_")), None)
        if not nkey:
            continue
        label = GOLD_LABELS.get(str(r.get(nkey) or "").strip())
        if not label:
            continue
        idx = nkey[3:]
        raw_date = str(r.get("@d_" + idx) or "").strip()
        try:
            stamp = datetime.strptime(raw_date, "%d/%m/%Y %H:%M")
        except ValueError:
            continue
        buy = trieu(r.get("@pb_" + idx))
        sell = trieu(r.get("@ps_" + idx))
        if not buy or not sell:
            continue
        if label not in best or stamp > best[label]["stamp"]:
            best[label] = {"label": label, "buy": buy, "sell": sell, "stamp": stamp}
    for label in GOLD_LABELS.values():
        if label in best:
            g = best[label]
            result["items"].append({"label": g["label"], "buy": g["buy"], "sell": g["sell"]})
            if result["time"] is None or g["stamp"] > result["time"]:
                result["time"] = g["stamp"]
    if not result["items"]:
        wg = get_gold_webgia()
        if wg["items"]:
            print(f"[INFO] Lấy giá vàng trong nước từ webgia.com ({len(wg['items'])} mức giá)")
            result["items"] = wg["items"]
            result["time"] = wg["time"]
    try:
        x = requests.get(XAU_URL, headers=PLAIN_HEADERS, timeout=15)
        x.raise_for_status()
        price = x.json().get("price")
        if price:
            result["xau"] = f"{float(price):,.0f}".replace(",", ".")
    except Exception as exc:
        print(f"[WARN] Không lấy được giá vàng thế giới: {exc}")
    return result


def webgia_rows(url):
    resp = requests.get(url, headers={"User-Agent": BROWSER_UA}, timeout=20)
    resp.raise_for_status()
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", resp.text, flags=re.S | re.I):
        cells = [
            html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
            for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S | re.I)
        ]
        if cells:
            rows.append(cells)
    stamp = None
    m = re.search(r"Cập nhật lúc (\d{1,2}:\d{2}):\d{2} (\d{2}/\d{2}/\d{4})", resp.text)
    if m:
        try:
            stamp = datetime.strptime(f"{m.group(1)} {m.group(2)}", "%H:%M %d/%m/%Y")
        except ValueError:
            pass
    return rows, stamp


def trieu_chi(raw):
    # webgia ghi đồng/chỉ ("13.200.000") -> "132,0" triệu đồng/lượng
    digits = re.sub(r"[^0-9]", "", raw or "")
    if not digits:
        return None
    return f"{int(digits) / 100_000:.1f}".replace(".", ",")


def webgia_pick(rows, target):
    for cells in rows:
        if target in cells:
            i = cells.index(target)
            if i + 2 < len(cells):
                buy = trieu_chi(cells[i + 1])
                sell = trieu_chi(cells[i + 2])
                if buy and sell:
                    return buy, sell
    return None


def get_gold_webgia():
    result = {"items": [], "time": None}
    targets = [
        (WEBGIA_SJC_URL, "Vàng SJC 1L, 10L, 1KG", "Vàng miếng SJC"),
        (WEBGIA_BTMC_URL, "Nhẫn tròn trơn 999.9 (24k)", "Vàng nhẫn BTMC"),
    ]
    for url, target, label in targets:
        try:
            rows, stamp = webgia_rows(url)
        except Exception as exc:
            print(f"[WARN] Không lấy được webgia {url}: {exc}")
            continue
        picked = webgia_pick(rows, target)
        if not picked:
            print(f"[WARN] Không tìm thấy '{target}' trên webgia")
            continue
        result["items"].append({"label": label, "buy": picked[0], "sell": picked[1]})
        if stamp and (result["time"] is None or stamp > result["time"]):
            result["time"] = stamp
    return result


def fmt_vnd(raw):
    try:
        val = float(str(raw).replace(",", ""))
    except Exception:
        return None
    if val >= 1000:
        return f"{val:,.0f}".replace(",", ".")
    return f"{val:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def get_fx():
    result = {"rows": [], "time": None, "note": None}
    try:
        url = VCB_API.format(date=datetime.now(VN_TZ).strftime("%d/%m/%Y"))
        resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        raw_dt = str(data.get("UpdatedDate") or "").strip()
        try:
            dt = datetime.fromisoformat(raw_dt)
            if dt.tzinfo is not None:
                dt = dt.astimezone(VN_TZ)
            result["time"] = dt.strftime("%H:%M ngày %d/%m")
        except ValueError:
            pass
        table = {str(it.get("currencyCode") or "").upper(): it for it in (data.get("Data") or [])}
        for code, label in FX_CODES:
            e = table.get(code) or {}
            buy_raw = e.get("cash") if e.get("cash") not in (None, "-", "") else e.get("transfer")
            sell_raw = e.get("sell")
            buy = fmt_vnd(buy_raw) if buy_raw not in (None, "-", "") else None
            sell = fmt_vnd(sell_raw) if sell_raw not in (None, "-", "") else None
            if buy and sell:
                result["rows"].append({"code": label, "buy": buy, "sell": sell})
        if result["rows"]:
            return result
    except Exception as exc:
        print(f"[WARN] Không lấy được tỷ giá Vietcombank: {exc}")
    try:
        resp = requests.get(ER_URL, headers=PLAIN_HEADERS, timeout=20)
        resp.raise_for_status()
        vnd = (resp.json().get("rates") or {}).get("VND")
        if vnd:
            result["rows"] = [{"code": "USD", "buy": f"{float(vnd):,.0f}".replace(",", "."), "sell": ""}]
            result["note"] = "Nguồn dự phòng: open.er-api.com"
    except Exception as exc:
        print(f"[WARN] Không lấy được tỷ giá dự phòng: {exc}")
    return result


def format_market(gold, fx):
    lines = ["<b>GIÁ VÀNG &amp; TỶ GIÁ</b>"]
    lines.append("")
    if gold.get("items"):
        lines.append("<b>Giá vàng</b>")
        for g in gold["items"]:
            lines.append(f"{g['label']}: mua {g['buy']} – bán {g['sell']} triệu đồng/lượng")
        if gold.get("xau"):
            lines.append(f"Vàng thế giới: {gold['xau']} USD/oz")
        if gold.get("time"):
            lines.append(f"(Cập nhật lúc {gold['time']:%H:%M ngày %d/%m})")
    else:
        lines.append("(Không lấy được giá vàng trong nước hôm nay.)")
        if gold.get("xau"):
            lines.append(f"Vàng thế giới: {gold['xau']} USD/oz")
    lines.append("")
    if fx.get("rows"):
        lines.append("<b>Tỷ giá Vietcombank</b>")
        for r in fx["rows"]:
            if r.get("sell"):
                lines.append(f"{r['code']}: mua {r['buy']} – bán {r['sell']}")
            else:
                lines.append(f"{r['code']}: {r['buy']}")
        if fx.get("time"):
            lines.append(f"(Cập nhật lúc {fx['time']})")
        if fx.get("note"):
            lines.append(fx["note"])
    else:
        lines.append("(Không lấy được tỷ giá hôm nay.)")
    return "\n".join(lines)


def shorten(text, limit=MAX_TITLE_LEN):
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(",;:- ")
    return cut + "…"


def translate_vi(text):
    # clients5 (Google): miễn phí, không cần khoá; lỗi thì thử MyMemory
    try:
        resp = requests.get(
            TRANS_URL,
            params={"client": "dict-chrome-ex", "sl": "en", "tl": "vi", "q": text},
            headers=PLAIN_HEADERS,
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list) and data:
            if isinstance(data[0], list):
                out = "".join(str(part[0]) for part in data[0] if part)
            else:
                out = str(data[0])
            out = " ".join(out.split())
            if out:
                return out
    except Exception as exc:
        print(f"[WARN] Dịch Google lỗi: {exc}")
    try:
        resp = requests.get(
            MYMEMORY_URL,
            params={"q": text, "langpair": "en|vi"},
            headers=PLAIN_HEADERS,
            timeout=20,
        )
        resp.raise_for_status()
        out = " ".join(str((resp.json().get("responseData") or {}).get("translatedText") or "").split())
        if out:
            return out
    except Exception as exc:
        print(f"[WARN] Dịch MyMemory lỗi: {exc}")
    return None


def foreign_name(link):
    host = (urlsplit(link).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    for domain, name in FOREIGN_NAMES.items():
        if host == domain or host.endswith("." + domain):
            return name
    return host or "Tin quốc tế"


def main():
    ensure_utf8_output()
    token = os.environ.get("BOT2_TOKEN", "").strip()
    chat_id = os.environ.get("BOT2_CHAT_ID", "").strip()
    dry_run = os.environ.get("DRY_RUN", "").strip().lower() in ("1", "true", "yes")
    city = os.environ.get("WEATHER_CITY", "").strip() or DEFAULT_CITY

    if not dry_run and (not token or not chat_id):
        print("[ERROR] Thiếu biến môi trường BOT2_TOKEN hoặc BOT2_CHAT_ID")
        sys.exit(1)

    state = load_state()
    known = set(state)
    now = datetime.now(VN_TZ)
    window_hours = UPDATE_WINDOW_MINUTES / 60

    ok_dom, dom_cands = collect_candidates(SPORTS_FEEDS, known, max_age_hours=window_hours)
    domestic = pick_diverse(dom_cands, DOMESTIC_PER_RUN)
    print(f"Feed thể thao trong nước: {ok_dom}/{len(SPORTS_FEEDS)} → {len(dom_cands)} bài mới, chọn {len(domestic)}")

    foreign_feeds = [(u, False) for u in FOREIGN_SPORTS_FEEDS]
    ok_for, for_cands = collect_candidates(foreign_feeds, known, max_age_hours=FOREIGN_MAX_AGE_HOURS)
    foreign_picked = pick_diverse(for_cands, FOREIGN_PER_RUN, max_per_source=1)
    print(f"Feed thể thao quốc tế: {ok_for}/{len(foreign_feeds)} → {len(for_cands)} bài mới, chọn {len(foreign_picked)}")
    for item in foreign_picked:
        link = item["link"].split("?", 1)[0].split("#", 1)[0]
        item["link"] = link
        vi = translate_vi(item["title"])
        if vi:
            item["title"] = shorten(vi)
            print(f"Đã dịch: {item['title']}")
        else:
            item["title"] = shorten(item["title"])
            print(f"[WARN] Không dịch được, giữ tiêu đề gốc: {item['title']}")
        item["source"] = foreign_name(link) + " (dịch)"

    weather = get_weather(city)
    if weather is None:
        print(f"[WARN] Không lấy được thời tiết cho {city!r}")
    gold = get_gold()
    fx = get_fx()

    blocks = [
        {
            "text": f"<b>BẢN TIN MỖI NGÀY</b>\n{WEEKDAYS[now.weekday()]}, {now:%d/%m/%Y} — {now:%H:%M}\n\n"
            + format_weather(now, weather),
            "kind": "weather",
        },
        {"text": format_market(gold, fx), "kind": "market"},
    ]
    if domestic:
        blocks.append({"text": f"<b>{len(domestic)} tin thể thao trong nước</b>", "kind": "header"})
        for i, item in enumerate(domestic, 1):
            blocks.append({"text": format_item(i, item), "kind": "item", "key": item["key"], "item": item})
    if foreign_picked:
        blocks.append(
            {
                "text": f"<b>{len(foreign_picked)} tin thể thao quốc tế</b>\n(báo nước ngoài, dịch ngắn gọn)",
                "kind": "header",
            }
        )
        for i, item in enumerate(foreign_picked, 1):
            blocks.append({"text": format_item(i, item), "kind": "item", "key": item["key"], "item": item})

    parts = pack_messages(blocks)
    if dry_run:
        for n, part in enumerate(parts, 1):
            print("\n" + "-" * 30 + f" [tin nhắn {n}]")
            print("\n\n".join(b["text"] for b in part))
        print(f"\n[DRY_RUN] Sẽ gửi {len(parts)} tin nhắn; không gọi Telegram, không ghi state2.json")
        return

    sent = 0
    posted = 0
    total = len(domestic) + len(foreign_picked)
    for n, part in enumerate(parts, 1):
        text = "\n\n".join(b["text"] for b in part)
        if tg_send(token, chat_id, text):
            sent += 1
            print(f"[{n}/{len(parts)}] Đã đăng tin nhắn ({len(text)} ký tự)")
            for b in part:
                if b["kind"] == "item":
                    state.append(b["key"])
                    posted += 1
                    print(f"   {b['item']['title']} ({b['item']['source']})")
        else:
            print(f"[{n}/{len(parts)}] Gửi thất bại")
        if n < len(parts):
            time.sleep(DELAY_BETWEEN)

    save_state(state)
    print(f"Hoàn tất: gửi {sent}/{len(parts)} tin nhắn, {posted}/{total} bài thể thao, state lưu {min(len(state), MAX_STATE)} link")


if __name__ == "__main__":
    main()
