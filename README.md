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

Cập nhật: `/plugin marketplace update plane-prismatic-tour`, rồi `/plugin update plane-ticket@plane-prismatic-tour`.

## Thiết lập

1. **Token, mỗi máy một lần.** Trên Plane: Profile Settings → Personal Access Tokens. Mỗi người dùng
   token riêng. Lưu vào keychain của macOS (lệnh hỏi giá trị và không hiện lên màn hình):
   ```bash
   security add-generic-password -U -a "$USER" -s plane-api-token -w
   ```
   Linux: thêm dòng `PLANE_API_TOKEN=` vào `~/.config/ai-workflow/credentials` (chmod 600).
2. **Mỗi repo code một lần.** Mở Claude Code trong repo đó và nói: "nối repo này với Plane, workspace
   `<slug>`, project `<MÃ>`". Lệnh tạo file `.plane.json` (không có secret), hãy commit file này.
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

## Test

```bash
python3 -m unittest discover -s tests
```

Test dùng Plane giả, không gọi API thật và không cần token.
