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
PER_SOURCE = 2
BREAKING_PER_RUN = 5
MORNING_HOUR = 8  # giờ VN: tin nhắn 8:00 sáng kèm lời chào + thời tiết
# Bot chạy mỗi giờ 1 lần -> chỉ lấy bài mới hơn 90 phút (đủ phủ kín 1 giờ kể cả khi GitHub chạy trễ)
UPDATE_WINDOW_MINUTES = 90
MAX_AGE_HOURS = 48  # mặc định của collect_candidates khi không truyền cửa sổ thời gian
MESSAGE_LIMIT = 4000  # Telegram tối đa 4096 ký tự/tin nhắn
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

# "tin mới nhất" của các báo lớn + chuyên mục công nghệ (bắt tin AI mới) + chuyên mục AI VnExpress
BREAKING_FEEDS = [
    ("https://vnexpress.net/rss/tin-moi-nhat.rss", "general"),
    ("https://tuoitre.vn/rss/tin-moi-nhat.rss", "general"),
    ("https://thanhnien.vn/rss/home.rss", "general"),
    ("https://dantri.com.vn/rss/tin-moi-nhat.rss", "general"),
    ("https://nhandan.vn/rss/tin-moi-nhat.rss", "general"),
    ("https://tuoitre.vn/rss/cong-nghe.rss", "general"),
    ("https://thanhnien.vn/rss/cong-nghe.rss", "general"),
    ("https://dantri.com.vn/rss/cong-nghe.rss", "general"),
    ("https://vov.vn/rss/cong-nghe.rss", "general"),
    ("https://vnexpress.net/rss/ai.rss", "ai"),
]

# Tiêu đề chứa 1 trong các cụm này -> coi là tin khẩn cấp/quan trọng
HOT_KEYWORDS = [
    # an ninh - quân sự
    "khẩn cấp", "thiết quân luật", "đảo chính", "khủng bố", "tấn công", "đột kích",
    "bắn phá", "pháo kích", "tên lửa", "chiến sự", "không kích", "oanh kích", "xâm lược", "ngừng bắn",
    "đình chiến", "vũ khí hạt nhân", "di tản", "sơ tán",
    # thiên tai - tai nạn lớn
    "động đất", "sóng thần", "siêu bão", "bão số", "lũ quét", "lũ lụt", "sạt lở",
    "vỡ đê", "hỏa hoạn", "cháy lớn", "nổ lớn", "thảm họa", "thảm kịch", "sập",
    "thiệt mạng", "tử vong", "thương vong", "mất tích",
    # chính trị - pháp luật
    "từ chức", "miễn nhiệm", "bãi nhiệm", "bầu cử", "biểu tình", "truy nã",
    "khởi tố", "bắt giữ", "bắt tạm giam", "kết án", "tử hình",
    "nghị định", "thông tư", "dự luật", "sửa đổi luật", "luật sửa đổi",
    "quy định mới", "chính sách mới", "có hiệu lực", "bãi bỏ", "ban hành",
    # kinh tế lớn
    "trừng phạt", "cấm vận", "phá sản", "vỡ nợ",
]

# Tin AI mới: bài ở chuyên mục AI (hoặc bài có nhắc AI) mà tiêu đề nói ra mắt/công bố/ngừng...
AI_NEWS_WORDS = [
    "ra mắt", "chính thức", "công bố", "phát hành", "trình làng", "giới thiệu",
    "thế hệ mới", "phiên bản mới", "sắp ra", "nâng cấp", "ngừng hoạt động",
    "khai tử", "miễn phí",
]
AI_MODEL_WORDS = [
    "gpt", "chatgpt", "openai", "gemini", "claude", "anthropic", "grok", "llama",
    "qwen", "deepseek", "sora", "veo", "copilot", "llm",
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


def save_keys(path, keys):
    keys = keys[-MAX_STATE:]
    path.write_text(json.dumps(keys, ensure_ascii=False, indent=1), encoding="utf-8")


def save_state(keys):
    save_keys(STATE_FILE, keys)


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


def collect_candidates(feeds, known, max_age_hours=MAX_AGE_HOURS):
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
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


def format_item(number, item, note=""):
    # parse_mode=HTML: escape &, <, > để tiêu đề/link có ký tự đặc biệt không làm lỗi
    title = html.escape(item["title"], quote=False)
    source = html.escape(item["source"], quote=False)
    link = html.escape(item["link"], quote=False)
    tail = f" ({note})" if note else ""
    return f"{number}. <b>{title}</b> — {source}{tail}\n{link}"


def pack_messages(blocks, limit=MESSAGE_LIMIT):
    # gộp nhiều mục vào chung 1 tin nhắn; chỉ tách phần mới khi vượt giới hạn ký tự Telegram
    parts, cur, cur_len = [], [], 0
    for b in blocks:
        extra = len(b["text"]) + (2 if cur else 0)
        if cur and cur_len + extra > limit:
            parts.append(cur)
            cur, cur_len = [b], len(b["text"])
        else:
            cur.append(b)
            cur_len += extra
    if cur:
        parts.append(cur)
    return parts


def hot_match(title):
    low = title.lower()
    return next((k for k in HOT_KEYWORDS if k in low), None)


def ai_launch_match(title):
    low = title.lower()
    return next((k for k in AI_NEWS_WORDS if k in low), None)


def ai_related(title):
    low = title.lower()
    return is_ai_title(title) or any(w in low for w in AI_MODEL_WORDS)


def collect_breaking(known, now_utc):
    cutoff = now_utc - timedelta(minutes=UPDATE_WINDOW_MINUTES)
    found, seen = [], set()
    for feed_url, kind in BREAKING_FEEDS:
        parsed = fetch_feed(feed_url)
        if parsed is None:
            continue
        source = source_name(feed_url, parsed)
        for entry in parsed.entries:
            link = str(entry.get("link") or "").strip()
            title = " ".join(html.unescape(str(entry.get("title") or "")).split())
            if not link.startswith(("http://", "https://")) or not title:
                continue
            key = norm_link(link)
            if key in known or key in seen:
                continue
            published = entry_time(entry)
            if published is None or published < cutoff:
                continue
            match = hot_match(title)
            if match is None:
                launch = ai_launch_match(title)
                if launch and (kind == "ai" or ai_related(title)):
                    match = launch
            if match is None:
                continue
            seen.add(key)
            found.append(
                {"key": key, "link": link, "title": title, "source": source, "published": published}
            )
    found.sort(key=lambda c: c["published"], reverse=True)
    return found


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
    brk_state = load_keys(BREAKING_STATE_FILE)
    known = set(state) | set(brk_state)
    now = datetime.now(VN_TZ)
    window_hours = UPDATE_WINDOW_MINUTES / 60

    breaking = collect_breaking(known, now.astimezone(timezone.utc))[:BREAKING_PER_RUN]
    # tin nóng đã chọn thì không lặp lại ở mục AI / Chính trị - Pháp luật
    known.update(c["key"] for c in breaking)
    ok_ai, ai_cands = collect_candidates(ai_feeds, known, max_age_hours=window_hours)
    ok_pol, pol_cands = collect_candidates(pol_feeds, known, max_age_hours=window_hours)
    ai_items = pick_diverse(ai_cands, PER_CATEGORY, PER_SOURCE)
    pol_items = pick_diverse(pol_cands, PER_CATEGORY, PER_SOURCE)
    print(
        f"Tin nóng: {len(breaking)} bài; Feed AI: {ok_ai}/{len(ai_feeds)} → {len(ai_cands)} bài mới, chọn {len(ai_items)}; "
        f"Feed Chính trị - Pháp luật: {ok_pol}/{len(pol_feeds)} → {len(pol_cands)} bài mới, chọn {len(pol_items)}"
    )

    morning = now.hour == MORNING_HOUR
    blocks = []
    if morning:
        weather = get_weather(city)
        if weather is None:
            print(f"[WARN] Không lấy được thời tiết cho {city!r}")
        blocks.append({"text": format_greeting(now, weather), "kind": "greeting"})
    elif not (breaking or ai_items or pol_items):
        print("Không có tin mới trong giờ qua, không đăng gì.")
        return
    if not morning:
        blocks.append(
            {
                "text": f"<b>📰 BẢN TIN CẬP NHẬT</b> — {WEEKDAYS[now.weekday()]}, {now:%d/%m/%Y} · {now:%H:%M}",
                "kind": "header",
            }
        )
    if breaking:
        blocks.append({"text": "<b>🔥 TIN NÓNG</b>", "kind": "header"})
        for i, c in enumerate(breaking, 1):
            when = c["published"].astimezone(VN_TZ)
            blocks.append(
                {"text": format_item(i, c, f"{when:%H:%M}"), "kind": "breaking", "key": c["key"], "item": c}
            )
    for label, items in (("🤖 TIN AI", ai_items), ("🏛️ CHÍNH TRỊ - PHÁP LUẬT", pol_items)):
        if not items:
            continue
        blocks.append({"text": f"<b>{label}</b>", "kind": "header"})
        for i, item in enumerate(items, 1):
            blocks.append({"text": format_item(i, item), "kind": "news", "key": item["key"], "item": item})

    parts = pack_messages(blocks)
    total = len(breaking) + len(ai_items) + len(pol_items)
    if dry_run:
        for n, part in enumerate(parts, 1):
            print("\n" + "-" * 30 + f" [tin nhắn {n}]")
            print("\n\n".join(b["text"] for b in part))
        print(f"\n[DRY_RUN] Sẽ gửi {len(parts)} tin nhắn (gộp {total} tin); không gọi Telegram, không ghi state")
        return

    sent = posted_brk = posted_news = 0
    for n, part in enumerate(parts, 1):
        text = "\n\n".join(b["text"] for b in part)
        if tg_send(token, chat_id, text):
            sent += 1
            print(f"[{n}/{len(parts)}] Đã đăng tin nhắn ({len(text)} ký tự)")
            for b in part:
                if b["kind"] == "breaking":
                    brk_state.append(b["key"])
                    posted_brk += 1
                    print(f"   TIN NÓNG: {b['item']['title']} ({b['item']['source']})")
                elif b["kind"] == "news":
                    state.append(b["key"])
                    posted_news += 1
                    print(f"   {b['item']['title']} ({b['item']['source']})")
        else:
            print(f"[{n}/{len(parts)}] Gửi thất bại")
        if n < len(parts):
            time.sleep(DELAY_BETWEEN)

    save_state(state)
    if posted_brk:
        save_keys(BREAKING_STATE_FILE, brk_state)
    print(
        f"Hoàn tất: gửi {sent}/{len(parts)} tin nhắn — {posted_brk} tin nóng, {posted_news} bài báo; "
        f"state lưu {min(len(state), MAX_STATE)} link, tin nóng {min(len(brk_state), MAX_STATE)} link"
    )


if __name__ == "__main__":
    main()
