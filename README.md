# Campus_market · 校园二手交易集市

A campus second-hand marketplace for our database course project.

学生可以发布闲置物品、搜索商品、用模拟余额购买并评价。每条商品对应一件物品，同一个账号可买可卖。管理员发放模拟余额，下单时冻结款项，线下交付并确认收货后卖家到账，确认前取消则原路解冻。不涉及真实充值、提现或第三方支付。

**当前进度**　MySQL 脚本、数据库设计和数据库测试已入库。`frontend/`、`backend/` 目前是占位目录。下文的 HTTP 接口是共同开发约定，尚未实现。现在可以独立建库、查询和验证数据库。

[六人分工](#六人分工) · [首次建库](#首次建库) · [已有数据库](#已有数据库) · [常见问题](#常见问题) · [接口约定](#接口约定) · [协作流程](#协作流程) · [联调验收](#联调验收)

## 六人分工

| 角色 | 负责交付 | 首次对接 |
| --- | --- | --- |
| 组长 · 架构与数据库设计 | 系统架构、E-R 图、关系模式与 3NF、数据字典、索引、SQL 迁移、接口评审和版本整合 | 与两位后端确认表结构、事务边界、统计口径，协调 PR 合并 |
| 前端 · 1 人 | 登录、商品市场与发布、订单、钱包、评价、管理员充值与统计页面 | 先用示例数据做列表与详情，再分别对接两位后端 |
| 后端 A · 用户与商品 | Flask 入口、依赖和配置样例、数据库连接、注册登录、分类、商品、图片、收藏 | 先交付启动说明、登录身份读取方式和商品列表接口，供前端与后端 B 使用 |
| 后端 B · 交易与统计 | 订单、钱包、充值、确认、取消、评价、个人流水、管理统计及接口测试 | 复用 A 的登录会话，调用已有存储过程，与前端核对状态和金额 |
| PPT · 1 人 | 汇报结构、架构图和交易流程图、演示脚本、页面截图、视频和答辩排练 | 先按联调案例制作分镜，功能完成后换成实际运行结果 |
| 实验报告 · 1 人 | 需求分析、用例或数据流图、系统与数据库设计、实现、测试结果、思考题、总结与排版 | 先搭报告目录，汇总每位成员的设计依据、关键代码和复现记录 |

每位开发者随 PR 提交自己的测试证据。PPT 和报告负责人可以直接查看[数据库设计与数据字典](docs/marketplace-v2.md)、[钱包业务说明](docs/wallet-payment.md)和[验证记录](docs/database-validation.md)。只整理材料时可跳过本地建库，独立复现演示时再按下文安装。

**统一技术栈**　浏览器端使用 HTML、CSS、JavaScript，样式可选 Bootstrap，图表用 ECharts。服务端使用 Python、Flask 和 PyMySQL，数据库用 MySQL 8.4。接口用 Apifox 或 Postman 测试，代码和文档通过 Git 与 GitHub 协作。浏览器请求 Flask 接口，由 Flask 访问 MySQL。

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

确认当前目录有 `README.md`、`database/`、`docs/`，能看到 `001` 至 `006` 和 `check_marketplace.sql`。下文所说的“项目根目录”指这里。协作开发请用 `git clone`，下载 ZIP 不包含 Git 历史。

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
```

| 文件 | 完成的工作 |
| --- | --- |
| [001](database/001_schema.sql) · [002](database/002_seed_categories.sql) | 创建数据库、8 张基础表和 5 个公共分类 |
| [003](database/003_wallet_schema.sql) · [004](database/004_wallet_routines.sql) | 添加钱包、付款、流水 3 张表及充值、冻结、结算、退款逻辑 |
| [005](database/005_marketplace_schema.sql) · [006](database/006_marketplace_logic.sql) | 增加开户时间、商品标签、订单标签快照，安装评价过程、触发器和视图 |

### 5. 验收结构和初始数据

在 `mysql>` 中逐行执行，核对结果后用 `exit` 回到 PowerShell。

```sql
SOURCE database/check_marketplace.sql;
USE campus_market;
SHOW FULL TABLES;
SELECT category_id, category_name FROM categories ORDER BY category_id;
```

| stage | 基础表 | 视图 | 存储过程 | 触发器 | 新增列 | 标签约束 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `READY` | 11 | 2 | 5 | 8 | 3 | 2 |

`SHOW FULL TABLES` 中的 13 行包含 11 张表和 2 个视图。分类应包含**教材书籍、数码产品、生活用品、文体用品、其他**。以查询结果为准，不在代码中写死分类编号。新库里的用户数和商品数均为 0 属于正常情况。`READY` 检查项目结构，不检查分类、余额或页面功能。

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
| `READY` | 无需继续升级，单独核对 5 个分类 |
| `CHECK_REQUIRED` 或任何报错 | 暂停执行，记录脚本名和完整错误，联系数据库负责人。不要删库重建 |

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

**以下是前后端共用的第一版契约。** 目前可运行的是 SQL 和数据库测试。后端 A 提交 Flask 入口后，在这里补全依赖安装、启动命令和实际访问地址。接口路径、字段或返回格式发生变化时，同一 PR 更新本节并通知对接人。

### 请求、响应与权限

- 前后端采用同源访问。统一前缀 `/api`，请求和响应使用 UTF-8 JSON。查询参数写在 URL，POST、PATCH 的请求体使用 `Content-Type: application/json`。字段名使用小写下划线。
- 登录后使用 Flask 会话 Cookie。后端从会话取得当前用户编号，查询其权限。注册只能创建普通账号。买家、卖家和操作人身份不能由客户端指定。管理员充值时的 `user_id` 表示收款用户。响应不返回密码或密码哈希。
- 资源编号为正整数，路径中的 `{id}` 替换为实际编号。金额单位为元，传两位小数字符串，如 `"30.00"`。后端用 `Decimal` 对接 MySQL `DECIMAL`。时间统一用带时区的 ISO 8601 格式，如 `2026-12-14T15:00:00+08:00`。SQL 空值对应 JSON `null`。
- 列表查询使用 `page` 和 `page_size`，默认从第 1 页开始，每页 20 条，最多 100 条。返回 `items`、`total`、`page`、`page_size`。无结果时返回空数组及总数 0。
- 成功直接返回 JSON 对象。注册、发布商品和首次评价成功返回 `201`。其他成功操作返回 `200`，包括充值、下单以及相同请求的成功重试。失败统一返回 `code` 和 `message`。参数错误 `400`、未登录 `401`、无权限 `403`、资源不存在 `404`、余额不足、重复评价或同一请求标识携带不同参数 `409`、服务异常 `500`。不要把 SQL、调用栈或连接配置返回给前端。

### 接口清单

以下路径已包含 `/api`。后端 A 负责第一张表，后端 B 负责第二张表。前端和 PPT 演示统一使用这里的名称。

| 方法与路径 | 用途与主要字段 |
| --- | --- |
| `POST /api/register` | 注册，提交 `username, password, nickname` |
| `POST /api/login` · `POST /api/logout` · `GET /api/me` | 登录提交 `username, password`，退出清除会话，当前用户返回 `user_id, username, nickname, role` |
| `GET /api/categories` | 获取分类编号和名称 |
| `GET /api/products` · `GET /api/products/{id}` | 市场默认展示在售商品，列表可传 `q, category_id, page, page_size`。详情含卖家、描述、标签、图片与星级 |
| `POST /api/products` · `PATCH /api/products/{id}` | 发布或编辑。发布传 `category_id, title, description, price`，可选 `listing_tag, image_urls`。仅卖家可编辑本人商品，普通上下架只允许 `on_sale` 与 `offline` 互转 |
| `GET /api/me/products` · `GET /api/favorites` | 我的发布、我的收藏，均按登录用户查询 |
| `POST /api/favorites` · `DELETE /api/favorites/{id}` | 收藏传 `product_id`，取消时路径中的 `id` 为商品编号 |

| 方法与路径 | 用途、权限及数据库入口 |
| --- | --- |
| `POST /api/orders` | 买家下单并冻结，传 `product_id, expected_price, request_key`，调用 `sp_purchase_product` |
| `GET /api/orders` · `GET /api/orders/{id}` | 列表传 `side=buyer` 或 `side=seller`。仅查询本人参与的订单，详情展示成交价、标题和标签快照 |
| `POST /api/orders/{id}/complete` | 仅买家确认收货，调用 `sp_complete_order` |
| `POST /api/orders/{id}/cancel` | 买家、卖家或管理员可取消待交付订单，调用 `sp_cancel_order` |
| `POST /api/reviews` | 仅已完成订单的买家，传 `order_id, rating, content`，评分为 1～5 的整数，正文可空，每单一次。调用 `sp_review_order` |
| `GET /api/wallet` · `GET /api/wallet/transactions` | 查询本人可用和冻结余额、分页流水。流水读 `v_wallet_ledger` 并按当前用户过滤，充值的 `order_id` 为空 |
| `POST /api/admin/recharge` | 仅管理员，传 `user_id, amount, request_key, remark`，金额大于零，调用 `sp_admin_top_up` |
| `GET /api/admin/statistics` | 仅管理员，传 `start_date, end_date`（含首尾日期），按完成日期统计 `completed_orders, turnover`。汇总已完成订单的 `deal_price`，排除充值与取消 |

### 两个联调示例

**查询商品**　`GET /api/products?q=教材&page=1&page_size=20`。下面的编号和图片地址只作示例。

```json
{
  "items": [
    {
      "product_id": 101,
      "title": "数据库教材",
      "price": "30.00",
      "status": "on_sale",
      "listing_tag": "附笔记",
      "image_url": "/images/book.jpg"
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 20
}
```

**购买商品**　`POST /api/orders`。买家已登录，提交页面上确认的价格。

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

### 交易规则

| 事件 | 商品状态 | 订单状态 | 支付状态 | 余额变化 |
| --- | --- | --- | --- | --- |
| 下单成功 | `reserved` | `pending` | `held` | 买家可用余额转为冻结，页面显示“待交付” |
| 确认收货 | `sold` | `completed` | `settled` | 买家冻结减少，卖家可用增加 |
| 确认前取消 | `on_sale` | `cancelled` | `refunded` | 买家解冻，商品恢复在售 |

- **不重复扣款。** 购买和充值的每次新操作生成新的 `request_key`，同一请求超时重试沿用原键和原参数。建议用 UUID。长度 1～64，首字符为英文字母或数字，其余可用英文字母、数字及 `_ . : -`。价格变化需重新确认。
- **只走一个交易入口。** 上述五个过程自行提交或回滚。PyMySQL 调用连接使用 `autocommit=True` 且无活动外层事务。后端校验登录身份和参数后调用过程，不再分开写余额、付款、订单状态或日志。具体参数顺序见[钱包过程](docs/wallet-payment.md)和[评价过程](database/006_marketplace_logic.sql)。
- **区分快照与现值。** 订单展示 `product_title, product_tag_snapshot, deal_price`。旧订单没有标签时显示为空。卖家星级读 `v_seller_ratings`，没有评价时展示“暂无评价”。

## 协作流程

### 1. 认领任务和建分支

在 [Issues](https://github.com/2026DatabaseFinalHwk/Campus_market/issues) 记录负责人、交付物、依赖和验收条件。每项任务从最新 `main` 创建分支。下面以商品列表为例，分支名改成自己的任务名。工作区不干净时先在原分支保存修改。

```powershell
git status
git switch main
git pull --ff-only origin main
git switch -c feat/product-list
```

建议使用 `feat/` 开发功能、`fix/` 修复问题、`docs/` 写文档、`test/` 增加测试。一个任务可以提交多次，不必每天建分支。协调好文件归属，尤其是 Flask 入口、公共样式、README、PPT 和报告主文件。

### 2. 检查、提交和推送

只暂存本次负责的文件。以下文件路径与提交信息是示例，换成自己实际修改的内容。新增文件在 `git add` 前不会出现在普通 `git diff` 里。

```powershell
git status
git diff
git add -- backend/products.py
git diff --cached
git commit -m "feat: add product list and category filter"
git push -u origin HEAD
```

`commit` 保存本地版本，`push` 上传当前分支。后续在该分支继续提交后只需 `git push`。公开仓库中不要提交 `.env`、数据库密码、令牌、真实用户数据、备份、MySQL 安装目录或本地依赖。共享配置使用不含真实凭据的 `.env.example`。

### 3. 发起 PR 与合并

1. 在 GitHub 点 **Compare & pull request**，确认 `base: main`、`compare: 自己的任务分支`。关联实际 Issue 编号，写明改动、测试步骤与结果、截图、接口或 SQL 变化。
2. 请至少一位对接成员检查 **Files changed** 并复现关键步骤。由组长或约定的审查人合并。不直接推送 `main`，不强制覆盖他人提交。
3. 如果开发期间 `main` 已更新，在自己的分支保存修改后执行 `git fetch origin`、`git merge origin/main`。有冲突时和对方逐处核对，解决后重新测试、暂存并提交。若合并前工作区干净且合并尚未完成，可用 `git merge --abort` 退出本次合并。
4. 合并后切回 `main`，执行 `git pull --ff-only origin main`。有新数据库脚本时，组长在 PR 写明顺序、影响和检查方法，每位组员在自己的库执行。已共享的 `001` 至 `006` 保持不变，后续从 `007` 起协商编号。

### 4. 文档与交付

PPT 和报告主文件分别由对应负责人统一编辑。其他组员提交可复现的示例、图表和说明，避免多人同时改同一份二进制文件。报告记录需求、概念与逻辑设计、物理设计、功能与测试，并回答功能如何影响索引、功能与表结构如何同步迭代、程序与数据库如何映射数据类型。汇报按 20 分钟准备，包含分工、设计、系统演示及答辩。

## 联调验收

在独立演示环境准备虚构管理员、买家、卖家及两件在售商品，双方初始余额为零。后端 A 负责账号和商品数据，后端 B 负责交易用例，前端走页面，组长核对数据库结果，PPT 和报告负责人记录证据。

| 顺序 | 操作 | 买家可用 / 冻结（元） | 卖家可用（元） | 通过条件 |
| --- | --- | ---: | ---: | --- |
| 1 | 卖家发布两件商品，买家搜索教材 | 0 / 0 | 0 | 商品来自 MySQL，刷新仍可见 |
| 2 | 管理员给买家充值 100 元 | 100 / 0 | 0 | 普通用户无法给自己充值 |
| 3 | 买家购买 30 元教材，同一请求重试 | 70 / 30 | 0 | 仅一笔有效订单，只冻结一次 |
| 4 | 买家确认收货并评 5 星 | 70 / 0 | 30 | 卖家到账，重复评价被拒绝 |
| 5 | 购买另一件 20 元商品，再取消 | 70 / 0 | 30 | 先冻结 20 元，取消后恢复可售 |
| 6 | 管理员查当日统计 | 70 / 0 | 30 | 仅上述演示数据时为 1 笔、30 元 |

数据库验证脚本会在临时库中运行，不能代替本机建库或 HTTP 接口测试。三组测试已记录 29 项基础检查、135 项钱包检查和 47 项升级检查。运行命令见[数据库验证指南](database/README.md#运行数据库验证)。

**资料索引**　[完整 E-R 图与数据字典](docs/marketplace-v2.md) · [基础表和索引](docs/database-design.md) · [模拟钱包](docs/wallet-payment.md) · [验证记录](docs/database-validation.md) · [数据库脚本](database/) · [测试代码](tests/)
