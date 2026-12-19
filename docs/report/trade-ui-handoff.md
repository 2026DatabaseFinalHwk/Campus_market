# 前端 B 对接明细（交易与管理）

- 维护人：前端 B
- 分支：`feat/checkout-ui`
- 更新时间：2026-12-19
- 相关文档：[前端 B 阶段交付说明](trade-ui.md)、[项目 README](../../README.md)

本文把前端 B 当前需要其他成员确认的接口、参数和联调事项集中列出。每个事项都有编号，请对接人按编号回复结论；确认后由前端 B 修改自己的代码和测试，不改动其他组员的文件。

## 1. 对接总览

| 编号 | 对接人 | 对接内容 | 需要对方给出的结果 | 是否阻塞真实联调 |
| --- | --- | --- | --- | --- |
| FA-1 | 前端 A | 认证页如何返回原页面 | 确认收到 `return_to` 后跳回，或告知实际参数名/机制 | 是 |
| FA-2 | 前端 A | `401` 后的登录入口路径 | 实际的登录页 URL，以及是否支持 `next` 之类的返回参数 | 是 |
| FA-3 | 前端 A | 是否统一使用 `shared/api.js` 和公共导航 | 若统一，提供 `request(path, options)` 的参数格式和头部接入方式；若不统一，确认前端 B 当前独立封装可用 | 否 |
| FA-4 | 前端 A | 商品详情到结算的入口和交易后刷新 | 确认购买按钮只跳转 `/trade/checkout.html?product_id=...`；订单完成、取消或评价后重新读取商品和卖家星级 | 是（跨组验收前） |
| BA-1 | 后端 A | 会话、`GET /api/me`、`401/403` 错误格式 | 确认字段、角色值、未认证错误码及 Cookie 作用范围 | 是 |
| BA-2 | 后端 A | `GET /api/products/{id}` 字段 | 确认结算页读取的全部字段和类型，尤其是 `price`、`image_urls`、`star_rating` | 是 |
| BA-3 | 后端 A | 静态页面托管与蓝图注册 | 确认通过 Flask 访问 `/trade/...`，`trade_bp` 挂载到 `/api`，会话同源可用 | 是 |
| BB-1 | 后端 B | 订单列表、订单详情的返回字段 | 确认 `buyer_id`、`seller_id`、`reviewed`、`review` 等字段的实际名称和类型 | 是 |
| BB-2 | 后端 B | 管理员充值的请求、响应和错误 | 确认充值响应包含余额字段，`remark` 是否可为空，目标未认证时的状态码 | 是 |
| BB-3 | 后端 B | 统计日期和近 7 天趋势的查询方式 | 确认日期含首尾、时区约定、金额格式，以及每天调用一次 `/api/admin/statistics` 是否可接受 | 是 |
| BB-4 | 后端 B | 管理员充值如何选择收款用户 | 确认继续手填 `user_id`，还是新增用户查询接口并提供路径和字段 | 否（手填方案已可用） |
| BB-5 | 后端 B | 空评价正文和通用错误码 | 确认空正文传 `""` 还是 `null`；确认错误 JSON 统一为 `{code, message}` | 否 |
| LEAD-1 | 组长/仓库对接人 | Issue、PR 范围和合并 | 确认认领/新建的 Issue 编号、是否需要拆 PR、由谁审查合并 | 流程项 |
| LEAD-2 | 组长 | 是否接受仓库中的 ECharts 静态文件 | 确认使用 `frontend/trade/vendor/echarts.min.js`（约 1MB）还是改用 CDN | 否 |
| PPT-1 | PPT + Pre | 演示截图和交易演示步骤 | 使用现有报告截图；真实联调后再补拍最终实测截图 | 否 |

## 2. 前端 A

> 2026-12-19：FA-1、FA-2、FA-4 已由前端 A 的 PR #10 实现并经 B 侧复核；PR #10 尚未合并，合并后 B 侧再把 401 登录入口从 `/` 改为 `/market/login.html?return_to=...`。FA-3 中前端 A 已说明交易页可继续使用自己的请求封装和交易内导航。以下保留原始对接问题作为接口依据。

### FA-1 认证后返回原页面

当前前端 B 的认证链接格式为：

```text
/market/verify.html?return_to=<经过 URL 编码的原页面路径>
```

例如从结算页进入：

```text
/market/verify.html?return_to=%2Ftrade%2Fcheckout.html%3Fproduct_id%3D101
```

请前端 A 确认：

- `/market/verify.html` 是否接收 `return_to`。
- 认证成功后是否只在同源、相对路径范围内跳回；非法值回退到集市首页。
- 如果前端 A 使用别的参数名或只使用 `history.back()`，请直接告知，前端 B 统一修改。

认证成功后仍需按 README 重新获取 `GET /api/me`。返回结算页时页面会重新读取商品价格和钱包，必须由买家再次点击确认才会下单，不会自动扣款。

涉及前端 B 页面：结算页、钱包页以及订单接口返回认证错误时的引导按钮。

### FA-2 登录入口

前端 B 当前遇到 `401` 时显示“请先登录”，主按钮指向 `/`，文案为“返回登录入口”。

请前端 A 确认实际登录入口：

- 登录页的完整路径。
- 是否支持认证页类似的返回参数；如果支持，请给出参数名。
- 如果登录入口在集市首页的弹窗中完成，也请明确说明，前端 B 再调整按钮行为。

### FA-3 `shared/api.js` 与公共导航

前端 B 目前有两套可用路径：

- 独立预览：`trade/mock-api.js`。
- 真实请求：`trade/trade-http.js`，使用同源 `fetch`，接口约定见 [trade-ui.md](trade-ui.md) 第 3 节。

如果组内要求统一使用前端 A 的 `shared/api.js`，请提供：

- `request(path, options)` 的具体 `options` 结构，特别是 `method`、`body` 是对象还是 JSON 字符串、查询参数如何传递。
- 成功和失败时的返回结构。
- 是否需要在请求里手动传 `X-Requested-With` 等字段。

如果继续保留前端 B 的 `trade-http.js`，请确认可以按当前方式联调；页面只依赖 `trade-api.js`，以后替换成 `shared/api.js` 不会影响页面。

前端 B 当前使用自己的交易内导航。若最终要统一使用前端 A 的 `nav.js` 和 `base.css`，请提供页面头部结构和引入方式，前端 B 负责替换自己的页面。

### FA-4 商品详情入口与交易后刷新

按 README 约定，前端 A 的商品详情购买按钮只负责跳转：

```text
/trade/checkout.html?product_id=<实际商品编号>
```

- 通过 `product_id` 传递商品编号，不在 URL 中传递价格。
- 前端 B 会调用 `GET /api/products/{id}` 读取最新商品和价格。
- 成交或取消后，前端 A 的商品详情重新读取商品状态。
- 买家评价后，前端 A 的商品详情重新读取卖家星级。
- 认证或登录返回后，前端 A 不要自动调用下单接口。

## 3. 后端 A

### BA-1 会话、`GET /api/me` 和认证错误

前端 B 的订单、钱包和管理员页面依赖同源 Flask 会话 Cookie。`GET /api/me` 返回的字段用于：

| 字段 | 前端用途 |
| --- | --- |
| `user_id` | 判断当前订单中“我是买家”还是“我是卖家” |
| `nickname` | 顶部账号提示 |
| `role` | 只有 `admin` 才显示管理员充值和交易统计入口 |
| `is_verified` | 结算和钱包的认证引导；最终权限仍由后端检查 |
| `verification_method`、`verified_at` | 认证状态展示的预留字段 |

请确认：

- `is_verified` 是 JSON 布尔值，未认证时 `verification_method`、`verified_at` 为 `null`。
- 未登录返回 `401`，错误体为 `{"code":"...","message":"..."}`。
- 未认证访问受限接口返回 `403` 且 `code` 为 `STUDENT_VERIFICATION_REQUIRED`。
- 静态页面与接口同源时 Cookie 能随请求发送。

### BA-2 商品详情字段

前端 B 的结算页直接调用 `GET /api/products/{id}`，使用以下字段：

- `product_id`
- `title`
- `price`（两位小数字符串）
- `status`（`on_sale`、`reserved`、`sold`、`offline`）
- `seller_id`
- `description`
- `listing_tag`
- `image_urls`（按约定排序，无图时为 `[]`）
- `star_rating`、`review_count`（无评价时分别为 `null` 和 `0`）

请确认字段名称和值类型与 README 一致；如果 `star_rating` 返回字符串或数字，请告知，前端 B 会按实际类型显示。

### BA-3 Flask 托管和蓝图注册

最终联调需要：

- Flask 在同一源提供 `/trade/...` 页面、相关 CSS/JS 和 `frontend/trade/vendor/` 静态文件。
- 后端 B 的 `trade_bp` 挂载在 `/api` 下，B 的路由使用 `/orders`、`/wallet` 等相对路径。
- 前端 B 的 `trade-api.js` 真实模式请求 `/api/orders`、`/api/wallet` 等完整路径。
- 结算页、订单页、钱包页和管理员页都从 Flask 地址访问，不使用单独的静态服务器会话。

请后端 A 在 Flask 入口合并后给出实际启动方式、访问地址和测试账号准备方式。

## 4. 后端 B

### BB-1 订单列表和详情字段

前端 B 当前按 README 的订单接口工作，并额外使用以下字段判断页面行为：

| 字段 | 用途 | 是否必须 |
| --- | --- | --- |
| `buyer_id` | 判断当前用户的买家角色 | 必须 |
| `seller_id` | 判断当前用户的卖家角色 | 必须 |
| `reviewed` | 已完成订单是否已有评价，避免重复展示评价表单 | 强烈建议 |
| `review` | 详情页展示已提交的评分、内容和时间 | 建议 |
| `created_at`、`completed_at`、`cancelled_at` | 订单时间展示 | 建议 |
| `buyer_nickname`、`seller_nickname` | 交易对方展示 | 可选 |
| `product_id`、`product_title`、`product_tag_snapshot`、`deal_price`、`status`、`payment_status` | 按 README 必须返回 | 必须 |

订单详情示例（`GET /api/orders/201`）：

```json
{
  "order_id": 201,
  "product_id": 101,
  "product_title": "数据库教材",
  "product_tag_snapshot": "附笔记",
  "deal_price": "30.00",
  "status": "completed",
  "payment_status": "settled",
  "buyer_id": 1,
  "seller_id": 2,
  "buyer_nickname": "小林",
  "seller_nickname": "小周",
  "created_at": "2026-12-18T10:00:00+08:00",
  "updated_at": "2026-12-18T10:02:00+08:00",
  "completed_at": "2026-12-18T10:02:00+08:00",
  "cancelled_at": null,
  "reviewed": true,
  "review": {
    "review_id": 1,
    "rating": 5,
    "content": "教材成色很好。",
    "created_at": "2026-12-18T10:03:00+08:00"
  }
}
```

请后端 B 确认：

- `GET /api/orders` 的列表项和 `GET /api/orders/{id}` 的详情是否都能返回 `buyer_id`、`seller_id`、`reviewed`。
- 已完成订单的详情能否返回 `review`，字段名和类型以上面的 JSON 为准或贴出实际返回示例。
- 列表是否支持 `side=buyer|seller`、`page`、`page_size`，返回 `items`、`total`、`page`、`page_size`。
- 如果字段名不同，请贴真实响应，前端 B 负责适配页面，不需要后端改字段名。

权限说明：按 README，订单查询、确认收货、取消和评价保留旧交易权限；`require_verified_student()` 主要用于下单、查钱包和查流水。请后端 B 确认订单接口不会额外要求认证，否则未认证老用户的历史订单将无法查看和处理。

### BB-2 管理员充值

前端 B 提交：

```json
{
  "user_id": 1,
  "amount": "50.00",
  "request_key": "由前端生成的 UUID",
  "remark": "课程演示充值"
}
```

页面当前展示响应中的：

- `transaction_id`
- `user_id`
- `available_balance`
- `frozen_balance`

请后端 B 确认：

- 响应是否包含以上四个字段（余额字段按两位小数字符串）。
- `remark` 是否允许空字符串；如果要求必填或只接受 `null`，请告知。
- 收款用户未认证时返回什么 HTTP 状态码和 `code`；当前前端不依赖固定 `code`，会直接展示 `message`。
- 同一管理员、同一 `request_key`、相同参数重试返回原结果；参数变化返回 `409`。

### BB-3 交易统计

前端 B 调用：

```text
GET /api/admin/statistics?start_date=2026-12-12&end_date=2026-12-18
```

展示：

- `completed_orders`
- `turnover`

请后端 B 确认：

- `start_date`、`end_date` 均为含首尾日期。
- “完成日期”按哪个时区判定；前端日期输入按浏览器本地日期发送，当前开发环境为 Asia/Shanghai。
- `turnover` 是两位小数字符串。
- 统计只包含已完成订单，排除充值和取消订单。
- 为绘制近 7 天趋势，前端会对结束日期前的 7 个自然日分别调用一次该接口（共 7 次单日查询）。请确认接口和数据库能接受这种查询方式；如果希望新增按日返回字段，请提供设计，前端 B 再调整。

### BB-4 管理员充值的用户选择

README 的接口约定中没有用户列表或用户搜索接口。当前前端 B 的做法是：

- 管理员手动填写 `user_id`。
- 模拟模式下展示虚构的测试用户编号提示。
- 真实模式下不展示模拟提示。

请后端 B 和组长确认：第一版是否接受手填 `user_id`。如果要求下拉选择用户，请后端 B 增加用户查询接口，并给出路径、分页和字段，前端 B 再制作选择器。

### BB-5 评价正文和错误结构

- 评价正文为空时，前端 B 目前提交 `"content": ""`。请确认后端接受空字符串；如果要求 `null`，前端 B 改为传 `null`。
- 所有失败响应统一使用 `{"code": "...", "message": "..."}`，HTTP 状态码按 README：`400/401/403/404/409/500`。
- 重复评价返回 `409`，业务码为 `ALREADY_REVIEWED` 时前端 B 按“已经评价过”处理并重新读取订单；其他 `409`（如 `ORDER_NOT_COMPLETED`）保留表单并刷新订单。

## 5. 组长 / 仓库对接人

### LEAD-1 Issue、分支和 PR 范围

本地分支为 `feat/checkout-ui`，已推送到 `origin` 并创建 PR #8，覆盖整个前端 B 任务。PR #8 已按前端 A 的评审意见提交修复，等待前端 A 复核。

请组长确认：

1. 是否保持一个分支、一个 PR 覆盖整个前端 B，还是按 README 的“小 PR”原则拆分。当前提交是线性的，拆分需要重新整理分支和 PR 顺序。
2. 由谁检查 **Files changed**、复现哪些步骤、由谁点击合并。

### LEAD-2 ECharts 文件

`frontend/trade/vendor/echarts.min.js` 是 Apache ECharts 5.6.0 的完整压缩文件（约 1MB），来源和许可见 `frontend/trade/vendor/README.md`。保留本地文件是为了让演示不依赖外网。请确认仓库接受该文件；如果不接受，前端 B 可改为 CDN 引用，但演示环境需要能访问外网。

## 6. PPT + Pre

- 当前可用于排版的截图在 [trade-ui.md](trade-ui.md) 第 7 节，共 7 张，均为独立预览模式的模拟数据。
- 演示主线：结算下单 → 我的订单 → 确认收货 → 评价 → 钱包流水 → 管理员充值 → 交易统计。
- 取消路径：第二件 20 元商品下单后取消，展示原路解冻和商品恢复在售。
- 真实 Flask 和数据库联调完成后，需要补拍真实数据截图或在演示环境录屏；当前截图不能冒充最终实测。
- 如果需要某个页面的高清原图，请按 `docs/report/assets/trade-ui/` 中的文件名告知前端 B。

## 7. 对接结论记录

请对接人在 Issue 或群聊按编号回复，前端 B 收到后在本表记录并修改代码。

| 编号 | 状态 | 确认人 | 结论 |
| --- | --- | --- | --- |
| FA-1 | 已确认，待 PR #10 合并 | 前端 A / 前端 B | `/market/verify.html?return_to=...`，B 侧已复核并测试认证后返回。 |
| FA-2 | 已确认，待 PR #10 合并后 B 侧接入 | 前端 A / 前端 B | `/market/login.html?return_to=...`；B 的 401 入口待替换。 |
| FA-3 | 已确认 | 前端 A | 交易页可继续使用自己的请求封装和交易内导航。 |
| FA-4 | 已确认 | 前端 A / 前端 B | 结算入口只传 `product_id`；真实模式附 `api_mode=live`；交易后刷新已联调。 |
| BA-1 | 待确认 | | |
| BA-2 | 待确认 | | |
| BA-3 | 待确认 | | |
| BB-1 | 待确认 | | |
| BB-2 | 待确认 | | |
| BB-3 | 待确认 | | |
| BB-4 | 待确认 | | |
| BB-5 | 待确认 | | |
| LEAD-1 | 进行中 | 前端 B | PR #8 已创建并提交评审修复，等待前端 A 复核；是否拆分与合并由组长确认。 |
| LEAD-2 | 待确认 | | |
| PPT-1 | 待确认 | | |

## 附录 A：Issue 文案

如果 GitHub 的 Issues 中没有可认领的前端 B 任务，可以新建一个 Issue，并把下面的内容粘贴进去。**请把负责人改成自己的 GitHub 账号，并把自己加入 Assignees。**

标题：

```text
前端 B：交易与管理页面、模拟数据和请求层
```

正文：

```markdown
## 认领信息

- 负责人：<自己的 GitHub 账号>
- 分支：feat/checkout-ui
- 文件范围：`frontend/trade/`、`frontend/mock/trade/`、`docs/report/trade-ui.md`、`docs/report/trade-ui-handoff.md`
- 对接人：前端 A、后端 A、后端 B、组长、PPT + Pre

## 任务内容

完成前端 B 的结算、订单、评价、钱包与流水、管理员充值、ECharts 统计页面；完成模拟数据、可切换真实 HTTP 请求层、自测和交付文档。

## 验收条件

- [ ] 正常买家可以下单、查看买卖订单、确认收货、取消订单和评价。
- [ ] 未认证、余额不足、未登录和管理员权限场景均有明确提示。
- [ ] 管理员可以充值并查看交易统计，统计只包含已完成订单。
- [ ] 操作后刷新订单和余额；确认/取消/评价可以重复请求而不产生重复效果。
- [ ] 页面在 1440px 和 390px 下无横向溢出。
- [ ] 对接明细中的必须确认项有结论，真实 Flask 接口联调完成并记录结果。
- [ ] 交付文档和截图已更新。

## 对接明细

见 `docs/report/trade-ui-handoff.md`。
```

## 附录 B：PR 文案

PR 标题建议：

```text
feat: 完成前端 B 交易与管理页面、模拟数据和真实请求层
```

PR 正文模板：

~~~~markdown
## 改动

- 新增/完善结算页、订单列表、订单详情、确认收货、取消订单、评价、钱包与流水、管理员充值、ECharts 统计页面。
- 增加前端 B 的模拟数据层，支持正常买家、未认证、余额不足、管理员和未登录预览；操作状态可在当前标签页连续演示。
- 增加可切换的真实 HTTP 请求层，通过 `trade-api.js` 在 mock 和 `/api/...` 接口之间切换。
- 增加交付说明和对接明细，补充页面截图。

## 复现步骤

1. 在项目根目录运行：

   ```powershell
   python -m http.server 8000 --bind 127.0.0.1 --directory frontend
   ```

2. 在同一标签页打开 `http://127.0.0.1:8000/trade/checkout.html?product_id=101&scenario=normal`。
3. 按 `docs/report/trade-ui.md` 的验收步骤操作，必要时点击顶部“重置模拟数据”。
4. 真实模式可用 `?api_mode=live` 在本机 Flask 环境中测试。

## 测试结果

- 浏览器自动化覆盖正常下单、确认收货、取消退款、评价、钱包流水、管理员充值、统计、未认证、未登录、余额不足、管理员权限和重置。
- 真实请求层用临时 HTTP 桩验证全部接口；详见 `docs/report/trade-ui.md` 第 6 节。
- 390px 视口下 6 个页面无横向溢出。

## 截图

- `docs/report/assets/trade-ui/checkout-success.png`
- `docs/report/assets/trade-ui/orders-buyer.png`
- `docs/report/assets/trade-ui/order-reviewed.png`
- `docs/report/assets/trade-ui/wallet.png`
- `docs/report/assets/trade-ui/admin-recharge.png`
- `docs/report/assets/trade-ui/admin-statistics.png`
- `docs/report/assets/trade-ui/statistics-mobile.png`

## 接口或 SQL 变化

- 本次未修改现有共享接口约定、后端代码或 SQL。
- 前端调用的 HTTP 接口及字段约定见 `docs/report/trade-ui.md` 第 3 节。
- 对接确认项见 `docs/report/trade-ui-handoff.md`。

## 关联 Issue

关联 Issue #<实际编号>。
~~~~
