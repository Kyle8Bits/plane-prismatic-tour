# plane-prismatic-tour

Skill Claude Code cho bảng Plane của quy trình Iconic Spark. Hiện có một skill:

| Skill | Dùng khi |
|---|---|
| `plane-ticket` | viết và tạo ticket đúng mẫu để người và agent đều hiểu |

## Cài

Gõ trong Claude Code, ở bất kỳ tài khoản hoặc máy nào:

```
/plugin marketplace add Kyle8Bits/plane-prismatic-tour
/plugin install plane-ticket@plane-prismatic-tour
```

Khi cài, Claude Code sẽ hỏi hai giá trị, mỗi người tự nhập của mình:

| Hỏi | Nhập gì |
|---|---|
| Plane workspace slug | phần `<slug>` trong `app.plane.so/<slug>/` |
| Plane personal access token | tạo ở Plane → Profile Settings → Personal Access Tokens (ô nhập được che) |

Nhập xong thì mở session mới. Không thấy hỏi hoặc muốn đổi:
`/plugin configure plane-ticket@plane-prismatic-tour`. Token nằm trong kho mật
khẩu của máy, không bao giờ nằm trong repo này.

Cập nhật: `/plugin marketplace update plane-prismatic-tour`, rồi `/plugin update plane-ticket@plane-prismatic-tour`.

## Thiết lập

Project ID được tự tra từ slug và token, không cần nhập.

1. **Quyền.** Tài khoản Plane của bạn phải là thành viên của workspace và project.
2. **Mỗi repo code một lần.** Mở Claude Code trong repo đó và nói: "nối repo này với Plane,
   project `<MÃ>`". Lệnh tạo file `.plane.json` (không có secret), hãy commit file này.
3. **Mỗi project Plane một lần.** Nói: "tạo label còn thiếu trên Plane".

## Dùng

Nói tự nhiên, ví dụ "log bug này vào Plane" hoặc "viết ticket cho phần xuất Excel".

| Label loại (đúng 1) | Ý nghĩa |
|---|---|
| `bug` | đang sai so với mong đợi |
| `feature` | chức năng mới |
| `update` | đổi chức năng đang có |
| `chore` | refactor, thư viện, cấu hình |

Label khu vực (1 hoặc nhiều): `ui`, `api`, `db`, `infra`. Bug giao diện là `bug` + `ui`.

Ticket luôn vào cột **Backlog**. Người đọc lại rồi kéo sang **Todo**, lúc đó agent mới được làm.

Ý nghĩa từng cột trên bảng: [`board.md`](plugins/plane-ticket/skills/plane-ticket/references/board.md).

## Test

```bash
python3 -m unittest discover -s tests
```

Test dùng Plane giả, không gọi API thật và không cần token.
