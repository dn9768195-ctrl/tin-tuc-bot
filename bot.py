import html
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

import feedparser
import requests

STATE_FILE = Path("state.json")
BREAKING_STATE_FILE = Path("breaking_state.json")
MAX_STATE = 1000
PER_CATEGORY = 5
MAX_AGE_HOURS = 48
DELAY_BETWEEN = 3
VN_TZ = timezone(timedelta(hours=7))
DEFAULT_CITY = "Hà Nội"

GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]

WEATHER_DESC = {
    0: "trời quang",
    1: "chủ yếu quang đãng",
    2: "có mây một phần",
    3: "nhiều mây",
    45: "có sương mù",
    48: "sương mù đông kết",
    51: "mưa phùn nhẹ",
    53: "mưa phùn vừa",
    55: "mưa phùn dày",
    56: "mưa phùn băng nhẹ",
    57: "mưa phùn băng dày",
    61: "mưa nhỏ",
    63: "mưa vừa",
    65: "mưa to",
    66: "mưa băng nhẹ",
    67: "mưa băng nặng",
    71: "tuyết rơi nhẹ",
    73: "tuyết rơi vừa",
    75: "tuyết rơi dày",
    77: "hạt tuyết",
    80: "mưa rào nhẹ",
    81: "mưa rào vừa",
    82: "mưa rào dữ dội",
    85: "mưa tuyết nhẹ",
    86: "mưa tuyết nặng",
    95: "giông",
    96: "giông kèm mưa đá nhỏ",
    99: "giông kèm mưa đá lớn",
}

# (url, chỉ nhận bài có từ khoá AI?) — ai.rss là chuyên mục AI riêng nên không cần lọc
AI_FEEDS = [
    ("https://vnexpress.net/rss/ai.rss", False),
    ("https://tuoitre.vn/rss/cong-nghe.rss", True),
    ("https://thanhnien.vn/rss/cong-nghe.rss", True),
    ("https://vov.vn/rss/cong-nghe.rss", True),
    ("https://dantri.com.vn/rss/cong-nghe.rss", True),
]

POLITICS_FEEDS = [
    ("https://vnexpress.net/rss/thoi-su.rss", False),
    ("https://vnexpress.net/rss/phap-luat.rss", False),
    ("https://tuoitre.vn/rss/thoi-su.rss", False),
    ("https://tuoitre.vn/rss/phap-luat.rss", False),
    ("https://thanhnien.vn/rss/thoi-su.rss", False),
    ("https://vov.vn/rss/chinh-tri.rss", False),
    ("https://vov.vn/rss/phap-luat.rss", False),
    ("https://dantri.com.vn/rss/thoi-su.rss", False),
    ("https://dantri.com.vn/rss/phap-luat.rss", False),
    ("https://nhandan.vn/rss/chinhtri.rss", False),
]

SOURCE_NAMES = {
    "vnexpress.net": "VnExpress",
    "tuoitre.vn": "Tuổi Trẻ",
    "thanhnien.vn": "Thanh Niên",
    "vietnamnet.vn": "VietNamNet",
    "dantri.com.vn": "Dân Trí",
    "vov.vn": "VOV",
    "nhandan.vn": "Nhân Dân",
}

AI_WORD_RE = re.compile(r"\bAI\b")
AI_KEYWORDS = [
    "trí tuệ nhân tạo",
    "chatgpt",
    "openai",
    "gemini",
    "copilot",
    "chatbot",
    "học máy",
    "mô hình ngôn ngữ",
    "deepseek",
    "anthropic",
    "nvidia",
    "robot",
    "tự hành",
    "apple intelligence",
    "llm",
]

# UA bot trung tính: vov.vn trả 403 nếu UA giả trình duyệt
HEADERS = {
    "User-Agent": "TelegramNewsBot/1.0 (RSS reader)",
    "Accept": "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5",
}

UTC_MIN = datetime.min.replace(tzinfo=timezone.utc)


def ensure_utf8_output():
    # Console Windows mặc định cp1252 -> tránh lỗi khi in tiếng Việt
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def norm_link(url):
    try:
        parts = urlsplit(url.strip())
        host = (parts.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        return f"{host}{parts.path.rstrip('/')}"
    except Exception:
        return url.strip()


def load_keys(path):
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[WARN] Không đọc được {path.name} ({exc}), coi như rỗng")
        return []
    if isinstance(data, dict):
        data = list(data.keys())
    if isinstance(data, list):
        return [norm_link(str(x)) for x in data if str(x).strip()]
    return []


def load_state():
    return load_keys(STATE_FILE)


def save_state(keys):
    keys = keys[-MAX_STATE:]
    STATE_FILE.write_text(json.dumps(keys, ensure_ascii=False, indent=1), encoding="utf-8")


def fetch_feed(url):
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
    except requests.RequestException as exc:
        print(f"[WARN] Bỏ qua feed {url}: {exc}")
        return None
    try:
        parsed = feedparser.parse(resp.content)
    except Exception as exc:
        print(f"[WARN] Bỏ qua feed {url}: lỗi parse ({exc})")
        return None
    if not parsed.entries:
        print(f"[WARN] Bỏ qua feed {url}: không có bài nào (không phải RSS?)")
        return None
    return parsed


def source_name(feed_url, parsed):
    host = (urlsplit(feed_url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    for domain, name in SOURCE_NAMES.items():
        if host == domain or host.endswith("." + domain):
            return name
    title = str((parsed.get("feed") or {}).get("title") or "").strip()
    return title or host or "Tin tức"


def is_ai_title(title):
    if AI_WORD_RE.search(title):
        return True
    low = title.lower()
    return any(k in low for k in AI_KEYWORDS)


def entry_time(entry):
    for key in ("published_parsed", "updated_parsed"):
        st = entry.get(key)
        if st:
            try:
                return datetime(*st[:6], tzinfo=timezone.utc)
            except Exception:
                pass
    for key in ("published", "updated"):
        raw = entry.get(key)
        if not raw:
            continue
        raw = str(raw).strip()
        try:
            dt = parsedate_to_datetime(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except Exception:
            pass
        # Tuổi Trẻ: "12/18/2026 7:34:00 PM" (giờ VN, không có múi giờ)
        try:
            return datetime.strptime(raw, "%m/%d/%Y %I:%M:%S %p").replace(tzinfo=VN_TZ)
        except ValueError:
            pass
    return None


def collect_candidates(feeds, known):
    cutoff = datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
    candidates = []
    seen = set()
    ok_feeds = 0

    for feed_url, need_ai in feeds:
        parsed = fetch_feed(feed_url)
        if parsed is None:
            continue
        ok_feeds += 1
        source = source_name(feed_url, parsed)
        for entry in parsed.entries:
            link = str(entry.get("link") or "").strip()
            title = " ".join(html.unescape(str(entry.get("title") or "")).split())
            if not link or not title:
                continue
            if not link.startswith(("http://", "https://")):
                continue
            key = norm_link(link)
            if key in known or key in seen:
                continue
            if need_ai and not is_ai_title(title):
                continue
            published = entry_time(entry)
            if published is not None and published < cutoff:
                continue
            seen.add(key)
            candidates.append(
                {"key": key, "link": link, "title": title, "source": source, "published": published}
            )

    candidates.sort(key=lambda c: c["published"] or UTC_MIN, reverse=True)
    return ok_feeds, candidates


def pick_diverse(candidates, limit, max_per_source=2):
    # tối đa 2 bài/báo để bản tin không dồn về một nguồn; thiếu thì lấp bằng bài còn lại
    picked, counts, rest = [], {}, []
    for c in candidates:
        if len(picked) < limit and counts.get(c["source"], 0) < max_per_source:
            picked.append(c)
            counts[c["source"]] = counts.get(c["source"], 0) + 1
        else:
            rest.append(c)
    for c in rest:
        if len(picked) >= limit:
            break
        picked.append(c)
    picked.sort(key=lambda c: c["published"] or UTC_MIN, reverse=True)
    return picked


def format_item(number, item):
    # parse_mode=HTML: escape &, <, > để tiêu đề/link có ký tự đặc biệt không làm lỗi
    title = html.escape(item["title"], quote=False)
    source = html.escape(item["source"], quote=False)
    link = html.escape(item["link"], quote=False)
    return f"{number}. <b>{title}</b>\n{source}\n{link}"


def get_weather(city):
    try:
        geo = requests.get(
            GEO_URL,
            params={"name": city, "count": 1, "language": "vi", "format": "json"},
            headers=HEADERS,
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
                "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code",
                "daily": "temperature_2m_max,temperature_2m_min",
                "timezone": "Asia/Ho_Chi_Minh",
                "forecast_days": 1,
            },
            headers=HEADERS,
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        cur = data.get("current") or {}
        daily = data.get("daily") or {}
        if cur.get("temperature_2m") is None:
            return None
        return {
            "name": loc.get("name") or city,
            "temp": cur.get("temperature_2m"),
            "feels": cur.get("apparent_temperature"),
            "humidity": cur.get("relative_humidity_2m"),
            "code": cur.get("weather_code"),
            "tmax": (daily.get("temperature_2m_max") or [None])[0],
            "tmin": (daily.get("temperature_2m_min") or [None])[0],
        }
    except Exception as exc:
        print(f"[WARN] Không lấy được thời tiết: {exc}")
        return None


def format_greeting(now, weather):
    lines = [
        f"<b>Chào buổi sáng!</b> Hôm nay là {WEEKDAYS[now.weekday()]}, "
        f"{now:%d/%m/%Y} — {now:%H:%M}."
    ]
    if weather:
        place = html.escape(weather["name"], quote=False)
        desc = WEATHER_DESC.get(weather["code"])
        head = f"Thời tiết {place}: {round(weather['temp'])}°C"
        if desc:
            head += f", {desc}"
        if weather.get("feels") is not None:
            head += f" (cảm giác như {round(weather['feels'])}°C)"
        lines.append(head + ".")
        day = []
        if weather.get("tmax") is not None:
            day.append(f"cao nhất {round(weather['tmax'])}°C")
        if weather.get("tmin") is not None:
            day.append(f"thấp nhất {round(weather['tmin'])}°C")
        if weather.get("humidity") is not None:
            day.append(f"độ ẩm {round(weather['humidity'])}%")
        if day:
            day_line = ", ".join(day)
            lines.append(day_line[0].upper() + day_line[1:] + ".")
        lines.append("Nguồn thời tiết: Open-Meteo.com")
    else:
        lines.append("(Không lấy được thông tin thời tiết hôm nay.)")
    return "\n".join(lines)


def tg_send(token, chat_id, text):
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    }
    for attempt in (1, 2):
        try:
            resp = requests.post(url, json=payload, timeout=20)
        except requests.RequestException as exc:
            print(f"[WARN] Lỗi mạng khi gửi Telegram: {exc}")
            return False
        data = {}
        try:
            data = resp.json()
        except ValueError:
            pass
        if resp.ok and data.get("ok"):
            return True
        if resp.status_code == 429 and attempt == 1:
            wait = int((data.get("parameters") or {}).get("retry_after", 5)) + 1
            print(f"[WARN] Telegram giới hạn tốc độ (429), chờ {wait}s rồi thử lại")
            time.sleep(wait)
            continue
        desc = data.get("description") or resp.text[:200]
        print(f"[WARN] Gửi thất bại ({resp.status_code}): {desc}")
        return False
    return False


def feeds_from_env(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    return [(u.strip(), False) for u in raw.split(",") if u.strip()]


def main():
    ensure_utf8_output()
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    dry_run = os.environ.get("DRY_RUN", "").strip().lower() in ("1", "true", "yes")
    city = os.environ.get("WEATHER_CITY", "").strip() or DEFAULT_CITY
    ai_feeds = feeds_from_env("FEEDS_AI", AI_FEEDS)
    pol_feeds = feeds_from_env("FEEDS_POLITICS", POLITICS_FEEDS)

    if not dry_run and (not token or not chat_id):
        print("[ERROR] Thiếu biến môi trường TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID")
        sys.exit(1)

    state = load_state()
    # gộp link đã đăng ở chế độ tin nóng để bản tin 8h không đăng trùng
    known = set(state) | set(load_keys(BREAKING_STATE_FILE))
    now = datetime.now(VN_TZ)

    ok_ai, ai_cands = collect_candidates(ai_feeds, known)
    ok_pol, pol_cands = collect_candidates(pol_feeds, known)
    ai_items = pick_diverse(ai_cands, PER_CATEGORY)
    pol_items = pick_diverse(pol_cands, PER_CATEGORY)
    print(
        f"Feed AI: {ok_ai}/{len(ai_feeds)} → {len(ai_cands)} bài mới, chọn {len(ai_items)}; "
        f"Feed Chính trị - Pháp luật: {ok_pol}/{len(pol_feeds)} → {len(pol_cands)} bài mới, chọn {len(pol_items)}"
    )

    weather = get_weather(city)
    if weather is None:
        print(f"[WARN] Không lấy được thời tiết cho {city!r}")

    outbox = [{"text": format_greeting(now, weather), "kind": "greeting", "key": None}]
    for title, items in (
        ("AI", ai_items),
        ("Chính trị - Pháp luật", pol_items),
    ):
        if not items:
            continue
        outbox.append({"text": f"<b>{len(items)} tin {title} hôm nay</b>", "kind": "header", "key": None})
        for i, item in enumerate(items, 1):
            outbox.append({"text": format_item(i, item), "kind": "item", "key": item["key"], "item": item})

    if dry_run:
        for msg in outbox:
            print("\n" + "-" * 30 + f" [{msg['kind']}]")
            print(msg["text"])
        print(f"\n[DRY_RUN] Tổng {len(outbox)} tin nhắn sẽ gửi; không gọi Telegram, không ghi state.json")
        return

    sent = 0
    posted_articles = 0
    total_articles = len(ai_items) + len(pol_items)
    for i, msg in enumerate(outbox, 1):
        if tg_send(token, chat_id, msg["text"]):
            sent += 1
            if msg["kind"] == "item":
                state.append(msg["key"])
                posted_articles += 1
                print(f"[{i}/{len(outbox)}] Đã đăng: {msg['item']['title']} ({msg['item']['source']})")
            else:
                print(f"[{i}/{len(outbox)}] Đã đăng: {msg['kind']}")
        else:
            print(f"[{i}/{len(outbox)}] Thất bại: {msg['kind']} {msg.get('item', {}).get('title', '')}")
        if i < len(outbox):
            time.sleep(DELAY_BETWEEN)

    save_state(state)
    print(f"Hoàn tất: gửi {sent}/{len(outbox)} tin nhắn, {posted_articles}/{total_articles} bài báo, state lưu {min(len(state), MAX_STATE)} link")


if __name__ == "__main__":
    main()
