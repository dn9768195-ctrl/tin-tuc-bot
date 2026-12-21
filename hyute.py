import html
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

import requests

from bot import DELAY_BETWEEN, ensure_utf8_output, tg_send

VN_TZ = timezone(timedelta(hours=7))
STATE_FILE = Path("hyute_state.json")
MAX_SEEN = 800
MAX_POSTS_PER_RUN = 4
MAX_EVENTS_PER_RUN = 5
QUIET_START_HOUR = 23  # 23:00 -> 06:00 giờ VN không gửi tin
QUIET_END_HOUR = 6
DIGEST_LAST_HOUR = 12  # bản tin sáng gửi trong khoảng 06:00 - 11:59

QLD_BASE = "https://qldaotao.utehy.edu.vn"
DH_BASE = "https://doanhoi.hyute.edu.vn"
SCHOOL_API = "https://api.hyute.edu.vn/api"
SCHOOL_SITE = "https://hyute.edu.vn"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "vi-VN,vi;q=0.9,en;q=0.8",
}
TIMEOUT = 30
WEEKDAY_NAMES = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
STATUS_DOT = {"Đang diễn ra": "🟢", "Sắp diễn ra": "🟠"}


def esc(text):
    return html.escape(str(text or ""), quote=False)


def clean(raw):
    text = re.sub(r"<!--.*?-->", "", raw or "", flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(html.unescape(text).split())


def short_text(text, limit=230):
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return cut + "…"


def _first_int(text):
    m = re.search(r"\d+", text or "")
    return int(m.group(0)) if m else 999


def _iso_ts(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def _iso_to_vn_date(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(VN_TZ)
        return dt.strftime("%d/%m/%Y")
    except Exception:
        return ""


# ---------- Lịch học (qldaotao.utehy.edu.vn) ----------

class TableParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables = []
        self._table = None
        self._row = None
        self._cell = None
        self._span = 1

    def _end_cell(self):
        if self._cell is not None:
            text = " ".join("".join(self._cell).split())
            text = unicodedata.normalize("NFC", text)
            if self._row is not None:
                self._row.append((text, self._span))
            self._cell = None
            self._span = 1

    def _end_row(self):
        self._end_cell()
        if self._row is not None and self._table is not None:
            self._table.append(self._row)
        self._row = None

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "table":
            self._end_row()
            self._table = []
            self.tables.append(self._table)
        elif tag == "tr" and self._table is not None:
            self._end_row()
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._end_cell()
            self._cell = []
            span = dict(attrs).get("colspan", "1") or "1"
            try:
                self._span = max(1, int(re.sub(r"\D", "", str(span)) or "1"))
            except ValueError:
                self._span = 1

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("td", "th"):
            self._end_cell()
        elif tag == "tr":
            self._end_row()
        elif tag == "table":
            self._end_row()
            self._table = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def _thu_index(raw):
    text = (raw or "").strip().lower()
    if text in ("cn", "c.n", "chủ nhật", "chu nhat"):
        return 6
    m = re.match(r"(\d+)", text)
    if m:
        n = int(m.group(1))
        if 2 <= n <= 7:
            return n - 2
    return None


def _strip_phone(gv):
    return re.sub(r"\s+\d{9,11}\s*$", "", (gv or "").strip())


def qld_login(session):
    user = os.environ.get("QLD_USER", "").strip()
    password = os.environ.get("QLD_PASS", "")
    if not user or not password:
        raise RuntimeError("Thiếu QLD_USER / QLD_PASS trong GitHub Secrets")
    session.get(f"{QLD_BASE}/DangNhap/Login", timeout=TIMEOUT)
    resp = session.post(
        f"{QLD_BASE}/DangNhap/CheckLogin",
        data={"Role": "0", "Username": user, "password": password},
        timeout=TIMEOUT,
        allow_redirects=False,
    )
    location = resp.headers.get("Location") or ""
    if resp.status_code not in (301, 302, 303) or "SinhVien" not in location:
        raise RuntimeError(f"Đăng nhập web trường thất bại (HTTP {resp.status_code})")


def parse_schedule_page(page):
    week_start = None
    m = re.search(r'<select[^>]*id="cmbTuanThu"[^>]*>(.*?)</select>', page, flags=re.S | re.I)
    if m:
        for opt in re.findall(r"<option[^>]*>.*?</option>", m.group(1), flags=re.S | re.I):
            if "selected" in opt.lower():
                mm = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", clean(opt))
                if mm:
                    d, mo, y = map(int, mm.groups())
                    week_start = datetime(y, mo, d)
    if week_start is None:
        today = datetime.now(VN_TZ).replace(tzinfo=None)
        week_start = (today - timedelta(days=today.weekday())).replace(
            hour=0, minute=0, second=0, microsecond=0
        )

    parser = TableParser()
    parser.feed(page)
    sched_tables = []
    for tb in parser.tables:
        if not tb:
            continue
        head = unicodedata.normalize("NFC", " ".join(c[0] for c in tb[0])).lower()
        if "thứ" in head and "tiết" in head and "ký hiệu" in head:
            sched_tables.append(tb)

    items, notes = [], {}
    for t_idx, tb in enumerate(sched_tables[:2]):
        base = week_start + timedelta(days=7 * t_idx)
        for row in tb:
            cells = [c[0] for c in row]
            if not any(cells):
                continue
            if "thứ" in cells[0].lower() and len(cells) > 1 and "tiết" in cells[1].lower():
                continue
            idx = _thu_index(cells[0])
            if idx is None:
                continue
            day_iso = (base + timedelta(days=idx)).strftime("%Y-%m-%d")
            if len(cells) >= 7:
                items.append(
                    {
                        "date": day_iso,
                        "tiet": cells[1],
                        "ma": cells[2],
                        "mon": cells[3],
                        "lop": cells[4],
                        "phong": cells[5],
                        "gv": _strip_phone(cells[6]),
                        "sort": _first_int(cells[1]),
                    }
                )
            elif len(cells) == 2 and cells[1]:
                notes.setdefault(day_iso, []).append(cells[1])

    seen, uniq = set(), []
    for it in sorted(items, key=lambda x: (x["date"], x["sort"], x["mon"])):
        key = (it["date"], it["tiet"], it["ma"], it["phong"], it["lop"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    for k in notes:
        notes[k] = sorted(set(notes[k]))
    return uniq, notes


def fetch_schedule():
    session = requests.Session()
    session.headers.update(HEADERS)
    qld_login(session)
    resp = session.get(f"{QLD_BASE}/TraCuuLichHoc/Index", timeout=TIMEOUT)
    resp.raise_for_status()
    return parse_schedule_page(resp.text)


def schedule_map(items, notes):
    data = {}
    for it in items:
        data.setdefault(it["date"], {"items": [], "notes": []})["items"].append(
            [it["tiet"], it["ma"], it["mon"], it["lop"], it["phong"], it["gv"]]
        )
    for day_iso, ns in notes.items():
        data.setdefault(day_iso, {"items": [], "notes": []})["notes"].extend(ns)
    for value in data.values():
        value["items"].sort()
        value["notes"].sort()
    return data


def fmt_schedule_block(title, date_iso, items, notes):
    try:
        day = datetime.strptime(date_iso, "%Y-%m-%d")
    except ValueError:
        return f"<b>{esc(title)}</b>"
    lines = [f"<b>{esc(title)}</b> — {WEEKDAY_NAMES[day.weekday()]}, {day:%d/%m/%Y}"]
    day_items = [it for it in items if it["date"] == date_iso]
    day_notes = notes.get(date_iso, [])
    if not day_items and not day_notes:
        lines.append("Không có lịch học.")
    for note in day_notes:
        lines.append(f"📌 {esc(note)}")
    for it in day_items:
        gv = f" · GV: {esc(it['gv'])}" if it["gv"] else ""
        lines.append(f"• <b>Tiết {esc(it['tiet'])}</b>: {esc(it['mon'])} ({esc(it['ma'])})")
        lines.append(f"   📍 {esc(it['phong'])}{gv}")
    return "\n".join(lines)


# ---------- Sự kiện Đoàn Hội (doanhoi.hyute.edu.vn) ----------

def fetch_events():
    found = {}
    for status_key in ("ongoing", "upcoming"):
        url = f"{DH_BASE}/su-kien?status={status_key}&sort=soonest"
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        for m in re.finditer(
            r'<a[^>]*class="card[^"]*"[^>]*href="(/su-kien/[^"]+)"[^>]*>(.*?)</a>',
            resp.text,
            flags=re.S,
        ):
            href, body = m.group(1), m.group(2)
            slug = href.rstrip("/").rsplit("/", 1)[-1]
            if slug in found:
                continue
            h3 = re.search(r"<h3[^>]*>(.*?)</h3>", body, flags=re.S)
            title = clean(h3.group(1)) if h3 else ""
            if not title:
                continue
            text = clean(body)
            status = "Sắp diễn ra" if status_key == "upcoming" else "Đang diễn ra"
            dm = re.search(r"📅\s*(.+?)\s*🕐\s*(\d{1,2}:\d{2})", text)
            loc = re.search(r"📍\s*(.+?)(?=\s*👥|\s*[\d.]+\s*đã đăng ký|$)", text)
            org = re.search(r"👥\s*(.+?)(?=\s*[\d.]+\s*đã đăng ký|$)", text)
            reg = re.search(r"([\d.]+)\s*đã đăng ký", text)
            head = body.split("<h3", 1)[0]
            tags = []
            for badge in re.findall(r'<span class="badge[^"]*"[^>]*>(.*?)</span>', head, flags=re.S):
                tag = clean(badge)
                if tag and "HOT" not in tag and tag not in ("Đang diễn ra", "Sắp diễn ra", "Đã diễn ra"):
                    if tag not in tags:
                        tags.append(tag)
            found[slug] = {
                "slug": slug,
                "title": title,
                "status": status,
                "date": dm.group(1).strip() if dm else "",
                "time": dm.group(2) if dm else "",
                "location": loc.group(1).strip() if loc else "",
                "organizer": org.group(1).strip() if org else "",
                "registered": reg.group(1) if reg else "",
                "tags": tags,
                "link": DH_BASE + href,
            }
    return list(found.values())


def fmt_event_body(e):
    dot = STATUS_DOT.get(e["status"], "🎉")
    lines = [f"{dot} <b>{esc(e['title'])}</b>"]
    meta = []
    if e["date"]:
        meta.append(f"📅 {esc(e['date'])}")
    if e["time"]:
        meta.append(f"🕐 {esc(e['time'])}")
    if meta:
        lines.append(" · ".join(meta))
    if e["location"]:
        lines.append(f"📍 {esc(e['location'])}")
    extra = []
    if e["registered"]:
        extra.append(f"{esc(e['registered'])} đã đăng ký")
    if e["status"]:
        extra.append(esc(e["status"]))
    if extra:
        lines.append(" · ".join(extra))
    if e["tags"]:
        lines.append(" · ".join(esc(t) for t in e["tags"]))
    lines.append(f"👉 {e['link']}")
    return "\n".join(lines)


# ---------- Bài đăng (tóm tắt) ----------

def fetch_school_news():
    resp = requests.get(f"{SCHOOL_API}/news?take=40", headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    payload = resp.json()
    out = []
    for it in payload.get("data") or []:
        if it.get("isPublished") is False:
            continue
        if (it.get("category") or "") == "BACONGKHAI":
            continue
        slug = it.get("slug") or it.get("id")
        if not slug:
            continue
        published = it.get("publishedAt") or it.get("createdAt") or ""
        out.append(
            {
                "key": f"school:{it.get('id') or slug}",
                "source": "Trường HYUTE",
                "title": " ".join(str(it.get("titleVi") or "").split()),
                "excerpt": " ".join(str(it.get("excerptVi") or "").split()),
                "date": _iso_to_vn_date(published),
                "ts": _iso_ts(published),
                "link": f"{SCHOOL_SITE}/tin-tuc/{slug}",
            }
        )
    out.sort(key=lambda x: x["ts"], reverse=True)
    return out


def fetch_dh_news():
    resp = requests.get(f"{DH_BASE}/tin-tuc", headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    out, seen = [], set()
    for m in re.finditer(
        r'<a[^>]*class="card[^"]*"[^>]*href="(/tin-tuc/[^"]+)"[^>]*>(.*?)</a>',
        resp.text,
        flags=re.S,
    ):
        href, body = m.group(1), m.group(2)
        slug = href.rstrip("/").rsplit("/", 1)[-1]
        if slug in seen:
            continue
        h3 = re.search(r"<h3[^>]*>(.*?)</h3>", body, flags=re.S)
        title = clean(h3.group(1)) if h3 else ""
        if not title:
            continue
        p = re.search(r"<p[^>]*>(.*?)</p>", body, flags=re.S)
        dm = re.search(r"📅\s*(\d{1,2})/(\d{1,2})/(\d{4})", clean(body))
        ts, date_text = 0.0, ""
        if dm:
            d, mo, y = map(int, dm.groups())
            date_text = f"{d:02d}/{mo:02d}/{y}"
            try:
                ts = datetime(y, mo, d, tzinfo=VN_TZ).timestamp()
            except ValueError:
                ts = 0.0
        seen.add(slug)
        out.append(
            {
                "key": f"dh:{slug}",
                "source": "Đoàn Hội HYUTE",
                "title": title,
                "excerpt": clean(p.group(1)) if p else "",
                "date": date_text,
                "ts": ts,
                "link": DH_BASE + href,
            }
        )
    out.sort(key=lambda x: x["ts"], reverse=True)
    return out


def fmt_post(p, header):
    lines = [header, f"<b>{esc(p['title'])}</b>"]
    if p["excerpt"]:
        lines.append(esc(short_text(p["excerpt"], 230)))
    meta = " · ".join(x for x in [f"📅 {esc(p['date'])}" if p["date"] else "", esc(p["source"])] if x)
    if meta:
        lines.append(meta)
    lines.append(f"👉 {p['link']}")
    return "\n".join(lines)


# ---------- State ----------

def load_state():
    if not STATE_FILE.exists():
        return {}
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        print(f"[WARN] Không đọc được {STATE_FILE.name} ({exc}), coi như rỗng")
        return {}


def save_state(state):
    for key in ("seen_events", "seen_news"):
        if isinstance(state.get(key), list):
            state[key] = state[key][-MAX_SEEN:]
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def split_text(text, limit=3900):
    if len(text) <= limit:
        return [text]
    parts, cur = [], ""
    for para in text.split("\n\n"):
        chunk = para if not cur else cur + "\n\n" + para
        if len(chunk) > limit and cur:
            parts.append(cur)
            cur = para
        else:
            cur = chunk
    if cur:
        parts.append(cur)
    return parts


def main():
    ensure_utf8_output()
    mode = sys.argv[1].strip().lower() if len(sys.argv) > 1 else "auto"
    token = os.environ.get("HYUTE_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("HYUTE_CHAT_ID", "").strip()
    dry_run = os.environ.get("DRY_RUN", "").strip().lower() in ("1", "true", "yes")
    if not dry_run and (not token or not chat_id):
        print("[ERROR] Thiếu HYUTE_BOT_TOKEN / HYUTE_CHAT_ID")
        sys.exit(1)

    now = datetime.now(VN_TZ)
    today = now.date()
    today_iso = today.isoformat()
    state = load_state()
    first_run = not state
    last_digest = state.get("last_digest", "")

    if mode == "digest":
        run_digest = True
    elif mode == "watch":
        run_digest = False
    else:
        if first_run:
            run_digest = True
        elif now.hour < QUIET_END_HOUR or now.hour >= QUIET_START_HOUR:
            print(f"[INFO] {now:%H:%M} giờ VN — ngoài khung giờ gửi, bỏ qua lần này.")
            return
        elif last_digest != today_iso and QUIET_END_HOUR <= now.hour < DIGEST_LAST_HOUR:
            run_digest = True
        else:
            run_digest = False

    print(f"[INFO] Chế độ: {'BẢN TIN SÁNG' if run_digest else 'THEO DÕI'} | {now:%H:%M %d/%m/%Y} giờ VN | first_run={first_run}")

    items, notes, schedule_ok = [], {}, False
    try:
        items, notes = fetch_schedule()
        schedule_ok = True
        print(f"[INFO] Lịch học: {len(items)} buổi trong 2 tuần")
    except Exception as exc:
        print(f"[WARN] Không lấy được lịch học: {exc}")

    events = []
    try:
        events = fetch_events()
        print(f"[INFO] Sự kiện đang/sắp diễn ra: {len(events)}")
    except Exception as exc:
        print(f"[WARN] Không lấy được sự kiện Đoàn Hội: {exc}")

    school_news = []
    try:
        school_news = fetch_school_news()
        print(f"[INFO] Tin cổng trường: {len(school_news)} bài")
    except Exception as exc:
        print(f"[WARN] Không lấy được tin cổng trường: {exc}")

    dh_news = []
    try:
        dh_news = fetch_dh_news()
        print(f"[INFO] Tin Đoàn Hội: {len(dh_news)} bài")
    except Exception as exc:
        print(f"[WARN] Không lấy được tin Đoàn Hội: {exc}")

    seen_events = set(state.get("seen_events") or [])
    seen_news = set(state.get("seen_news") or [])
    new_state = dict(state)
    outbox = []

    if run_digest:
        tomorrow_iso = (today + timedelta(days=1)).isoformat()
        header = (
            "📅 <b>LỊCH HỌC &amp; SỰ KIỆN HYUTE</b>\n"
            f"{WEEKDAY_NAMES[today.weekday()]}, {today:%d/%m/%Y}"
        )
        blocks = [header]
        if schedule_ok:
            blocks.append(fmt_schedule_block("📚 LỊCH HỌC HÔM NAY", today_iso, items, notes))
            blocks.append(fmt_schedule_block("📚 LỊCH HỌC NGÀY MAI", tomorrow_iso, items, notes))
        else:
            blocks.append("📚 <b>LỊCH HỌC</b>\n(Không lấy được lịch học từ web trường hôm nay.)")
        outbox.append({"kind": "digest_schedule", "text": "\n\n".join(blocks)})

        if events:
            parts = ["🎉 <b>SỰ KIỆN ĐANG / SẮP DIỄN RA</b>"]
            parts.extend(fmt_event_body(e) for e in events[:6])
            outbox.append({"kind": "digest_events", "text": "\n\n".join(parts)})
        else:
            outbox.append(
                {"kind": "digest_events", "text": "🎉 <b>SỰ KIỆN</b>\nHiện chưa có sự kiện nào đang hoặc sắp diễn ra."}
            )

        if first_run:
            picks = school_news[:3] + dh_news[:2]
        else:
            fresh = [p for p in school_news + dh_news if p["key"] not in seen_news]
            fresh.sort(key=lambda p: p["ts"], reverse=True)
            picks = fresh[:5]
        for p in picks:
            outbox.append(
                {"kind": "digest_post", "text": fmt_post(p, f"📝 <b>BÀI ĐĂNG MỚI (tóm tắt)</b> — {esc(p['source'])}"), "key": p["key"]}
            )
    else:
        if schedule_ok:
            new_map = schedule_map(items, notes)
            prev_map = state.get("schedule") if isinstance(state.get("schedule"), dict) else {}
            changed = []
            if prev_map:
                for day_iso, cur in new_map.items():
                    if day_iso >= today_iso and day_iso in prev_map and prev_map[day_iso] != cur:
                        changed.append(day_iso)
            changed.sort()
            for day_iso in changed[:3]:
                text = "🔔 <b>CẬP NHẬT LỊCH HỌC</b>\n\n" + fmt_schedule_block(
                    "Lịch mới", day_iso, items, notes
                )
                outbox.append({"kind": "schedule_change", "text": text})
            new_state["schedule"] = new_map
        elif not first_run:
            pass

        new_events = [e for e in events if e["slug"] not in seen_events]
        for e in new_events[:MAX_EVENTS_PER_RUN]:
            outbox.append(
                {
                    "kind": "event",
                    "slug": e["slug"],
                    "text": "🎉 <b>SỰ KIỆN MỚI</b> — Đoàn Hội HYUTE\n\n" + fmt_event_body(e),
                }
            )

        fresh = [p for p in school_news + dh_news if p["key"] not in seen_news]
        fresh.sort(key=lambda p: p["ts"], reverse=True)
        for p in fresh[:MAX_POSTS_PER_RUN]:
            outbox.append(
                {
                    "kind": "post",
                    "key": p["key"],
                    "text": fmt_post(p, f"📝 <b>BÀI ĐĂNG MỚI</b> — {esc(p['source'])}"),
                }
            )

    if dry_run:
        for msg in outbox:
            print("\n" + "-" * 30 + f" [{msg['kind']}]")
            print(msg["text"])
        print(f"\n[DRY_RUN] Tổng {len(outbox)} tin nhắn sẽ gửi; không gọi Telegram, không ghi {STATE_FILE.name}")
        return

    failed = 0
    sent = 0
    for i, msg in enumerate(outbox, 1):
        for part in split_text(msg["text"]):
            if tg_send(token, chat_id, part):
                sent += 1
                print(f"[{i}/{len(outbox)}] Đã đăng [{msg['kind']}]: {msg['text'].splitlines()[0][:70]}")
                if msg["kind"] == "event":
                    seen_events.add(msg["slug"])
                elif msg["kind"] == "post":
                    seen_news.add(msg["key"])
            else:
                failed += 1
                print(f"[{i}/{len(outbox)}] THẤT BẠI [{msg['kind']}]")
            time.sleep(DELAY_BETWEEN)

    if run_digest:
        if failed == 0:
            new_state["last_digest"] = today_iso
            if schedule_ok:
                new_state["schedule"] = schedule_map(items, notes)
            new_state["seen_events"] = sorted(seen_events | {e["slug"] for e in events})
            new_state["seen_news"] = sorted(
                seen_news | {p["key"] for p in school_news} | {p["key"] for p in dh_news}
            )
        else:
            print("[WARN] Có tin nhắn bản tin sáng gửi lỗi — sẽ thử lại ở lần chạy sau")
    else:
        if schedule_ok:
            new_state["schedule"] = schedule_map(items, notes)
        new_state["seen_events"] = sorted(seen_events)
        new_state["seen_news"] = sorted(seen_news)

    if new_state != state:
        save_state(new_state)
        print(f"[INFO] Đã lưu {STATE_FILE.name}")
    if not outbox:
        print("[INFO] Không có gì mới để đăng.")
    print(f"Hoàn tất: gửi {sent} tin nhắn, lỗi {failed}")


if __name__ == "__main__":
    main()
