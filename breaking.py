import html
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

from bot import (
    BREAKING_STATE_FILE,
    DELAY_BETWEEN,
    MAX_STATE,
    STATE_FILE,
    VN_TZ,
    ensure_utf8_output,
    entry_time,
    fetch_feed,
    is_ai_title,
    load_keys,
    norm_link,
    source_name,
    tg_send,
)

MAX_AGE_MINUTES = 90
MAX_PER_RUN = 3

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


def hot_match(title):
    low = title.lower()
    return next((k for k in HOT_KEYWORDS if k in low), None)


def ai_launch_match(title):
    low = title.lower()
    return next((k for k in AI_NEWS_WORDS if k in low), None)


def ai_related(title):
    low = title.lower()
    return is_ai_title(title) or any(w in low for w in AI_MODEL_WORDS)


def format_breaking(item, now_vn):
    title = html.escape(item["title"], quote=False)
    source = html.escape(item["source"], quote=False)
    link = html.escape(item["link"], quote=False)
    when = item["published"].astimezone(VN_TZ) if item["published"] else now_vn
    return f"<b>TIN NÓNG</b> — {when:%H:%M}\n<b>{title}</b>\n{source}\n{link}"


def collect(known, now_utc):
    cutoff = now_utc - timedelta(minutes=MAX_AGE_MINUTES)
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
                {"key": key, "link": link, "title": title, "source": source, "published": published, "match": match}
            )
    found.sort(key=lambda c: c["published"], reverse=True)
    return found


def main():
    ensure_utf8_output()
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    dry_run = os.environ.get("DRY_RUN", "").strip().lower() in ("1", "true", "yes")
    if not dry_run and (not token or not chat_id):
        print("[ERROR] Thiếu biến môi trường TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID")
        sys.exit(1)

    now_vn = datetime.now(VN_TZ)
    brk_state = load_keys(BREAKING_STATE_FILE)
    known = set(load_keys(STATE_FILE)) | set(brk_state)

    found = collect(known, now_vn.astimezone(timezone.utc))
    print(f"Tin nóng: {len(found)} bài mới khớp từ khoá trong {MAX_AGE_MINUTES} phút qua")
    picked = found[:MAX_PER_RUN]
    for c in picked:
        print(f"  - [{c['match']}] {c['title']} ({c['source']}, {c['published'].astimezone(VN_TZ):%H:%M})")

    if dry_run:
        for c in picked:
            print("\n" + "-" * 30)
            print(format_breaking(c, now_vn))
        print("\n[DRY_RUN] Không gọi Telegram, không ghi state")
        return

    sent = 0
    for i, c in enumerate(picked, 1):
        if tg_send(token, chat_id, format_breaking(c, now_vn)):
            sent += 1
            brk_state.append(c["key"])
            print(f"[{i}/{len(picked)}] Đã đăng tin nóng: {c['title']} ({c['source']})")
        else:
            print(f"[{i}/{len(picked)}] Thất bại: {c['title']} ({c['source']})")
        if i < len(picked):
            time.sleep(DELAY_BETWEEN)

    if sent:
        BREAKING_STATE_FILE.write_text(
            json.dumps(brk_state[-MAX_STATE:], ensure_ascii=False, indent=1), encoding="utf-8"
        )
    print(f"Hoàn tất: đăng {sent}/{len(picked)} tin nóng")


if __name__ == "__main__":
    main()
