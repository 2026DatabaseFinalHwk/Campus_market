# 前端 B · 交易与管理（阶段交付说明）

- 负责人：前端 B
- 负责目录：`frontend/trade/`、`frontend/mock/trade/`、`docs/report/trade-ui.md`
- 当前状态：结算、订单、评价、钱包、管理员充值和 ECharts 统计页面、模拟数据、真实 HTTP 请求层已完成；已按 PR #8 的评审意见完成 8 项修复并通过回归，等待前端 A 复核。真实 Flask 与 MySQL 联调仍待后端 A、B 交付接口。
- 分支与 PR：`feat/checkout-ui` 已推送到 `origin`，对应 PR #8。

## 1. 页面清单

| 页面 | 路径 | 主要功能 |
| --- | --- | --- |
| 结算 | `trade/checkout.html?product_id=101` | 读取商品与钱包、确认下单、未认证提示、余额不足提示、请求失败提示、下单成功回执、订单与钱包入口 |
| 我的订单 | `trade/orders.html` | 买入、卖出订单切换，订单卡片，订单状态与支付状态，空状态，刷新，分页 |
| 订单详情 | `trade/order.html?order_id=201` | 订单快照、买家或卖家操作、确认收货、取消订单、二次确认弹窗、评价表单、评价结果、钱包刷新 |
| 我的钱包 | `trade/wallet.html` | 可用余额、冻结余额、资金流水、分页、订单跳转、认证引导 |
| 管理员充值 | `trade/admin-recharge.html` | 管理员权限检查、用户编号与金额校验、备注、请求标识重试、充值回执、充值目标认证校验 |
| 交易统计 | `trade/admin-statistics.html` | 日期区间与快捷区间、完成订单数、成交额、近 7 天 ECharts 趋势图、按日明细表 |

公共页面元素：

- `trade/trade-shell.js` 提供模拟场景栏、交易内导航和站内链接生成。
- `trade/trade.css` 提供设计变量、通用按钮、表单、弹窗、状态标签、分页和提示样式。
- 页面内保留“返回集市”入口；最终是否替换为前端 A 的公共导航，待前端 A 确认接入方式。

## 2. 前端实现要点

### 2.1 交易权限与状态

- 买家身份不由前端传入；订单请求只提交 `product_id`、`expected_price`、`request_key`。
- 只有买家可以在待交付状态确认收货；买家、卖家或管理员可以取消待交付订单。
- 只有已完成订单的买家可以评价，评价表单只在订单已完成且买家尚未评价时出现。
- 确认收货和取消订单前均使用 `<dialog>` 二次确认；确认按钮在请求进行中禁用，避免重复提交。
- 确认、取消、评价成功后重新读取订单和钱包；确认/取消遇到网络或服务异常时先显示“操作结果待确认”，再重新查询订单状态，查询仍失败时提供手动刷新入口。统计页和多页列表重新读取接口，不把页面数字当作权威余额。
- 未认证用户进入结算或钱包时显示认证引导，并带上返回原页面的 `return_to` 参数。前端 A 已在 PR #10 中实现 `/market/verify.html?return_to=...` 和 `/market/login.html?return_to=...`，B 侧已完成审阅与联调；PR #10 合并后，B 侧再把 401 登录入口从 `/` 改为登录页。

### 2.2 金额与评价

- 金额按接口约定使用两位小数字符串。页面只在展示时格式化，不在页面中计算余额。
- 结算提交的 `expected_price` 使用当前商品返回的价格字符串。
- 评价评分为 1～5 的整数，正文选填；只有业务码为 `ALREADY_REVIEWED` 的 `409` 才按已评价处理并刷新订单。其他 `409` 保留评价表单，提示错误并重新读取订单，按实际状态决定是否继续允许评价。
- 管理员充值页把输入金额规范为两位小数字符串后提交，金额必须大于 0。

### 2.3 请求标识与重试

- 下单页进入可操作状态时生成一次 `request_key`；网络或服务错误（`0`/`5xx`）后重新提交沿用同一个键。价格变化、商品不可购买等明确的业务拒绝会重新读取商品；价格变化后须重新确认，新一次提交生成新的 `request_key`，商品不可购买时禁用下单按钮。
- 管理员充值表单以“用户编号、金额、备注”作为参数签名；签名不变的重试沿用原键，参数改变后生成新键。请求发出前把请求编号和参数保存到 `sessionStorage`，按管理员账号和 mock/live 模式隔离；刷新后只恢复表单与编号，不自动重提；成功或明确业务拒绝后清除，网络/服务异常时保留。
- 模拟后端也实现了相同标识与相同参数重复提交只返回原结果的逻辑。

### 2.4 错误展示

页面按统一的 `status`、`code`、`message` 处理错误：

- `401`：显示登录提示，不展示订单或钱包内容。
- `403`：区分 `STUDENT_VERIFICATION_REQUIRED` 认证引导和其他无权限提示；统计页首次加载遇到认证错误时切到明确错误页，不留在加载状态。
- `409`：展示业务提示，如余额不足、商品不可购买、重复评价或订单状态变化；部分操作会在冲突后重新读取订单。
- `0`/`5xx`：提示网络或服务异常；订单确认/取消先显示“待确认”并重新查询订单状态；下单、充值保留原请求标识，避免结果未知时重复提交。
- 不把 SQL、调用栈或连接配置显示给用户。

## 3. 请求层

### 3.1 结构

| 文件 | 作用 |
| --- | --- |
| `frontend/trade/trade-api.js` | 页面唯一依赖的请求门面；按模式分发到模拟后端或真实 HTTP |
| `frontend/trade/trade-http.js` | 真实模式：同源 `fetch`、JSON 序列化、查询参数、`ApiError` 归一化 |
| `frontend/trade/mock-api.js` | 模拟后端：权限、余额、订单、评价、请求标识和统计逻辑，状态通过 `sessionStorage` 管理 |
| `frontend/mock/trade/` | 示例响应和错误 JSON，页面通过 `mock-api.js` 读取 |

当前默认模式由 `trade-api.js` 中的 `DEFAULT_API_MODE = "mock"` 控制，联调时改为 `"live"` 即可调用真实接口。开发期还可用 URL 参数临时覆盖：

- `/trade/orders.html?api_mode=live`
- `/trade/orders.html?api_mode=mock`

真实模式下模拟场景栏和“模拟提示”卡片会自动隐藏；站内导航会保留开发期的 `api_mode` 参数。

> 交付正式版前，应把 `DEFAULT_API_MODE` 设为 `"live"`，并移除或限制 `api_mode` 覆盖，避免正式环境被强制切回模拟数据。

### 3.2 接口映射

| 页面操作 | 前端函数 | HTTP 接口 |
| --- | --- | --- |
| 当前用户 | `getMe()` | `GET /api/me` |
| 结算商品 | `getProduct(id)` | `GET /api/products/{id}` |
| 下单冻结 | `createOrder(payload)` | `POST /api/orders` |
| 订单列表 | `getOrders(options)` | `GET /api/orders?side=...&page=...&page_size=...` |
| 订单详情 | `getOrder(id)` | `GET /api/orders/{id}` |
| 确认收货 | `completeOrder(id)` | `POST /api/orders/{id}/complete` |
| 取消订单 | `cancelOrder(id)` | `POST /api/orders/{id}/cancel` |
| 评价 | `createReview(payload)` | `POST /api/reviews` |
| 钱包余额 | `getWallet()` | `GET /api/wallet` |
| 资金流水 | `getWalletTransactions(options)` | `GET /api/wallet/transactions?page=...&page_size=...` |
| 管理员充值 | `adminRecharge(payload)` | `POST /api/admin/recharge` |
| 管理员统计 | `getAdminStatistics(options)` | `GET /api/admin/statistics?start_date=...&end_date=...` |

### 3.3 真实模式验证

仓库内目前尚未出现 Flask 后端，因此使用一份**临时 Python HTTP 桩**（未提交）验证真实请求层。验证覆盖以上 12 个接口和完整页面流程：

1. 结算页通过 `GET /api/me`、`GET /api/products/101`、`GET /api/wallet` 读取数据并下单。
2. 订单列表、订单详情、确认收货、评价、钱包和流水均通过真实 HTTP 请求完成。
3. 购买 20 元商品后取消，余额与流水正确刷新。
4. 管理员身份通过 `GET /api/me` 取得，充值 `POST /api/admin/recharge` 成功，统计 `GET /api/admin/statistics` 和 ECharts 正常渲染。
5. 全程浏览器控制台 0 错误。

以上只能证明前端请求层与接口约定相符；**真实 Flask 接口、会话 Cookie 和数据库联调仍需在后端交付后重新执行**。

## 4. 模拟数据与场景

模拟数据保存在当前标签页的 `sessionStorage`，因此结算、订单、订单详情、钱包和管理员页面之间可以连续演示；刷新或新开标签页会使用新的模拟状态。

| 场景 | 当前用户 | 预期行为 |
| --- | --- | --- |
| 正常买家 | 小林，已认证 | 完整下单、确认、评价、取消、钱包和订单流程 |
| 未认证 | 小林，未认证 | 结算和钱包显示认证引导；不展示余额和下单按钮 |
| 余额不足 | 小林，已认证，钱包 20 元 | 点击下单收到余额不足错误，不冻结余额；使用独立预览数据集 |
| 管理员 | 管理员，已认证 | 可见管理员充值和交易统计入口 |
| 未登录 | 无会话 | 受限页面显示“请先登录” |

- 模拟数据初始有管理员给小林充值的 100 元、两条历史完成订单、一条卖家待交付订单，以及 20 元的第二件在售商品（商品编号 105），便于验收取消与退款路径。
- 模拟场景栏中的“重置模拟数据”会清空主数据集和余额不足数据集并刷新页面。
- 模拟数据和截图全部使用虚构账号、商品和时间，不包含真实邮箱、学号或令牌。

## 5. 本地运行

在项目根目录执行：

```powershell
python -m http.server 8000 --bind 127.0.0.1 --directory frontend
```

推荐验收入口（在同一标签页内操作；新标签页拥有独立的模拟数据）：

- 结算：<http://127.0.0.1:8000/trade/checkout.html?product_id=101&scenario=normal>
- 我的订单：<http://127.0.0.1:8000/trade/orders.html?scenario=normal>
- 我的钱包：<http://127.0.0.1:8000/trade/wallet.html?scenario=normal>
- 管理员充值：<http://127.0.0.1:8000/trade/admin-recharge.html?scenario=admin>
- 交易统计：<http://127.0.0.1:8000/trade/admin-statistics.html?scenario=admin>

最终接入 Flask 后，应从 Flask 同源地址访问，页面会话 Cookie 才能生效。

## 6. 自测记录

### 6.1 静态检查

- `node --check` 通过全部 `frontend/trade/*.js`。
- HTML 审计通过：6 个页面均无重复 `id`，`aria-labelledby`、`aria-describedby`、`for` 引用均存在，页面引用的脚本和样式文件存在。
- 模拟数据 JSON 全部可解析。

### 6.2 浏览器交互验证

使用无头 Chrome 和临时测试脚本验证，均无控制台错误：

| 验证项 | 预期与实际结果 |
| --- | --- |
| 正常下单 | 订单 `#201` 创建，商品已预订，钱包由 100/0 更新为 70/30 |
| 确认收货 | 订单完成、支付已结算，钱包 70/0，评价表单出现 |
| 评价 | 提交 4 星/5 星后显示评价内容，订单列表标记“已评价” |
| 买家取消 | 订单已取消/已退款，钱包恢复 100/0，商品恢复在售 |
| 卖家取消 | 卖家侧订单已取消/已退款，卖家余额不变 |
| 管理充值 | 用户 1 充值 50 后钱包 120/0；未认证用户 4 被拒绝 |
| 统计 | 完整流程后近 7 天 3 笔、160 元；点击“今日”为 1 笔、30 元；ECharts 容器和按日表单正常 |
| 权限 | 未认证、未登录、普通用户访问管理员页面均按预期提示 |
| 移动端 | 390px 视口下 6 个页面宽度 390/390，无横向溢出 |
| 重置 | 订单清空，余额回到 100/0，流水回到初始充值 |

### 6.3 真实请求层验证

使用临时 HTTP 桩服务（`127.0.0.1:8001`）验证真实模式，覆盖下单、订单、确认、取消、评价、钱包、流水、充值、统计和 ECharts，全部成功且控制台 0 错误。该桩服务只是联调前的接口契约验证，不是后端 B 的交付物，也没有提交到仓库。

### 6.4 尚未完成的验证

- 使用后端 A/B 的真实 Flask 接口和会话 Cookie 联调。
- 真实 MySQL 数据下的订单、钱包、充值和统计核对。
- 前端 A 登录页、认证页和最终公共导航接入后的完整验收。
- 与 PPT + Pre 负责人一起按最终实测环境录制演示。

### 6.5 PR #8 评审问题修复回归（2026-12-19）

针对前端 A 在 PR #8 提出的 8 项问题，用临时 HTTP 桩、浏览器注入异常响应/延迟和正常模拟数据重新验证：

| 评审项 | 回归结果 |
| --- | --- |
| 充值请求刷新后重复入账风险 | 注入“服务端已充值但响应丢失”后，页面保留“待确认”并保存请求编号与参数；刷新后恢复原表单且不自动重提；再次提交沿用同一 `request_key`，余额只增加一次，成功后清除记录。不同管理员使用不同的存储键。 |
| 下单成功后显示旧余额 | 注入下单成功但钱包刷新失败，成功回执保留并显示“余额刷新失败”，不再把旧余额标为“已更新”；提供“重新刷新余额”，重试成功后显示最新余额。 |
| 订单页钱包请求竞态 | 延迟首次钱包请求，取消订单后新余额为 100/0；旧请求随后返回 70/30 时被忽略，页面保持 100/0。 |
| 价格变化/商品不可购买后重复提交 | 101 价格从 30 改为 35 后，下单按钮在核对商品时禁用，刷新后显示新价格并要求再次确认，第二次提交使用新的请求编号；商品改为已售出后按钮禁用并显示“已售出”。网络异常时两次请求保持同一请求编号。 |
| 订单操作结果与提示矛盾 | 确认收货已在服务端成功但响应丢失时，先显示“操作结果待确认”，重新查询后显示“确认收货成功”；重新查询失败时显示手动刷新入口，刷新页面后读取到已完成状态。 |
| 下单成功后仍显示余额不足 | 余额 100 元、商品 90 元下单成功后剩余 10 元，成功面板保留，余额不足提示隐藏。 |
| 评价 409 错误判断 | 注入 `ORDER_NOT_COMPLETED` 的 409 后，页面保留评价表单和已选评分/正文，提示错误并刷新订单，不显示“已经评价过”；再次提交成功后正常显示评价。 |
| 统计页首次加载认证错误 | 管理员统计首次请求返回 `STUDENT_VERIFICATION_REQUIRED` 时，页面切到错误页并显示认证入口和重新加载按钮，不再停留在加载状态。 |

同时重跑了正常模拟流程（含 390px 视口 6 个页面无横向溢出）、真实 HTTP 请求层流程以及移动端宽度检查；本轮回归无运行时异常。

## 7. 截图

### 结算成功

![结算成功，钱包可用 70 元、冻结 30 元](assets/trade-ui/checkout-success.png)

### 订单列表

![买家待交付订单列表](assets/trade-ui/orders-buyer.png)

### 订单评价

![已完成订单显示评价](assets/trade-ui/order-reviewed.png)

### 钱包与流水

![钱包余额和资金流水](assets/trade-ui/wallet.png)

### 管理员充值

![管理员充值成功回执](assets/trade-ui/admin-recharge.png)

### 交易统计

![ECharts 统计和按日明细](assets/trade-ui/admin-statistics.png)

### 移动端统计页

![移动端交易统计页](assets/trade-ui/statistics-mobile.png)

截图均来自独立预览模式，顶部显示模拟场景栏；正式接口联调后会重新补拍。

## 8. 待协作与已知缺口

完整的对接对象、编号、确认内容和 Issue/PR 文案见 [trade-ui-handoff.md](trade-ui-handoff.md)。以下为摘要：

- **前端 A**：PR #10 已提供 `/market/verify.html?return_to=...` 和 `/market/login.html?return_to=...`，B 侧已完成审阅与联调；待 PR #10 合并后，B 侧再把 401 登录入口从 `/` 改为登录页。PR #10 报告允许交易页继续使用自己的请求封装与导航；最终是否统一视觉仍可由组长确认。
- **后端 A**：会话和 `GET /api/me` 字段；`GET /api/products/{id}` 的结算字段；Flask 对 `/trade/` 的托管与 `trade_bp` 注册。
- **后端 B**：
  - 订单列表和详情是否返回 `buyer_id`、`seller_id`、`reviewed`、`review` 等字段，以便判断角色和避免已评价订单再次出现评价表单。
  - 管理员充值响应是否返回 `transaction_id`、`user_id`、`available_balance`、`frozen_balance`。
  - `start_date`、`end_date` 的时区与含首尾日期约定；当前趋势图会对最近 7 天发起 7 次单日统计请求。
  - 管理员充值页目前只能手动输入 `user_id`，是否新增用户查询接口。
  - 评价正文为空时发送空字符串还是 `null`。
- **组长或仓库对接人**：PR #8 已创建并已请求前端 A 复核；是否拆分 PR、Issue #7 的认领与最终合并仍由组长确认。仓库是否接受本地 ECharts 文件另见 [trade-ui-handoff.md](trade-ui-handoff.md) 的 LEAD-2。

## 9. 文件清单

新增或在本次任务中修改的前端 B 文件：

- `frontend/trade/checkout.html`、`checkout.js`
- `frontend/trade/orders.html`、`orders.js`、`orders.css`
- `frontend/trade/order.html`、`order.js`
- `frontend/trade/wallet.html`、`wallet.js`、`wallet.css`
- `frontend/trade/admin-recharge.html`、`admin-recharge.js`
- `frontend/trade/admin-statistics.html`、`admin-statistics.js`、`admin.css`
- `frontend/trade/trade-api.js`、`trade-http.js`、`trade-shell.js`、`trade-utils.js`、`trade.css`
- `frontend/trade/api-error.js`、`mock-api.js`
- `frontend/trade/favicon.svg`
- `frontend/trade/vendor/echarts.min.js`、`vendor/README.md`
- `frontend/mock/trade/*.json`
- `docs/report/trade-ui.md`、`docs/report/trade-ui-handoff.md` 及本目录的截图
