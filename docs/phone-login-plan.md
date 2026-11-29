# 手机号登录实施方案（附录 A 第 1 步，待 yao 提供短信服务商账号后动手）

> 状态：方案已定，未动手。需要 yao 提供的东西见文末“需要 yao 做的事”。

## 为什么手机号先做
审计附录 A 的排序：手机号（最优先）→ QQ（其次）→ 微信（最后）。
手机号复用现有邮箱验证码架构，工作量最小，用户最熟悉；QQ 需互联认证（1–2 周），
微信需企业主体（300 元/年），个人开发者无法申请网站应用微信登录。

## 复用的现有架构（backend/routes/auth_routes.py）
- `EMAIL_CODES`（内存 dict）：`{email: {code, expires, last_sent, tries}}`，配 `CODE_TTL`（过期）、
  `CODE_RESEND`（60 秒重发间隔）、`CODE_MAX_TRIES`（错 3 次作废）、`CODE_SEND_IP`（同 IP 5 秒一次）。
- `POST /api/auth/send-code`：校验邮箱 → 限流 → 生成 6 位码 → 存 → `send_email_code()` 发信。
- `POST /api/auth/code-login`：校验码（过期、`hmac.compare_digest`、错次上限）→ 登录。
- `POST /api/auth/register`：同款校验 → 建账号（username 取邮箱前缀，首个用户为 admin）。
- `POST /api/auth/reset-password`（1.14.8）：同款校验 → 改密码（无登录）。

## 手机号版（照抄上面，换通道）
- `PHONE_CODES`：同结构，key 是手机号（`^1[3-9]\d{9}$`）。
- `POST /api/auth/send-sms-code`：校验手机号 → 同款限流（IP + 60 秒重发）→ 生成 6 位码 → 存 → `send_sms_code()` 发短信。
- `POST /api/auth/phone-login`：校验码 → 按 phone 查用户；没有则自动注册（nickname 默认取手机号后 4 位，如“用户 1234”，
  可在设置里改）；有则登录。返回与邮箱登录相同的 token/用户信息。
- `POST /api/auth/bind-phone`（已登录用户绑手机号）：校验码 → 写 `users.phone`（唯一）。让老用户（邮箱注册的）也能用手机号登录。
- `users` 表加列：`phone VARCHAR(20) NULL UNIQUE`、`phone_verified TINYINT(1) NOT NULL DEFAULT 0`
  （init_db 里按现有 ALTER 模式加 try/except，与 folders/cover/reading_progress 同款）。
- `send_sms_code(phone, code)`：调短信服务商 API（见下），失败返回 False（前端显示“发送失败，请稍后重试”，
  不回显验证码；开发模式也不回显短信码——短信发得出，不需要 dev_code）。

## 短信服务商（二选一，推荐阿里云）
| | 阿里云短信 | 腾讯云短信 |
|---|---|---|
| 单价 | 约 0.045 元/条（国内） | 约 0.045 元/条（国内） |
| 签名 | 需实名认证（个人可申请，1–2 天） | 需实名认证（个人可申请，1–2 天） |
| 模板 | 验证码模板，审核约 1 天 | 同上 |
| SDK | `alibabacloud-dysmsapi20170525`（Python） | `tencentcloud-sdk-python-sms` |
| 凭证 | AccessKeyId / AccessKeySecret | SecretId / SecretKey |

- 签名建议用“知屿”（与品牌一致）；模板示例：“您的验证码是 ${code}，5 分钟内有效，请勿泄露。”
- 凭证放服务器 `.env`（`SMS_ACCESS_KEY_ID` / `SMS_ACCESS_KEY_SECRET` / `SMS_SIGN_NAME` / `SMS_TEMPLATE_CODE`），
  不进代码、不进 git；本地 `.env` 不配时 `send_sms_code` 直接返回 False（和本地无 DeepSeek key 一个道理）。

## 前端（Login.vue）
- 登录页加“手机号登录”Tab（与“密码登录”“邮箱验证码”并列）：手机号输入框 + “获取验证码”按钮（60 秒倒计时复用现有逻辑）
  + 6 位验证码输入框 + 登录按钮。
- 登录成功后走同一套 `goAfterLogin()`（跳转记忆，1.14.10 已有）。
- 设置页“账号与安全”加“绑定手机号”行（已登录用户，复用 `bind-phone`）。

## 需要 yao 做的事（动手前必须先有）
1. 选一家（阿里云或腾讯云）开短信服务，完成实名认证。
2. 申请签名“知屿” + 验证码模板，等审核通过（约 1–2 天）。
3. 把 AccessKey（Id + Secret）、签名名、模板 Code 发给我（走安全通道，不直接贴聊天里也行，我给一个安全的录入方式），
   我填进服务器 `.env`，不动代码里的任何凭证。
4. 定一下：手机号登录的新用户，昵称默认“用户+后 4 位”是否可以（可以在设置里改）。

## 不做的事
- QQ 登录、微信登录不在这一批（附录 A 的第 2、3 步，另起一轮；微信要企业主体，先不碰）。
- 不改邮箱登录（两套并存，用户自选）。
