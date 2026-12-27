# Campus_market · 校园二手交易集市

A campus second-hand marketplace for our database course project.

访客可搜索商品，登录后可收藏。学生通过[平台认证](#学生认证)后可以发布闲置物品、用模拟余额购买并评价。每条商品对应一件物品，同一个账号可买可卖。管理员发放模拟余额，下单时冻结款项，线下交付并确认收货后卖家到账，申报交付前无争议取消则原路解冻，申报后逾期转人工处理。不涉及真实充值、提现或第三方支付。

**本地演示**　网页、Flask 接口和 MySQL 已接通。第一次运行请看[启动和演示说明](backend/README.md)。装好依赖后，在项目根目录执行 `.\.venv\Scripts\python.exe -m backend --demo`，按终端提示设置演示账号密码，打开[本机集市](http://127.0.0.1:5000/?api_mode=live)。演示库 `campus_market_demo` 独立保存订单和余额，不用手动导入 SQL。下方的首次建库教程用于另行准备 `campus_market`。

**体验新版**　如果已经跑过演示，先用 `Ctrl+C` 停止旧服务。在项目根目录执行 `.\.venv\Scripts\python.exe -m backend --demo --enrich`。会保留原交易，全新扩充库共有 107 件在售商品、120 笔成交、15 笔取消和 81 条评价。每件在售商品配一张独立的[本地示意照片](frontend/market/photos/SOURCES.md)。已导入的批次会跳过。下次正常使用 `--demo` 即可。[按三个角色体验个人中心、议价、纠纷和统计](backend/README.md#用三个账号走一遍新版功能)。

[六人分工](#六人分工) · [学生认证](#学生认证) · [并行开发](#并行开发) · [首次建库](#首次建库) · [已有数据库](#已有数据库) · [常见问题](#常见问题) · [接口约定](#接口约定) · [协作流程](#协作流程) · [联调验收](#联调验收)

**逛集市和处理订单**　商品详情按同类、同校区优先展示最多 4 件其他在售商品。个人中心的“交易待办”分别统计买入和卖出中的订单，优先提示即将到期的交易。管理员从“管理待办”进入未处理的争议和举报，或直接进入统计、资金核账页面。

**答辩演示**　用三个独立的浏览器会话分别登录买家、卖家和管理员。买家购买一件商品，管理员从“管理后台 → 资金核账”查看冻结余额。卖家标记已交付、买家确认收货后，再点“重新核账”，核对冻结额和可用余额的变化。进入“交易统计”查看成交额与上一个等长时段的变化。详见[核账口径与索引实验](database/README.md#管理后台资金核账)。

**六人局域网联调**　Windows 主机装好依赖后，在项目根目录运行 `.\Start-LAN.cmd`。全组用浏览器打开同一个地址即可。数据保存在主机的演示库里。[连接、账号及手机验收步骤](backend/README.md#手机访问)

## 六人分工

**A 组负责把商品发布出来，B 组负责把交易完成。** 下表按模块列出分工和验收标准。本轮由组长接手两组后端的实现和联调，前端 A、B 分别核对各自页面。其他成员按 [Issues](https://github.com/2026DatabaseFinalHwk/Campus_market/issues) 中的认领情况协作。

| 角色 | 今天就能开始的任务 | 最终交付与验收 |
| --- | --- | --- |
| 前端 A · 账号与商品 | 用[商品示例](#两个联调示例)做首页、搜索、详情和无结果提示，先交公共导航与样式 | 注册登录、校园邮箱认证与状态展示、分类筛选、发布与编辑、图片、上下架、我的发布、收藏、卖家星级。买家能从详情进入 B 的结算页 |
| 后端 A · 账号与商品 | 搭建 Flask 入口，先交启动说明、会话读取、分类和商品列表查询 | 负责[账号与商品接口](#账号与商品接口)，实现邮箱核验与通用认证检查，验证登录、筛选、收藏、图片顺序和商品归属 |
| 前端 B · 交易与管理 | 用模拟数据做结算页，覆盖未认证、余额不足和下单成功 | 买卖订单、确认与取消、评价、钱包与流水、管理员充值、ECharts 统计。操作后刷新订单和余额 |
| 后端 B · 交易与管理 | 在本地测试库用虚构账号验证充值、冻结和解冻，先交钱包查询与下单接口 | 负责[交易与管理接口](#交易与管理接口)，复用 A 的认证检查，验证交易权限、结算、退款、评价、重复提交、并发购买与统计金额 |
| PPT + Pre · 制作与主讲 | 用现有 [E-R 图](docs/marketplace-v2.md) 和[交易规则](#交易规则)做提纲，写一份可按步骤演示的讲稿 | 维护唯一一份演示文稿，收集实测截图，准备演示视频与答辩问题，负责计时彩排和现场主讲 |
| 组长 · 机动支援 | 检查环境与演示数据，协调接口分歧，优先解决会卡住多人的问题 | 按需要接手独立小任务，协助数据库变更、跨组联调、核账和发布。日常 PR 由有写入权限的对接人互审合并 |

前端做模拟页面、主讲准备材料时可直接跳到[下载项目](#2-第一次下载项目)，暂时不用装 MySQL。预览静态页面可以用 Python 3。两位后端各自按[首次建库](#首次建库)准备本地环境。

**统一技术栈**　浏览器端使用 HTML、CSS、JavaScript，样式可选 Bootstrap，图表用 ECharts。服务端使用 Python、Flask 和 PyMySQL，数据库用 MySQL 8.4。接口用 Apifox 或 Postman 测试，代码和文档通过 Git 与 GitHub 协作。浏览器请求 Flask 接口，由 Flask 访问 MySQL。

## 学生认证

**云端集市计划使用[中大统一认证](deploy/SYSU.md)。** 学校批准接入并完成联调后，学生从校方网站返回时可自动创建或复用账号。待开通版本保留访客浏览和已有内测账号。统一认证模式不发邮件。

**课堂演示使用虚构邮箱。** 启动时加 `--demo`，注册后填写如 `lin07@campus.example`，在启动服务的终端查看验证码。内置账号已经通过演示认证。演示库不会发送真实邮件。

**校园邮箱注册**需要单独启用[发信配置](deploy/EMAIL.md)。仅接受中大 `@mail2.sysu.edu.cn` 学生邮箱。验证通过后建号并自动登录，旧账号也可登录后绑定邮箱。该流程确认邮箱使用权，不能证明实时学籍。

| 用户状态 | 允许操作 | 需先完成认证的操作 |
| --- | --- | --- |
| 访客 | 浏览、搜索、查看详情 | 先登录，再按下列规则操作 |
| 已登录、未认证 | 收藏、管理收藏、进入认证页、下架自己的在售商品 | 发布或重新上架、下单、查看个人钱包和流水 |
| 已认证 | 使用买卖和钱包功能，仍须满足商品归属、订单权限与余额条件 | 无额外认证步骤 |

- **前端 A** 维护 `/market/verify.html`。用户登录后输入校园邮箱、收取验证码、提交验证。成功后重新获取 `GET /api/me`，页面根据 `verification_method` 显示认证方式。
- **后端 A** 校验邮箱所属域名是否在学校域名白名单内。验证码与本次登录用户及邮箱绑定，设有效期、重发间隔和尝试上限，成功后失效。通过后一次性写入认证方式、时间、状态及已核验信息。待验证的邮箱不占用唯一索引，验证码和学校密码不写入 `users`。
- **前端 B** 在结算和钱包页遇到 `403 STUDENT_VERIFICATION_REQUIRED` 时引导用户进入认证页，认证后返回原页面重新确认价格，不能自动扣款。
- **后端 B** 在下单、查钱包和流水前调用后端 A 的 `require_verified_student()`。A 在发布和重新上架前调用同一检查。每次从数据库核对当前状态，不能只靠前端隐藏按钮。管理员充值仍需管理员权限，收款用户须通过认证。
- **已有交易** 保留订单查询、确认收货、取消退款和评价的原有权限，避免旧用户的冻结余额无法结算。已有钱包与资金记录保持不变。

[007 升级脚本](database/007_student_verification.sql) 只扩展 `users`。新旧账号初始均为未认证，`is_verified=0`，其余四个认证字段为 `NULL`。邮箱认证写入 `school_email` 并保留空学号，只有经学校核实的学号才写入 `student_id`。详见[字段说明](docs/database-design.md#users用户)。公开仓库只使用虚构数据，截图和测试日志不得包含真实学号、邮箱、验证码或接入参数。

## 并行开发

### 文件由谁维护

下表按模块约定文件归属。修改公共文件前先和相关成员确认，独立提交小 PR。

| 维护人 | 独立文件或目录 | 公共部分 |
| --- | --- | --- |
| 前端 A | `frontend/index.html`、`frontend/market/`、`frontend/mock/market/` | `frontend/shared/` 下的 `base.css`、`nav.js` 和 `api.js` |
| 前端 B | `frontend/trade/`、`frontend/mock/trade/`，包含结算、订单、钱包和管理页面 | 在 `trade/` 内维护自己的样式、图表、请求函数和测试样例 |
| 后端 A | `backend/market/`、`tests/market/` | `backend/app.py`、`backend/db.py`、`backend/auth.py`、依赖清单、配置样例、静态页面托管和蓝图注册 |
| 后端 B | `backend/trade/`、`tests/trade/` | 在 `backend/trade/__init__.py` 导出 Flask 蓝图 `trade_bp`，由后端 A 在蓝图合入后挂到 `/api`，路由内部写 `/orders` 等相对路径 |
| PPT + Pre | `docs/presentation/` 中的提纲、讲稿和演示文稿 | 从各组 PR 获取截图和操作步骤，统一更新演示材料 |
| 组长 | 按 Issue 认领的文件、跨模块测试和必要的 SQL 迁移 | 协调 README 的公共约定和数据库设计。接手已有文件前先与原负责人约好范围 |

### 先约好三个交接点

1. **商品详情到结算**　前端 A 的购买按钮只跳转到 `/trade/checkout.html?product_id=101`。前端 B 用编号查询最新详情，展示价格，买家确认后才发 `POST /api/orders`。下单按钮和重试逻辑只写在 B 的页面。`101` 是示例，联调时换成实际商品编号。
2. **页面到接口**　前端 A 提供 `shared/api.js`，导出 `request(path, options)`。调用方传完整路径如 `/api/wallet`，成功得到解析后的 JSON，失败收到含 `status, code, message` 的错误。各组在自己的目录封装商品或交易请求，逐个接口切换模拟数据和真实请求。公共文件未合并前直接读本组样例即可。
3. **登录到交易**　后端 A 提供 `get_db()` 和 `current_user()`。前者返回当前请求的 PyMySQL 连接，后者返回含 `user_id, role, is_verified, verification_method` 的用户字典或未登录时的 `None`。两个函数分别放在 `backend/db.py` 和 `backend/auth.py`。后端 B 可以在独立的 Flask 测试应用中注册 `trade_bp`，用测试替身提供身份和连接。正式接口统一从会话取身份，禁止接收前端传入的操作人编号。

### 按功能分批联调

| 阶段 | A 组同时做 | B 组同时做 | 主讲与组长 |
| --- | --- | --- | --- |
| 第一批 · 各自跑通 | 前端用样例显示教材，后端用接口工具查到本地商品 | 前端直接打开结算页，后端用测试会话验证钱包和下单 | 主讲整理流程图，组长协助排查环境问题 |
| 第二批 · 组内联调 | 接入登录、学生认证、发布、搜索、详情与收藏。刷新后仍能搜到新商品 | 接入充值、下单、确认、取消、评价和统计。重试不重复冻结 | 主讲收集两组截图，组长复现异常和核对流水 |
| 第三批 · 跨组验收 | 从真实商品详情进入结算，交易后复查商品状态与卖家星级 | 使用 A 的真实会话及商品，依次演示成功和取消两种结果 | 按[联调验收](#联调验收)核账、录制和排练 |

手动导入 001～017 的新项目库只有分类。`--demo` 自动准备虚构管理员、买家、卖家、30 元教材和 20 元台灯。联调时使用页面显示的真实编号。以下编号仅作前端预览示例。

| 前端 B 暂时需要的 A 组接口 | 可直接保存为 JSON 的模拟响应 |
| --- | --- |
| `GET /api/me` | `{"user_id":1,"username":"buyer","nickname":"小林","role":"user","is_verified":true,"verification_method":"email","verified_at":"2026-12-14T15:00:00+08:00"}` |
| `GET /api/products/101` | `{"product_id":101,"title":"数据库教材","price":"30.00","status":"on_sale","seller_id":2,"description":"九成新","listing_tag":"附笔记","image_urls":[],"star_rating":null,"review_count":0}` |

测试未认证用户时，把样例的 `is_verified` 改为 `false`，同时把 `verification_method` 和 `verified_at` 设为 `null`。模拟数据仅限前端预览和独立测试。

**预览页面**　前端创建各自的页面和样例后，在项目根目录运行下面的命令。A 打开 `http://127.0.0.1:8000/`，B 可直接打开 `http://127.0.0.1:8000/trade/checkout.html?product_id=101`。按 `Ctrl+C` 停止预览。

```powershell
python -m http.server 8000 --bind 127.0.0.1 --directory frontend
```

上面的 8000 端口只用于静态预览。联调时只启动[后端服务](backend/README.md)，从终端显示的同一地址访问网页和接口。用不同浏览器或无痕窗口分别登录买家和卖家。

## 首次建库

**GitHub 提供的是建库脚本。** 每人将仓库克隆到自己的电脑，再把 SQL 导入自己的 MySQL。组员之间的账号、商品和余额不会自动同步。已有 `campus_market` 库的同学请看[已有数据库](#已有数据库)。

### 1. 准备工具

以下示例使用 Windows PowerShell。代码块里的命令不带提示符，`PS …>` 表示 PowerShell，`mysql>` 表示已进入 MySQL 客户端。

1. 安装 [Git for Windows](https://git-scm.com/install/windows)。写代码或提交文档的组员用自己的 GitHub 账号接受仓库邀请，确认有写入权限。公开仓库即使只有读取权限也能克隆。
2. 安装 [MySQL Community Server 8.4](https://dev.mysql.com/downloads/mysql/8.4.html)。Windows 新手建议选 MSI，使用 MySQL Configurator 完成服务器配置，记住本机 `root` 密码及端口。建议使用默认端口 `3306`，勾选随 Windows 启动服务。已装好服务器的同学无需重装。仅安装 Workbench 无法提供数据库服务。
3. 后端开发或运行 Python 测试另需 [Python 3.10 或以上](https://www.python.org/downloads/)。只导入 SQL 不需要 Python。仓库现有三个数据库测试只使用 Python 标准库。

重新打开 PowerShell，逐条确认命令可用。`mysql --version` 只检查客户端，下一步登录成功才能证明服务端可连接。

```powershell
git --version
mysql --version
python --version
```

### 2. 第一次下载项目

在想存放项目的**父目录**打开 PowerShell。只需克隆一次，已经有项目目录时不要在里面再克隆一份。

```powershell
git clone https://github.com/2026DatabaseFinalHwk/Campus_market.git
cd Campus_market
git status
Get-ChildItem .\database
```

确认当前目录有 `README.md`、`database/`、`docs/`，能看到 `001` 至 `017` 和 `check_marketplace.sql`。下文所说的“项目根目录”指这里。协作开发请用 `git clone`，下载 ZIP 不包含 Git 历史。

### 3. 启动本机 MySQL 并登录

用 MSI 配置过服务的同学可以按 `Win + R`，输入 `services.msc`，找到本机 MySQL 服务，确认状态为“正在运行”。手动安装版按自己的安装配置启动 `mysqld`，前台启动时保留服务器窗口，另开 PowerShell 回到项目根目录。

在**项目根目录的 PowerShell** 中执行下列命令。端口有变化就替换 `3306`。输入自己的 MySQL 密码时屏幕不会显示字符，输完按回车。

```powershell
mysql --no-defaults --default-character-set=utf8mb4 -h 127.0.0.1 -P 3306 -u root -p
```

看到 `mysql>` 后，逐行查询服务端版本和数据库清单。

```sql
SELECT VERSION();
SHOW DATABASES;
```

- 还没有 `campus_market` 库，继续第 4 步。`001` 会创建数据库。
- 已有同名库，先执行 `USE campus_market;` 和 `SHOW FULL TABLES;`。确认是自己刚建的空库才继续第 4 步。如果已有表或不清楚来源，输入 `exit` 返回 PowerShell，转到[已有数据库](#已有数据库)。

### 4. 依次导入 SQL

以下命令只在 `mysql>` 中执行。**一次执行一行**，当前文件完成且没有 `ERROR` 再执行下一行。不要把多条 `SOURCE` 拼在同一行。脚本使用相对路径，命令中的 `/` 可以直接保留。

```sql
SOURCE database/001_schema.sql;
SOURCE database/002_seed_categories.sql;
SOURCE database/003_wallet_schema.sql;
SOURCE database/004_wallet_routines.sql;
SOURCE database/005_marketplace_schema.sql;
SOURCE database/006_marketplace_logic.sql;
SOURCE database/007_student_verification.sql;
SOURCE database/008_order_messages.sql;
SOURCE database/009_market_fields.sql;
SOURCE database/010_inbox.sql;
SOURCE database/011_protection.sql;
SOURCE database/012_management.sql;
SOURCE database/013_negotiated_purchase.sql;
SOURCE database/014_campus.sql;
SOURCE database/015_fulfillment.sql;
SOURCE database/016_reports.sql;
SOURCE database/017_notifications.sql;
```

| 文件 | 完成的工作 |
| --- | --- |
| [001](database/001_schema.sql) · [002](database/002_seed_categories.sql) | 创建数据库、8 张基础表和 5 个公共分类 |
| [003](database/003_wallet_schema.sql) · [004](database/004_wallet_routines.sql) | 添加钱包、付款、流水 3 张表及充值、冻结、结算、退款逻辑 |
| [005](database/005_marketplace_schema.sql) · [006](database/006_marketplace_logic.sql) | 增加开户时间、商品标签、订单标签快照，安装评价过程、触发器和视图 |
| [007](database/007_student_verification.sql) | 给 `users` 增加 5 个认证字段、2 个唯一索引和 3 个检查约束 |
| [008](database/008_order_messages.sql) | 新增订单留言表，保存买卖双方在待交付阶段的面交约定 |
| [009](database/009_market_fields.sql) | 个人资料、账号停用、商品成色和面交字段，订单快照与交付期限 |
| [010](database/010_inbox.sql) | 商品咨询、议价、咨询消息和订单已读位置 |
| [011](database/011_protection.sql) | 订单争议、商品举报和退款触发器 |
| [012](database/012_management.sql) | 管理员操作记录及取消订单审计触发器 |
| [013](database/013_negotiated_purchase.sql) | 更新下单过程，按当前买家的有效报价或公开标价冻结金额 |
| [014](database/014_campus.sql) | 独立商品校区，迁移旧描述末尾的校区，增加筛选和成交日期索引 |
| [015](database/015_fulfillment.sql) | 卖家申报交付、双方补充说明、超时转人工和争议结算 |
| [016](database/016_reports.sql) | 隐藏违规商品并保留订单与资金记录，受限商品退款后不自动上架 |
| [017](database/017_notifications.sql) | 站内通知、事件去重和买家撤回报价 |

### 5. 验收结构和初始数据

在 `mysql>` 中逐行执行，核对结果后用 `exit` 回到 PowerShell。

```sql
SOURCE database/check_marketplace.sql;
USE campus_market;
SHOW FULL TABLES;
SELECT category_id, category_name FROM categories ORDER BY category_id;
```

| stage | 基础表 | 视图 | 存储过程 | 触发器 | 005 字段 | 标签约束 | 007 字段 | 007 唯一索引 | 007 检查约束 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `READY` | 20 | 2 | 5 | 26 | 3 | 2 | 5 | 2 | 3 |

`SHOW FULL TABLES` 中的 22 行包含 20 张表和 2 个视图。分类应包含**教材书籍、数码产品、生活用品、文体用品、其他**。以查询结果为准，不在代码中写死分类编号。新库里的用户数和商品数均为 0 属于正常情况。`READY` 检查项目结构，不检查分类、余额或页面功能。

## 已有数据库

在项目根目录的 PowerShell 中执行 `git status`。有本地修改时先在原分支保存工作。工作区干净后更新脚本。

```powershell
git switch main
git pull --ff-only origin main
```

进入 MySQL 后运行 `SOURCE database/check_marketplace.sql;`。需要升级时先暂停应用写入，按[升级与备份说明](database/README.md)操作。每次完成对应步骤后重新检查。

| 检查结果 | 处理方式 |
| --- | --- |
| `NEED_003` | 核对基础表与分类后，运行 `SOURCE database/003_wallet_schema.sql;` |
| `NEED_004` | 运行 `SOURCE database/004_wallet_routines.sql;` |
| `BASELINE` | 已装钱包版，依次执行 `005`、`006`，一次一行 |
| `NEED_006` | 确认 `005` 已成功，再单独执行 `SOURCE database/006_marketplace_logic.sql;` |
| `NEED_007` | 已完成 `006`，只运行 `SOURCE database/007_student_verification.sql;`，再运行 `SOURCE database/check_marketplace.sql;` |
| `NEED_008` | 已完成 `007`，运行 `SOURCE database/008_order_messages.sql;` 后再次执行检查 |
| `NEED_009` | 运行 `SOURCE database/009_market_fields.sql;` 后再次自检 |
| `NEED_010` | 运行 `SOURCE database/010_inbox.sql;` 后再次自检 |
| `NEED_011` | 运行 `SOURCE database/011_protection.sql;` 后再次自检 |
| `NEED_012` | 运行 `SOURCE database/012_management.sql;` 后再次自检 |
| `NEED_013` | 运行 `SOURCE database/013_negotiated_purchase.sql;` 后再次自检 |
| `NEED_014` | 运行 `SOURCE database/014_campus.sql;` 后再次自检 |
| `NEED_015` | 运行 `SOURCE database/015_fulfillment.sql;` 后再次自检 |
| `NEED_016` | 运行 `SOURCE database/016_reports.sql;` 后再次自检 |
| `NEED_017` | 运行 `SOURCE database/017_notifications.sql;` 后再次自检 |
| `READY` | 已升级到 `017`，单独核对 5 个分类 |
| `CHECK_REQUIRED` 或任何报错 | 暂停执行，记录脚本名和完整错误，联系组长协调排查。不要删库重建 |

Git 只同步项目文件。切换分支、拉取或回退提交都不会自动修改 MySQL 数据。历史订单缺失的标签、旧钱包未知的开户时间可保留为 `NULL`。

## 常见问题

| 遇到的情况 | 处理方式 |
| --- | --- |
| PowerShell 找不到 `git` 或 `mysql` | 确认软件已安装并将其命令目录加入 PATH，重开终端。也可将登录命令开头的 `mysql` 换成 `& "C:\Program Files\MySQL\MySQL Server 8.4\bin\mysql.exe"`，以实际路径为准 |
| `ERROR 2003 / 10061` | 先检查服务器是否启动、主机与端口是否正确。`mysqld` 启动服务，`mysql` 连接服务，服务已运行时不要再启动第二个实例 |
| `ERROR 1045` | 核对本机 MySQL 用户、密码与连接权限。不要把密码发到群或 Issue |
| `Failed to open file ... error: 2` | 输入 `exit`，在 PowerShell 用 `Get-Location` 和 `Test-Path .\database\001_schema.sql` 检查位置，后者返回 `True` 再从此处登录 |
| 版本为 `READY` 但缺少公共分类 | 确认连接的是本项目数据库，再运行 `SOURCE database/002_seed_categories.sql;`，重新查询分类 |

## 接口约定

**以下是前后端共用的第一版契约。** [后端说明](backend/README.md)包含安装、启动、实测与核账步骤。变更接口前在 Issue 贴出新旧请求和响应，先与使用方确认，再由一人更新本节和对应样例。

### 请求、响应与权限

- 前后端采用同源访问。统一前缀 `/api`，查询参数写在 URL。除图片上传外，POST、PATCH 的请求体使用 `Content-Type: application/json`。响应使用 UTF-8 JSON，字段名使用小写下划线。
- 登录后使用 Flask 会话 Cookie。后端从会话取得当前用户编号，查询其权限。注册只能创建普通账号。买家、卖家和操作人身份不能由客户端指定。管理员充值时的 `user_id` 表示收款用户。用户资料和登录响应不返回密码或密码哈希。
- 资源编号为正整数，路径中的 `{id}` 替换为实际编号。金额单位为元，传两位小数字符串，如 `"30.00"`。后端用 `Decimal` 对接 MySQL `DECIMAL`。时间统一用带时区的 ISO 8601 格式，如 `2026-12-14T15:00:00+08:00`。SQL 空值对应 JSON `null`。
- 列表查询使用 `page` 和 `page_size`，默认从第 1 页开始，每页 20 条，最多 100 条。返回 `items`、`total`、`page`、`page_size`。无结果时返回空数组及总数 0。
- 成功直接返回 JSON 对象。注册、上传图片、发布商品、发送留言和首次评价成功返回 `201`。其他成功操作返回 `200`，包括充值、下单以及相同请求的成功重试。失败统一返回 `code` 和 `message`。参数错误 `400`、未登录 `401`、无权限 `403`、资源不存在 `404`、余额不足、重复评价或同一请求标识携带不同参数 `409`、服务异常 `500`。不要把 SQL、调用栈或连接配置返回给前端。

### 接口清单

以下路径已包含 `/api`。每组前端按表中字段制作模拟数据，后端在 PR 中附上对应的真实响应。未登录、无权限和业务失败也要提供示例。

#### 账号与商品接口

前端 A 与后端 A 对接。前端 B 也会调用 `GET /api/me` 获取登录用户和 `GET /api/products/{id}` 获取结算商品。

| 方法与路径 | 用途与主要字段 |
| --- | --- |
| `GET /api/auth/options?include=public_trials` | 仅[明确开启公开体验](deploy/COURSE.md)的独立课程内测站附加 `public_trials`，内含两个共享测试账号的公开口令。禁止缓存，禁止用于个人账号 |
| `GET /api/auth/options` | `demo` 表示演示库，`pilot` 标识内测账号名单，启用邮件时另返回 `email_registration: true` 和 `email_domains` |
| `POST /api/register/email/send` | 访客提交 `school_email`，真实邮件模式返回 `sent, retry_after, expires_in` |
| `POST /api/register` | `username, password, nickname`。真实邮件模式还需同浏览器提交 `school_email, code`，成功创建后自动登录并返回当前用户 |
| `POST /api/login` · `POST /api/logout` · `GET /api/me` | 登录提交 `username, password`，退出清除会话，当前用户返回 `user_id, username, nickname, role, is_verified, verification_method, verified_at`。`is_verified` 是 JSON 布尔值 |
| `POST /api/verification/email/send` | 仅登录用户，提交 `school_email`，发送成功返回 `sent: true`，真实邮件还返回重发和过期秒数。不回传验证码 |
| `POST /api/verification/email/confirm` | 提交 `school_email, code`，验证码按字符串传递。成功返回与 `GET /api/me` 相同的对象 |
| `GET /api/categories` | 获取分类编号和名称 |
| `POST /api/images` | 已认证用户上传一张 JPEG，直接发送 `image/jpeg` 二进制数据，最多 5 MiB，最长边 1600 像素。成功返回 `201` 和 `image_url`，按展示顺序填入商品的 `image_urls` |
| `GET /api/products` · `GET /api/products/{id}` | 市场默认展示在售商品，列表可传 `q, category_id, campus, min_price, max_price, sort, page, page_size`。关键词覆盖标题、描述、标签和校区。列表可选 `view=card` 省去描述正文和面交地点，搜索范围不变。价格含端点，排序值为 `latest`、`price_asc` 或 `price_desc`。详情含卖家昵称、星级与最近三条已成交评价 `recent_reviews` |
| `POST /api/products` · `PATCH /api/products/{id}` | 发布或编辑。发布传 `category_id, title, description, price`，可选 `campus, listing_tag, image_urls, item_condition, original_price, negotiable, meetup_location`。仅卖家可编辑本人商品，普通上下架只允许 `on_sale` 与 `offline` 互转 |
| `GET /api/me/products` · `GET /api/favorites` | 我的发布、我的收藏，均按登录用户查询 |
| `POST /api/favorites` · `DELETE /api/favorites/{id}` | 收藏传 `product_id`，取消时路径中的 `id` 为商品编号 |

**认证错误**　未登录返回 `401`。已登录但未认证的受限请求返回 `403` 和 `{"code":"STUDENT_VERIFICATION_REQUIRED","message":"请先完成学生认证"}`。非学校邮箱、验证码错误或过期返回 `400`，邮箱已绑定其他账号返回 `409`，请求过于频繁返回 `429`。验证失败时保留原绑定。注册与资料编辑不接收任何认证状态或学号字段。

商品详情至少包含[结算页样例](#按功能分批联调)中的全部字段。`image_urls` 按 `sort_order, image_id` 升序排列，无图返回 `[]`，列表封面 `image_url` 取第一张或 `null`。无评价时 `star_rating` 为 `null`，`review_count` 为 `0`。

#### 交易与管理接口

前端 B 与后端 B 对接。商品成交或取消后，前端 A 重新查询商品状态。买家评价后，商品详情重新读取卖家星级。

| 方法与路径 | 用途、权限及数据库入口 |
| --- | --- |
| `POST /api/orders` | 买家下单并冻结，传 `product_id, expected_price, request_key`，调用 `sp_purchase_product` |
| `GET /api/orders` · `GET /api/orders/{id}` | 列表传 `side=buyer` 或 `side=seller`。可按 `status=pending/completed/cancelled` 中的一个状态筛选。仅查询本人参与的订单，详情展示成交价、标题和标签快照、状态历史 `timeline`。按下单时保存的校区展示，旧订单缺少快照时才取商品当前校区 |
| `GET /api/orders/{id}/messages` | 仅订单买卖双方可读。默认取最新 20 条，页内按留言编号升序。使用 `before_id` 读取更早留言或 `after_id` 读取新增留言，二者互斥。`page_size` 为 1～100，超出时返回匹配的最新一页。响应含 `items, has_more, order_status, delivered_at` |
| `POST /api/orders/{id}/messages` | 待交付时提交 `content`，长度 1～500 字符，成功返回 `201` 和留言。后端在事务中锁定订单再检查状态，已结束返回 `409` |
| `POST /api/orders/{id}/complete` | 仅买家确认收货，调用 `sp_complete_order` |
| `POST /api/orders/{id}/deliver` | 仅卖家标记交付，返回 `delivered_at`。从交付起 48 小时内由买家确认，超时进入争议队列 |
| `POST /api/orders/{id}/disputes/statement` | 订单双方可提交 `dispute_id, statement` 补充面交说明 |
| `POST /api/orders/{id}/cancel` | 申报交付前且无争议时，买家、卖家或管理员可取消订单，调用 `sp_cancel_order` |
| `POST /api/reviews` | 仅已完成订单的买家，传 `order_id, rating, content`，评分为 1～5 的整数，正文可空，每单一次。调用 `sp_review_order` |
| `GET /api/wallet` · `GET /api/wallet/transactions` | 查询本人可用和冻结余额、分页流水。流水读 `v_wallet_ledger` 并按当前用户过滤，充值的 `order_id` 为空 |
| `POST /api/admin/recharge` | 仅管理员为其他用户充值，传 `user_id, amount, request_key, remark`，金额大于零，调用 `sp_admin_top_up` |
| `GET /api/admin/reconciliation` | 管理员按需核对模拟资金总额、逐户余额和订单支付，返回差额、异常数量及首个异常编号。未关联支付的订单单列 |

- 钱包返回 `available_balance, frozen_balance`。充值额外返回 `transaction_id, user_id`。流水条目包含 `kind, order_id, available_delta, frozen_delta, available_after, frozen_after, created_at`。
- 订单详情至少返回 `order_id, product_id, product_title, product_tag_snapshot, deal_price, status, payment_status`。`status` 表示订单状态，`payment_status` 表示支付状态。确认、取消和下单返回相同的三个字段，见下文示例。

#### 个人中心、咨询与交易保障

以下接口使用真实服务。除商品公开资料外，均从登录会话取得本人编号。认证状态、角色、报价归属和钱包金额不能由客户端直接修改。

| 接口 | 约定 |
| --- | --- |
| `PATCH /api/me` · `POST /api/me/password` | 部分更新 `nickname, campus, bio`。改密提交 `old_password, new_password`，成功后重新登录 |
| `POST /api/avatar` · `DELETE /api/avatar` | 上传 JPEG 二进制或移除头像，返回 `avatar_url` |
| `GET /api/inbox` · `GET /api/inbox/unread` | 我的会话列表与未读总数，含站内通知、咨询和订单留言 |
| `POST /api/inbox/notifications/read` | 传 `ids` 通知编号数组，标记本人的通知已读。订单无需先留言即可通知卖家 |
| `POST /api/inbox/offers/{id}/withdraw` | 买家撤回本人待处理报价后可重新报价 |
| `POST /api/inbox/threads` · `GET /api/inbox/threads/{id}` | 传 `product_id` 创建或复用会话，读取会话会更新已读状态 |
| `POST /api/inbox/threads/{id}/messages` · `POST /api/inbox/threads/{id}/offers` | 分别提交 `content` 或两位小数的 `amount` 字符串，报价必须大于零且低于标价 |
| `POST /api/inbox/offers/{id}/accept` 或 `reject` | 卖家同意或拒绝。对应买家按商品详情的 `negotiated_price` 或 `price` 提交 `expected_price` |
| `POST /api/orders/{id}/disputes` · `POST /api/reports` | 提交 `reason`，举报商品还需 `product_id`。订单返回期限、面交快照及 `dispute` |
| `GET /api/me/reports` | 仅本人提交的举报，分页显示进度及下架、隐藏或驳回结果，不返回内部处理说明 |
| `GET /api/admin/cases` · `POST /api/admin/cases/{kind}/{id}/resolve` | 按 `kind=dispute/report`、`status=open/resolved` 筛选。提交 `action, resolution`。交付前可退款或驳回，交付后可退款或结算。举报可下架、隐藏或驳回。动作分别为 `refund`、`dismiss`、`settle`、`takedown`、`hide`。当事管理员须回避 |
| `GET /api/admin/users` · `products` · `orders` · `actions` | 管理员查询四个列表，支持关键词和分页。管理员代取消未申报交付且无争议的订单用原取消接口并附 `reason` |
| `POST /api/admin/users/{id}/suspend` 或 `resume` · `POST /api/admin/products/{id}/takedown` 或 `release` | 必须填写 `reason`，后台保留操作记录 |
| `GET /api/admin/statistics` | `start_date, end_date` 均包含，按北京时间最多 366 天。仅管理员可查。按完成日期返回成交统计及 `daily, categories, campuses`，无成交的日期补零。每单均额 `average_order_amount` 在无成交时为空。`previous_period` 给出前一个等长区间的笔数、总额与均额，超出日期范围时为空 |

### 两个联调示例

**查询商品**　`GET /api/products?q=教材&page=1&page_size=20`。示例中的教材没有配图，前端显示默认封面。

```json
{
  "items": [
    {
      "product_id": 101,
      "title": "数据库教材",
      "price": "30.00",
      "status": "on_sale",
      "listing_tag": "附笔记",
      "image_url": null
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 20
}
```

**购买商品**　`POST /api/orders`。买家已登录并通过认证，提交页面上确认的价格。

```json
{
  "product_id": 101,
  "expected_price": "30.00",
  "request_key": "purchase-demo-001"
}
```

首次下单成功返回 `200`。订单编号供后续查详情、确认、取消和评价使用。

```json
{
  "order_id": 201,
  "payment_id": 301,
  "payment_status": "held"
}
```

余额不足返回 `409`，不创建占用商品的订单。

```json
{
  "code": "INSUFFICIENT_BALANCE",
  "message": "可用余额不足"
}
```

前端 B 可以先按下表切换 `GET /api/wallet` 的模拟响应，分别检查三个页面状态。示例假设买家充值 100 元，购买一件 30 元的教材。

| 场景 | 钱包响应 |
| --- | --- |
| 充值成功或交付前取消 | `{"available_balance":"100.00","frozen_balance":"0.00"}` |
| 下单后待交付 | `{"available_balance":"70.00","frozen_balance":"30.00"}` |
| 买家确认收货 | `{"available_balance":"70.00","frozen_balance":"0.00"}` |

### 交易规则

| 事件 | 商品状态 | 订单状态 | 支付状态 | 余额变化 |
| --- | --- | --- | --- | --- |
| 下单成功 | `reserved` | `pending` | `held` | 买家可用余额转为冻结，页面显示“待交付” |
| 已申报交付 | `reserved` | `pending` 且 `delivered_at` 非空 | `held` | 资金继续冻结，禁止单方取消。逾期自动转人工 |
| 交付后裁决退款 | `offline` | `cancelled` | `refunded` | 退款后保持下架，卖家核实商品后决定是否重发 |
| 确认收货 | `sold` | `completed` | `settled` | 买家冻结减少，卖家可用增加 |
| 交付前取消 | `on_sale` | `cancelled` | `refunded` | 买家解冻，未受限制的商品恢复在售 |

- **不重复扣款。** 购买和充值的每次新操作生成新的 `request_key`，同一请求超时重试沿用原键和原参数。建议用 UUID。长度 1～64，首字符为英文字母或数字，其余可用英文字母、数字及 `_ . : -`。价格变化需重新确认。
- **只走一个交易入口。** 上述五个过程自行提交或回滚。PyMySQL 调用连接使用 `autocommit=True` 且无活动外层事务。后端校验登录身份和参数后调用过程，不再分开写余额、付款、订单状态或日志。具体参数顺序见[钱包过程](docs/wallet-payment.md)和[评价过程](database/006_marketplace_logic.sql)。
- **区分快照与现值。** 订单展示 `product_title, product_tag_snapshot, deal_price`。旧订单没有标签时显示为空。卖家星级读 `v_seller_ratings`，没有评价时展示“暂无评价”。

## 协作流程

### 1. 认领任务和建分支

在 [Issues](https://github.com/2026DatabaseFinalHwk/Campus_market/issues) 记录负责人、文件范围、对接人和验收条件。每项任务从最新 `main` 创建分支。以下是第一批可同时认领的任务和建议分支名。

| 负责人 | 首个 PR | 建议分支 |
| --- | --- | --- |
| 前端 A | 首页商品卡片、公共请求函数与导航 | `feat/market-ui` |
| 前端 B | 独立结算页与钱包模拟数据 | `feat/checkout-ui` |
| 后端 A | Flask 启动说明、公共连接与会话、商品列表 | `feat/market-api` |
| 后端 B | 交易蓝图、钱包查询与独立测试 | `feat/wallet-api` |
| PPT + Pre | 讲稿提纲与交易演示步骤 | `docs/demo-script` |
| 组长 | 按需补充跨模块验收脚本或接手阻塞任务 | `test/trade-flow` |

以下以**后端 A** 为例。换成自己的分支名，工作区不干净时先在原分支保存修改。

```powershell
git status
git switch main
git pull --ff-only origin main
git switch -c feat/market-api
```

建议使用 `feat/` 开发功能、`fix/` 修复问题、`docs/` 写文档、`test/` 增加测试。一个任务可以提交多次，不必每天建分支。优先把能独立运行的公共部分提交为小 PR，不等整组做完。遇到阻塞时，在 Issue 写清缺少的接口、预期结果和复现步骤，请组长协调，同时先做不依赖它的部分。

### 2. 检查、提交和推送

只暂存本次负责的文件。以下文件路径与提交信息是示例，换成自己实际修改的内容。新增文件在 `git add` 前不会出现在普通 `git diff` 里。

```powershell
git status
git diff
git add -- backend/market/products.py
git diff --cached
git commit -m "feat: add product list and category filter"
git push -u origin HEAD
```

`commit` 保存本地版本，`push` 上传当前分支。后续在该分支继续提交后只需 `git push`。公开仓库中不要提交 `.env`、数据库密码、令牌、真实用户数据、备份、MySQL 安装目录或本地依赖。共享配置使用不含真实凭据的 `.env.example`。

### 3. 发起 PR 与合并

1. 在 GitHub 点 **Compare & pull request**，确认 `base: main`、`compare: 自己的任务分支`。关联实际 Issue 编号，写明改动、测试步骤与结果、截图、接口或 SQL 变化。
2. 请至少一位对接成员检查 **Files changed** 并复现关键步骤。组内改动由对接人互审后合并，涉及共用接口或数据库时邀请受影响的两组一起核对。不直接推送 `main`，不强制覆盖他人提交。
3. 如果开发期间 `main` 已更新，在自己的分支保存修改后执行 `git fetch origin`、`git merge origin/main`。有冲突时和对方逐处核对，解决后重新测试、暂存并提交。若合并前工作区干净且合并尚未完成，可用 `git merge --abort` 退出本次合并。
4. 合并后切回 `main`，执行 `git pull --ff-only origin main`。有新数据库脚本时，组长在 PR 写明顺序、影响和检查方法，每位组员在自己的库执行。已共享的 `001` 至 `017` 保持不变，后续从 `018` 起协商编号。

### 4. 文档与交付

**报告由全组分段完成。** 四位开发者随各自 PR 附上功能说明、复现步骤、预期与实际结果。前端附页面截图，后端附脱敏请求、响应和关键 SQL。可分别放在 `docs/report/` 下的 `market-ui.md`、`market-api.md`、`trade-ui.md`、`trade-api.md`，避免多人编辑同一个文件。

- A 组整理需求、商品查询及索引选择，B 组整理交易流程、并发测试和 Python 与 SQL 的类型映射。
- 组长协助整合已有的[数据库设计与数据字典](docs/marketplace-v2.md)、[钱包业务说明](docs/wallet-payment.md)和[验证记录](docs/database-validation.md)，补充功能与表结构如何同步迭代，交付前协调一人统一排版。
- PPT + Pre 负责人从上述材料选取实测结果，按 20 分钟准备分工、设计、系统演示和答辩。模拟页面用于排练，最终展示使用实测数据。

## 联调验收

以下表格用于从零余额开始的新账号测试。使用内置账号请按[演示流程](backend/README.md)操作，`demo_buyer` 已有 100 元初始充值，`--enrich` 会另外导入跨日历史交易，统计请比较本次交易前后的差值。后端 A 准备账号和商品，后端 B 核对交易与统计。前端 A 从商品详情进入结算，前端 B 接着演示下单到评价。组长协助排障和核账，主讲人按下表记录证据。

| 顺序 | 操作 | 买家可用 / 冻结（元） | 卖家可用（元） | 通过条件 |
| --- | --- | ---: | ---: | --- |
| 0 | 未认证账号尝试发布、下单和查看钱包，再让买卖双方分别通过认证 | 0 / 0 | 0 | 受限请求均为 `403` 且无新订单。错误或过期验证码无效，认证成功后刷新仍有效，同一邮箱不能绑定两人 |
| 1 | 卖家发布两件商品，买家搜索教材 | 0 / 0 | 0 | 商品来自 MySQL，刷新仍可见 |
| 2 | 管理员给买家充值 100 元 | 100 / 0 | 0 | 普通用户无法给自己充值 |
| 3 | 买家购买 30 元教材，同一请求重试 | 70 / 30 | 0 | 仅一笔有效订单，只冻结一次。卖家在消息中心直接打开订单，无需买家先留言 |
| 4 | 卖家标记已交付，买家确认收货并评 5 星 | 70 / 0 | 30 | 卖家到账，重复评价被拒绝，其他商品出现该卖家最新评价。原留言只读 |
| 5 | 购买另一件 20 元商品，再取消 | 70 / 0 | 30 | 先冻结 20 元，取消后恢复可售 |
| 6 | 管理员查当日统计 | 70 / 0 | 30 | 仅上述演示数据时为 1 笔、30 元 |

数据库验证脚本会在临时库中运行，不能代替本机建库或 HTTP 接口测试。当前结构升级和交易一致性测试包含 92 项检查。运行 `tests/verify_backend.py` 可另外测试 HTTP 接口和留言权限。运行命令见[数据库验证指南](database/README.md#运行数据库验证)。

**资料索引**　[V2 交易设计](docs/marketplace-v2.md) · [含订单留言的表结构和索引](docs/database-design.md) · [模拟钱包](docs/wallet-payment.md) · [验证记录](docs/database-validation.md) · [数据库脚本](database/) · [测试代码](tests/)
