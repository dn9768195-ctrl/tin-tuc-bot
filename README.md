# Bot Telegram - Bản tin sáng 8h (AI + Chính trị - Pháp luật)

Bot miễn phí: mỗi ngày lúc **8:00 sáng** (giờ Việt Nam), GitHub Actions tự chạy và đăng lên channel Telegram của bạn:

1. **Lời chào buổi sáng** + ngày, giờ + thời tiết (nhiệt độ hiện tại, cảm giác, cao/thấp nhất, độ ẩm — nguồn Open-Meteo, mặc định **Hà Nội**)
2. **5 tin AI** mới nhất (VnExpress AI, Tuổi Trẻ, Thanh Niên, VOV, Dân Trí — lọc bài có từ khoá AI)
3. **5 tin Chính trị - Pháp luật** mới nhất (VnExpress, Tuổi Trẻ, Thanh Niên, VOV, Dân Trí, Nhân Dân)

4. **Tin nóng cập nhật liên tục**: cứ khoảng **5 phút** bot quét trang "tin mới nhất" của VnExpress, Tuổi Trẻ, Thanh Niên, Dân Trí, Nhân Dân và chuyên mục AI VnExpress. Bài mới hơn 90 phút có tiêu đề chứa từ khoá khẩn cấp/quan trọng (tấn công, tên lửa, động đất, bão, cháy lớn, tử vong, khởi tố, bắt giữ, nghị định, quy định mới, trừng phạt…) hoặc tin AI mới (ra mắt, chính thức, công bố, phát hành, nâng cấp…) được đăng ngay với nhãn **TIN NÓNG**.

Mỗi chuyên mục lấy tối đa 2 bài/báo để danh sách đa dạng nguồn; chỉ lấy bài mới hơn 48 giờ và chưa từng đăng.

Không cần bật máy tính, không cần cài gì trên máy — chỉ cần trình duyệt và Telegram.

## Chuẩn bị

- Một tài khoản Telegram (điện thoại hoặc bản máy tính).
- Một tài khoản GitHub (miễn phí): https://github.com/signup

## Bước 1: Tạo bot lấy token

1. Trong Telegram, tìm `@BotFather` (có dấu tích xanh) và bấm **Start**.
2. Gõ `/newbot`, đặt tên hiển thị (ví dụ `Tin Tức Nhanh`), rồi đặt username kết thúc bằng `bot` (ví dụ `tin_tuc_nhanh_vn_bot`).
3. BotFather trả về dòng kiểu `1234567890:AAH...xyz`. Đó là **token** — coi như mật khẩu, **không chia sẻ cho ai**.

## Bước 2: Tạo channel và thêm bot làm admin

1. Trong Telegram: menu ☰ → **New Channel**, đặt tên, bấm tạo.
2. Vào channel → mở trang thông tin channel → **Manage** → **Administrators** → **Add Administrator** → tìm bot của bạn → thêm với quyền mặc định (đủ để đăng bài).
3. Nên đặt channel ở chế độ **Public** và đặt link dạng `t.me/tenkenh` — bước sau sẽ dễ hơn.

## Bước 3: Lấy chat_id của channel

1. Mở trình duyệt, dán địa chỉ sau (thay `<TOKEN>` bằng token ở Bước 1, thay `tenkenh` bằng username channel của bạn):

   `https://api.telegram.org/bot<TOKEN>/getChat?chat_id=@tenkenh`

2. Kết quả là một đoạn chữ kiểu `{"ok":true,"result":{"id":-1001234567890,...}}`.
   Ghi lại số **`id`** (bắt đầu bằng `-100...`) — đó là **chat_id**.

> Lưu ý: ai có token là điều khiển được bot. Không gửi token cho người khác, không chụp màn hình có token.

## Bước 4: Đưa code lên GitHub

1. Vào https://github.com/new, đặt tên repo (ví dụ `tin-tuc-bot`), chọn **Public** hoặc **Private** đều được, bấm **Create repository**.
2. Ở trang repo mới: **Add file → Upload files**, kéo thả `bot.py`, `breaking.py`, `requirements.txt`, `README.md` (và `state.json` nếu có) cùng **cả thư mục `.github`** (chứa `workflows/news.yml` và `workflows/breaking.yml`). Bấm **Commit changes**.
3. Nếu web không nhận thư mục `.github`: bấm dấu chấm `.` trên bàn phím để mở trình sửa code trên trình duyệt → tạo file mới → gõ tên `.github/workflows/news.yml` → dán nội dung file `news.yml` → Commit. Làm tương tự cho `.github/workflows/breaking.yml`.
4. Kiểm tra: trên repo phải thấy `bot.py`, `breaking.py`, `requirements.txt`, và đường dẫn `.github/workflows/news.yml`, `.github/workflows/breaking.yml`.

## Bước 5: Thêm token và chat_id vào Secrets

1. Trong repo: **Settings → Secrets and variables → Actions → New repository secret**.
2. Secret 1: Name `TELEGRAM_BOT_TOKEN`, Secret là token ở Bước 1.
3. Secret 2: Name `TELEGRAM_CHAT_ID`, Secret là số `-100...` ở Bước 3.

## Bước 6: Chạy thử và bật tự động

1. Vào tab **Actions** → nếu có nút xác nhận thì bấm **I understand my workflows, go ahead and enable them**.
2. Chọn workflow **Ban tin sang 8h (AI + Chinh tri - Phap luat)** → **Run workflow** → **Run workflow**.
3. Đợi ~1 phút, mở lần chạy vừa xong → bấm job **post-news** → xem log: số feed đọc được, số bài chọn, số tin nhắn đã gửi. Mở channel Telegram xem kết quả.
4. Sau đó bot tự chạy mỗi ngày lúc **8:00 sáng giờ VN** (lịch cron `0 1 * * *` theo giờ UTC).
   - GitHub có thể trễ vài phút so với 8:00; giờ trong lời chào là giờ lúc bot thực sự chạy.
   - Repo không hoạt động khoảng 60 ngày thì GitHub có thể tạm dừng lịch — vào **Actions**, bấm **Enable workflow**.
   - Chạy tay lúc khác trong ngày vẫn được: bot đăng lời chào theo giờ hiện tại + 5 tin AI + 5 tin Chính trị - Pháp luật mới nhất chưa đăng.

## Bước 7 (tuỳ chọn): Đổi thành phố / nguồn tin

Vào **Settings → Secrets and variables → Actions → New repository secret**:

- `WEATHER_CITY`: tên thành phố muốn xem thời tiết, ví dụ `Đà Nẵng`, `Hồ Chí Minh`, `Cần Thơ`. Không tạo thì mặc định **Hà Nội**.
- `FEEDS_AI`: các URL RSS cách nhau dấu phẩy — ghi đè nguồn tin AI mặc định (khi tự nhập thì bot lấy nguyên bài, không lọc từ khoá).
- `FEEDS_POLITICS`: các URL RSS cách nhau dấu phẩy — ghi đè nguồn tin Chính trị - Pháp luật mặc định.

## Chế độ tin nóng (cập nhật liên tục)

Workflow **Tin nong (cap nhat lien tuc)** tự chạy **mỗi 5 phút** trên GitHub Actions (miễn phí, không cần bật máy tính):

- Quét "tin mới nhất" của VnExpress, Tuổi Trẻ, Thanh Niên, Dân Trí, Nhân Dân + chuyên mục công nghệ của Tuổi Trẻ, Thanh Niên, Dân Trí, VOV + chuyên mục AI VnExpress. (Máy chủ GitHub đôi khi bị VnExpress/VOV chặn — bot tự bỏ qua báo đó và vẫn quét các báo còn lại.)
- Chỉ xét bài **mới hơn 90 phút**; tiêu đề khớp từ khoá nóng trong `breaking.py` (`HOT_KEYWORDS` — an ninh/quân sự, thiên tai, chính trị - pháp luật, kinh tế lớn) → đăng ngay.
- Tin AI: bài ở chuyên mục AI (hoặc bài có nhắc AI ở báo khác) mà tiêu đề có từ khoá ra mắt/công bố/phát hành/chính thức/nâng cấp/ngừng hoạt động… (`AI_NEWS_WORDS`) → đăng ngay.
- Mỗi lần tối đa **3 tin**, mỗi bài chỉ đăng 1 lần (ghi vào `breaking_state.json`); bài đã đăng tin nóng sẽ **không lặp lại** trong bản tin 8:00.
- Tin nóng hiện trong channel với nhãn **TIN NÓNG — HH:MM** (giờ đăng bài).
- **Độ trễ**: GitHub có thể trễ vài phút (đôi khi hơn) so với lúc báo đăng bài — nhanh hơn nhiều so với 8:00 nhưng không tức thì như xem báo trực tiếp.
- Chọn tin bằng từ khoá tự động nên có thể **bỏ sót** tin không chứa từ khoá, hoặc đôi khi đăng tin hơi "thừa". Muốn chỉnh: sửa danh sách `HOT_KEYWORDS` / `AI_NEWS_WORDS` trong `breaking.py`.
- Muốn tạm tắt tin nóng: **Actions → Tin nong (cap nhat lien tuc) → dấu `...` → Disable workflow**.
- Chạy thử không gửi thật trên máy (nếu có cài Python): đặt `DRY_RUN=1` rồi chạy `python breaking.py` — in ra tin sẽ đăng.

## Bot thứ 2: "Bản Tin Mỗi Ngày" (thời tiết - thể thao - giá vàng, tỷ giá)

Bot thứ hai là **bot Telegram riêng** (`@ban_tin_moi_ngay_bot`) đăng lên **channel riêng** (ví dụ `@bantinmoingay24h`). Workflow **Ban tin moi ngay (thoi tiet - the thao - gia vang)** tự chạy **7:00 sáng** mỗi ngày (cron `0 0 * * *` UTC):

1. **Thời tiết** Hà Nội: hiện tại (nhiệt độ, cảm giác, độ ẩm, gió) + hôm nay + ngày mai (mưa, cao/thấp nhất, khả năng mưa) — nguồn Open-Meteo.
2. **Giá vàng & tỷ giá**: vàng miếng SJC, vàng nhẫn BTMC (triệu đồng/lượng), vàng thế giới (USD/oz) — nguồn BTMC, dự phòng webgia.com; tỷ giá Vietcombank USD/EUR/JPY/CNY — nguồn Vietcombank, dự phòng open.er-api.com.
3. **3 tin thể thao trong nước** (Tuổi Trẻ, Thanh Niên, Dân Trí, VietNamNet).
4. **3 tin thể thao quốc tế** từ BBC Sport, The Guardian, Sky Sports — **tiêu đề được dịch ngắn gọn sang tiếng Việt** (Google Translate miễn phí, dự phòng MyMemory; dịch lỗi thì giữ nguyên tiếng Anh), có ghi "(dịch)".

- Secret cần thêm: `BOT2_TOKEN` (token bot thứ 2) và `BOT2_CHAT_ID` (id channel thứ 2). `WEATHER_CITY` dùng chung với bản tin 8:00.
- Chạy tay: **Actions → Ban tin moi ngay (thoi tiet - the thao - gia vang) → Run workflow**.
- Chạy thử không gửi thật trên máy (nếu có cài Python): đặt `DRY_RUN=1` rồi chạy `python daily2.py`.

## Bot thứ 3: "Lịch Học & Sự Kiện HYUTE" (lịch học - sự kiện Đoàn Hội - bài đăng tóm tắt)

Bot thứ ba (`@hyute_lich_sukien_bot`, channel ví dụ `@hyute_lich_sukien`) tự chạy **mỗi 30 phút** trên GitHub Actions (cron `*/30 * * * *`):

1. **Lịch học** — tự đăng nhập cổng `qldaotao.utehy.edu.vn` bằng tài khoản sinh viên, đọc bảng lịch 2 tuần (tuần này + tuần sau). Nếu lịch thay đổi (đổi phòng, đổi tiết, thêm/hủy buổi, ghi chú nghỉ lễ) → đăng ngay **CẬP NHẬT LỊCH HỌC**.
2. **Sự kiện Đoàn Hội** — đọc `doanhoi.hyute.edu.vn/su-kien` (đang diễn ra / sắp diễn ra) → có sự kiện mới là đăng kèm thời gian, địa điểm, số người đăng ký, link.
3. **Bài đăng tóm tắt** — tin mới trên cổng trường (`api.hyute.edu.vn`) và tin Đoàn Hội (`doanhoi.hyute.edu.vn/tin-tuc`): tiêu đề + đoạn tóm tắt ngắn + ngày + link.

Lịch gửi:
- **6:00–12:00 giờ VN**: bản tin sáng 1 lần/ngày (lần chạy đầu tiên sau 6:00, thường khoảng 6:00–6:30): lịch học hôm nay + ngày mai, sự kiện đang/sắp diễn ra, các bài đăng mới.
- **12:00–23:00**: cứ 30 phút kiểm tra — có gì mới (lịch đổi, sự kiện mới, bài mới) mới đăng.
- **23:00–6:00**: im lặng, không đăng.

- Secrets cần thêm: `HYUTE_BOT_TOKEN`, `HYUTE_CHAT_ID`, `QLD_USER` (mã sinh viên), `QLD_PASS` (mật khẩu cổng đào tạo). Tài khoản/mật khẩu chỉ nằm trong GitHub Secrets, không lưu vào repo.
- Chạy tay: **Actions → Lich hoc va su kien HYUTE → Run workflow** (ô `mode`: `auto` = tự động, `digest` = gửi bản tin sáng ngay, `watch` = chỉ kiểm tra thay đổi).
- 2 trang Facebook của Trường và Đoàn Hội chặn đọc tự động khi chưa đăng nhập, nên bot lấy **tin tương ứng từ cổng chính thức** (cùng nội dung, cùng link) để tóm tắt.
- Chạy thử không gửi thật trên máy (nếu có cài Python): đặt `DRY_RUN=1`, `QLD_USER=...`, `QLD_PASS=...` rồi chạy `python hyute.py digest` — in ra tin sẽ đăng.

## Lưu ý

- **Lộ token**: vào Telegram, nhắn BotFather gõ `/token` (hoặc `/revoke`) để cấp token mới, rồi cập nhật lại secret `TELEGRAM_BOT_TOKEN`.
- **Giới hạn miễn phí của GitHub Actions**: repo **Public** không giới hạn số phút; repo **Private** được khoảng 2.000 phút/tháng — bot này chạy chưa tới 1 phút mỗi ngày.
- Bot chỉ đăng bài **chưa có trong `state.json` / `breaking_state.json`** và **mới hơn 48 giờ** (riêng tin nóng: 90 phút), nên không bị trùng hay spam.
- File `state.json` và `breaking_state.json` do workflow tự tạo và tự cập nhật sau mỗi lần chạy — không cần sửa tay.
- Muốn bot ngừng đăng: **Actions → Ban tin sang 8h → dấu `...` → Disable workflow** (và làm tương tự với **Tin nong** nếu muốn tắt cả tin nóng).
- Chạy thử không gửi thật trên máy (nếu có cài Python): đặt `DRY_RUN=1` rồi chạy `python bot.py` — in ra đúng nội dung sẽ đăng.

## Các file trong repo

- `bot.py` — code bản tin 8:00: lời chào + thời tiết, đọc RSS, chọn 5 tin AI + 5 tin Chính trị - Pháp luật, gửi Telegram.
- `breaking.py` — code tin nóng: quét tin mới nhất mỗi 5 phút, lọc theo từ khoá khẩn cấp/AI mới, gửi Telegram.
- `daily2.py` — code bot thứ 2 "Bản Tin Mỗi Ngày": thời tiết, giá vàng & tỷ giá, thể thao trong nước + quốc tế (dịch tiếng Việt).
- `hyute.py` — code bot thứ 3: đăng nhập cổng đào tạo đọc lịch học, đọc sự kiện Đoàn Hội, tóm tắt bài đăng cổng trường + Đoàn Hội.
- `requirements.txt` — thư viện cần cài (`requests`, `feedparser`).
- `.github/workflows/news.yml` — lịch chạy tự động 8:00 sáng mỗi ngày trên GitHub Actions.
- `.github/workflows/breaking.yml` — lịch chạy tin nóng mỗi 5 phút trên GitHub Actions.
- `.github/workflows/daily2.yml` — lịch chạy bot thứ 2 lúc 7:00 sáng mỗi ngày trên GitHub Actions.
- `.github/workflows/hyute.yml` — lịch chạy bot thứ 3 mỗi 30 phút trên GitHub Actions.
- `state.json` — danh sách bài đã đăng của bản tin 8:00, do bot tự tạo sau lần chạy đầu.
- `breaking_state.json` — danh sách bài đã đăng tin nóng, do bot tự tạo khi có tin nóng đầu tiên.
- `state2.json` — danh sách bài thể thao đã đăng của bot thứ 2, do bot tự tạo sau lần chạy đầu.
- `hyute_state.json` — lịch học lần trước + sự kiện/bài đã đăng của bot thứ 3, do bot tự tạo sau lần chạy đầu.

## Nếu có lỗi

- **Log báo thiếu `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID`**: kiểm tra lại tên secret (phải viết đúng chính xác, phân biệt chữ hoa/thường).
- **Log báo `Bad Request: chat not found`**: sai chat_id, hoặc bot chưa được thêm làm admin trong channel.
- **Log báo `Not enough rights`**: cấp lại quyền admin cho bot trong channel.
- **Log báo không lấy được thời tiết**: kiểm tra tên `WEATHER_CITY` (gõ đúng tên thành phố); bot vẫn đăng tin, chỉ thiếu phần thời tiết.
- **Một vài feed bị bỏ qua**: bình thường — báo có thể đổi địa chỉ RSS hoặc chặn tạm thời; bot vẫn đăng các báo còn lại.
- **Chạy xong không thấy tin nào**: có thể các bài mới nhất đều đã được đăng trước đó, hoặc đều cũ hơn 48 giờ.
- **Tin nóng không thấy đăng**: bình thường nếu trong 90 phút qua không có bài mới nào khớp từ khoá; mở tab **Actions → Tin nong (cap nhat lien tuc)** xem log dòng `Tin nóng: ... bài mới khớp từ khoá` để biết bot đã quét được gì.
- **Bot thứ 3 báo `Đăng nhập web trường thất bại`**: mật khẩu cổng đào tạo có thể đã đổi — vào **Settings → Secrets → QLD_PASS** sửa lại (các phần sự kiện, bài đăng vẫn chạy bình thường).
- **Bot thứ 3 báo `Thiếu QLD_USER / QLD_PASS`**: kiểm tra tên secret đã tạo đúng chưa.
