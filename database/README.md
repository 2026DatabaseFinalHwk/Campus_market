# 数据库初始化说明

本目录保存可供每位组员执行的 SQL 文件。数据库服务运行在各自电脑上，GitHub 不会自动同步数据库中的新增记录。

## 环境与文件

推荐全组统一使用 MySQL 8.4。不要把 SQL 文件导入不兼容的旧版 MySQL 或直接当作 SQLite 脚本执行。

| 文件 | 用途 |
| --- | --- |
| `001_schema.sql` | 创建 `campus_market` 数据库与 8 张基础表、索引和约束 |
| `002_seed_categories.sql` | 补充五个公共分类，不创建真实用户、商品或订单 |
| `003_wallet_schema.sql` | 增加钱包、付款记录、资金流水 3 张表 |
| `004_wallet_routines.sql` | 安装模拟余额充值、付款冻结、确认收款与取消退款的数据库业务逻辑 |
| `005_marketplace_schema.sql` | 为旧表增加钱包开户时间、商品标签、订单标签快照 |
| `006_marketplace_logic.sql` | 安装标签快照触发器、成交评价过程、卖家星级与资金流水视图 |
| `007_student_verification.sql` | 给 `users` 增加学号、校园邮箱、认证状态、认证方式和认证时间 |
| `008_order_messages.sql` | 增加订单留言表，供已下单的买卖双方沟通面交事宜 |
| `009_market_fields.sql` | 个人资料、账号停用、商品成色和面交字段，订单快照与交付期限 |
| `010_inbox.sql` | 商品咨询、议价、咨询消息和订单已读位置 |
| `011_protection.sql` | 订单争议、商品举报和退款触发器 |
| `012_management.sql` | 管理员操作记录及取消订单审计触发器 |
| `013_negotiated_purchase.sql` | 更新下单过程，按当前买家的有效报价或公开标价冻结金额 |
| `014_campus.sql` | 独立商品校区，迁移旧描述末尾的校区，增加筛选和成交日期索引 |
| `015_fulfillment.sql` | 卖家申报交付、双方补充说明、超时转人工和争议结算 |
| `016_reports.sql` | 隐藏违规商品并保留订单与资金记录，受限商品退款后不自动上架 |
| `017_notifications.sql` | 站内通知、事件去重和买家撤回报价 |
| `check_marketplace.sql` | 只读检查项目的表、字段和数据库对象，判断从哪一步升级 |

## 已有数据库如何升级

先停止旧服务。若仅用 `--demo`，重启演示命令会按检查结果依次升级演示库，跳过下面的手动步骤。下文所有 `SOURCE` 都指向普通项目库 `campus_market`。`013` 会替换同名下单过程，保留原签名和历史交易。安装时请暂停业务写入，并在 `READY` 后再启动新版后端。

当前表结构见[数据库设计](../docs/database-design.md)，早期交易模型见[V2 E-R 图和数据字典](../docs/marketplace-v2.md)。确认所需脚本都在 `database` 目录下，暂停应用写入。MySQL 的结构变更会隐式提交，不能指望一次 `ROLLBACK` 撤销整个升级。

**第一步，在项目根目录的 PowerShell 中备份。** 备份放在仓库的上一级，保存在本机，不要提交到 GitHub。命令如果报错或备份文件为空，先停下检查。

```powershell
$backup = "..\campus_market_$(Get-Date -Format yyyyMMdd_HHmmss).sql"
mysqldump --no-defaults -h 127.0.0.1 -P 3306 -u root -p --single-transaction --routines --triggers --no-tablespaces --result-file="$backup" campus_market
if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $backup) -or (Get-Item -LiteralPath $backup).Length -eq 0) { throw "Backup failed" }
Get-Item -LiteralPath $backup
```

**第二步，在同一窗口登录。** 输入本机 MySQL 密码，输入时屏幕不显示字符。

```powershell
mysql --no-defaults --default-character-set=utf8mb4 -h 127.0.0.1 -P 3306 -u root -p
```

**第三步，在 `mysql>` 下单独运行这一行，查看 `stage`。**

```sql
SOURCE database/check_marketplace.sql;
```

| stage | 接下来怎么做 |
| --- | --- |
| `NEED_003` | 已有原始 8 张表。核对原始结构及分类，再单独运行 `SOURCE database/003_wallet_schema.sql;`，然后重新检查 |
| `NEED_004` | 已有钱包表。单独运行 `SOURCE database/004_wallet_routines.sql;`，然后重新检查 |
| `BASELINE` | 已有完整钱包版。从下面的 `005` 开始，逐行执行 |
| `NEED_006` | 确认 `005` 已成功后，从 `006` 开始，逐行执行 |
| `NEED_007` | 已有 `001` 至 `006`，从 `007` 开始逐行执行，增加认证字段和订单留言表 |
| `NEED_008` | 已有 `001` 至 `007`，执行 `SOURCE database/008_order_messages.sql;`，然后重新检查 |
| `NEED_009` | 运行 `SOURCE database/009_market_fields.sql;` 后再次自检 |
| `NEED_010` | 运行 `SOURCE database/010_inbox.sql;` 后再次自检 |
| `NEED_011` | 运行 `SOURCE database/011_protection.sql;` 后再次自检 |
| `NEED_012` | 运行 `SOURCE database/012_management.sql;` 后再次自检 |
| `NEED_013` | 运行 `SOURCE database/013_negotiated_purchase.sql;` 后再次自检 |
| `NEED_014` | 运行 `SOURCE database/014_campus.sql;` 后再次自检 |
| `NEED_015` | 运行 `SOURCE database/015_fulfillment.sql;` 后再次自检 |
| `NEED_016` | 运行 `SOURCE database/016_reports.sql;` 后再次自检 |
| `NEED_017` | 运行 `SOURCE database/017_notifications.sql;` 后再次自检 |
| `READY` | 已具备 `017` 版所检查的对象，无需继续升级 |
| `CHECK_REQUIRED` 或任何 `ERROR` | 停止，保留备份和完整报错，核对已有列、约束与应用过的脚本。不要删库或强行执行下一份脚本 |

```sql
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
SOURCE database/check_marketplace.sql;
```

`READY` 时应看到 20 张表、2 个视图、5 个过程、26 个触发器、3 个 `005` 字段和 2 个标签约束。最后的 `columns_007, unique_007, checks_007` 应分别为 `5, 2, 3`。检查还核对订单留言表的 `CM008` 标记、字段、主键、订单消息索引、外键和启用的内容约束，输出列保持原样。它不验证全部定义、分类或实际余额。旧钱包开户时间和旧订单标签保留空值。

`007` 不新增表，不更改原角色、密码、订单或余额。原用户默认未认证。已经成功升级的库重复执行时不重写已绑定的信息。遇到同名冲突或部分字段缺失时请停止，检查 `SHOW CREATE TABLE users\G`，不要手动删除同名列。

`008` 只增加 `order_messages`，不为旧订单编造留言。普通项目库需手动执行上述 `SOURCE`。演示程序启动时会把已有 `007` 及以后的演示库逐步升级到 `017`，这不会替其他组员升级自己的数据库。同名表若已存在但结构不同，检查会返回 `CHECK_REQUIRED`，不能仅凭 `CREATE TABLE IF NOT EXISTS` 未报错就继续。

## 新建数据库

基础表与字段说明见 [数据库设计文档](../docs/database-design.md)；钱包流程、过程接口与调用示例见 [模拟钱包与支付说明](../docs/wallet-payment.md)。本项目使用站内模拟余额，不连接真实支付，也不提供真实资金提现。SQL 过程由 Flask 接口调用。使用演示库联调请看[后端说明](../backend/README.md)。

### 导入前检查

先启动自己的 MySQL 服务，再在 PowerShell 中进入克隆下来的 `Campus_market` 项目根目录。这个目录应能看到 `README.md`、`database/`、`backend/` 等内容。

登录命令在 **PowerShell** 中执行：

```powershell
mysql --no-defaults --default-character-set=utf8mb4 -h 127.0.0.1 -P 3306 -u root -p
```

输入自己设置的 MySQL 密码。`127.0.0.1` 指当前这台电脑，不是组长的电脑。开发时使用 root 方便初始化；后续应用程序应使用按需授权的专用数据库账号。

在 **`mysql>`** 中检查数据库是否已存在：

```sql
SHOW DATABASES;
```

如果已有 `campus_market`，继续检查：

```sql
USE campus_market;
SHOW TABLES;
```

如果已经手动建立过 `users` 或 `categories`，先执行对应命令，并与 `001_schema.sql` 比对字段类型、主键、唯一约束、字符集和存储引擎：

```sql
SHOW CREATE TABLE users\G
SHOW CREATE TABLE categories\G
```

只对实际存在的表执行上述命令。发现结构不同，应先由数据库负责人制定增量修改脚本；不要直接删除表重建。

**`CREATE TABLE IF NOT EXISTS` 只会跳过已有的表，不会检查或修正旧表结构。** 初始化脚本不等于结构迁移工具。

### 执行初始化

确认没有冲突后，在 **`mysql>`** 中按顺序执行：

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
SOURCE database/check_marketplace.sql;
```

上述相对路径以启动 MySQL 客户端时所在的项目根目录为基准。如果提示找不到文件，退出客户端，进入正确目录后重新登录。

已有数据库按前面的升级步骤执行，不要重建。导入 SQL 只会改变你当前连接的 MySQL。

迁移会给现有用户补充初始余额为 0 的钱包；新用户通过触发器自动获得钱包。此前已有的订单不会被补写成“已经支付”：缺少付款记录的旧订单不能直接调用新的收款或退款过程，需由数据库负责人核实后另行处理。

建表脚本不会通过删除表来升级结构；分类脚本只补充缺少的分类。数据库或表已存在的提示不等于迁移已完成。**每个文件执行后检查输出；如出现错误，先停止并解决，不要继续执行下一份脚本。** 业务过程的安装与更新应在暂停业务写入时进行。

## 检查结果

```sql
USE campus_market;
SHOW FULL TABLES;
SELECT category_id, category_name FROM categories ORDER BY category_id;
SHOW CREATE TABLE users\G
SHOW CREATE TABLE orders\G
SHOW CREATE TABLE wallets\G
```

`SHOW FULL TABLES` 会同时列出 `v_seller_ratings` 和 `v_wallet_ledger` 两个视图（`VIEW`）。另外 20 行是实际存储数据的表（`BASE TABLE`）。

- `users`
- `categories`
- `products`
- `product_images`
- `orders`
- `order_status_logs`
- `favorites`
- `reviews`
- `wallets`
- `payments`
- `wallet_transactions`
- `order_messages`
- `inquiry_threads`
- `inquiry_messages`
- `product_offers`
- `order_message_reads`
- `order_disputes`
- `product_reports`
- `admin_actions`
- `notifications`

分类包含“教材书籍、数码产品、生活用品、文体用品、其他”。如果库里原本还有其他分类，脚本会保留它们；不要依赖某个分类的固定编号，应通过查询取得实际 `category_id`。

## 运行数据库验证

验证脚本需要 Python 3.10 或以上版本，现有 Python 3.13 可以使用；只使用 Python 标准库，无需额外安装 Python 包。先启动 MySQL，并使用具有创建、访问和删除临时数据库权限的账号，开发环境的 root 账号可以运行。

在项目根目录的 **PowerShell** 中先验证原有基础表：

```powershell
python tests/verify_database.py --mysql mysql --protocol TCP --host 127.0.0.1 --port 3306 --user root --password-prompt
```

按提示输入自己的 MySQL 密码，密码输入不会显示。`--mysql mysql` 要求 MySQL 客户端已加入 PATH；如果没有，可把第二个 `mysql` 换成带引号的 `mysql.exe` 完整路径。

脚本为每次运行创建独立的 `campus_market_verify_<uuid>` 临时数据库，在其中导入两份 SQL 并检查约束，结束时清理这个临时库。**它不会修改业务数据库 `campus_market`，也不会替你完成业务库的初始化。** 正常成功输出包含 `All 29 checks passed.` 和临时数据库已移除的提示。

2026-12-06 已在隔离 MySQL 8.4.13 实例通过全部 29 项检查，范围和限制见 [数据库验证记录](../docs/database-validation.md)。这份结果不代表任何组员的本机业务库已经导入或验证。

再运行钱包业务验证（同样在独立临时数据库中执行，不向业务库充值或下单）：

```powershell
python tests/verify_wallet.py --mysql mysql --protocol TCP --host 127.0.0.1 --port 3306 --user root --password-prompt
```

钱包验证与基础表验证分开运行。2026-12-06 已在隔离 MySQL 8.4.13 实例通过全部 135 项钱包检查，成功输出为 `All 135 wallet checks passed.`。覆盖充值、购买冻结、收款、取消、重复操作、故障回滚、并发场景与资金对账，详见验证记录。

最后验证升级流程、订单标签快照、评分和流水关联。该脚本也会验证学生认证字段、订单留言结构与约束、`NEED_008` 至 `NEED_017` 各阶段、结构异常诊断以及重复升级后原有数据和留言的保留。留言的参与方权限和发送状态由 API 检查，数据库测试不替代接口测试。

```powershell
python tests/verify_marketplace.py --mysql mysql --protocol TCP --host 127.0.0.1 --port 3306 --user root --password-prompt
```

成功时输出 `All ... marketplace checks passed.`，其中数量随新增用例变化。上述三组验证均不修改业务库。

## 后端调用约定

订单留言只允许已下单订单的买家和卖家读取；只有 `pending` 待交付期间可以发送。完成或取消后双方仍可读取历史留言，但不能继续发送。后端从登录会话取得 `sender_id`，验证订单参与方，发送时锁定同一订单行并检查状态，以便和确认收货、取消串行执行。外键只能检查订单和用户存在，不能替代这些权限检查；管理员角色本身不代表拥有读取别人订单留言的权限。

`users.is_verified` 记录是否满足平台认证条件。邮箱模式只核验邮箱归属，`sso` 预留给校方在读身份核验。数据库约束只校验字段组合和唯一性。后端须按[学生认证要求](../README.md#学生认证)校验用户资格后再执行受限操作，原交易过程不自动执行这项检查。原订单的结算与退款继续使用已有权限。

买家评价调用 `sp_review_order(登录用户编号, 订单编号, 1到5的整数评分, 可空正文)`，成功返回 `review_id`。只有已完成订单的买家可以提交，每单一次。查询示例见[新版设计](../docs/marketplace-v2.md)。

管理员充值、购买、确认收货、取消订单分别调用 `sp_admin_top_up`、`sp_purchase_product`、`sp_complete_order`、`sp_cancel_order`，参数与示例见 [模拟钱包与支付说明](../docs/wallet-payment.md)。

- 这些过程自行开启、提交或回滚事务；调用连接应启用自动提交且没有正在进行的事务，不要在外层再包一层事务。
- 管理员 / 买家等操作者 ID 必须来自后端已验证的登录身份，不能直接采用前端随意填写的 ID。
- 每笔新的充值或购买使用新的 `request_key`；同一笔请求发生超时重试时保留原来的键，避免重复充值或扣费。不要把一个键复用于不同金额、商品或用户。
- 购买时传入用户确认的 `expected_price`，过程会与数据库内属于当前买家的有效议定价或商品公开标价核对。页面显示价格不等于后端可以相信前端指定的扣款金额。
- 一次购买同时完成下单与冻结，余额不足会失败；`pending` 表示已冻结款项、等待交付，不能当作“尚未付款”。

## 后续修改与共享

后续变更从 `014` 起另存编号 SQL。先确认下一个可用编号，写明执行条件、影响和验证方法。不改写组员已执行过的初始化脚本。

组员更新 Git 仓库只会获得新的文件，不会自动执行 SQL。数据库负责人需在 Pull Request 中说明新增脚本及执行顺序，各成员更新仓库后自行执行。

公共初始化数据应使用虚构内容。不要提交本机 MySQL 安装目录或数据目录、真实个人信息、实际密码、私有连接配置或含真实数据的备份。网站用户的 `password_hash` 应由后端使用密码哈希算法生成，不填写 MySQL root 密码，也不直接保存明文登录密码。

后端应根据已经验证的登录身份传入操作者，不能直接相信前端传来的用户 ID。应用连接使用专用数据库账号并按需授权，不把 root 凭据交给页面或组员客户端。直接用 root 修改钱包、付款或订单记录会绕开业务入口，应只用于维护和排查。


## 交易与数据专项检查

在项目根目录运行以下脚本。它们使用随机临时库，不会向普通库或日常演示库追加商品。

~~~powershell
.\.venv\Scripts\python.exe tests/demo_flow.py
.\.venv\Scripts\python.exe tests/verify_performance.py
~~~

第一项模拟导入中断、重试和旧商品修改，校对订单、支付、余额、流水与图片。第二项构造一万件商品与两千笔统计样本，输出索引执行计划，比较校区查询结果和按日、分类、校区的成交笔数及金额。性能样本仅用于查询基准，不代表真实交易。

## 管理后台资金核账

管理员打开“管理后台 → 资金核账”或站内路径 `/trade/admin.html?tab=reconciliation`。点击“重新核账”获取新的只读快照。每次运行会汇总全库流水，仅在查看该功能时执行。管理员也可以先在 MySQL 中选中待核对的库，再从仓库根目录运行 `SOURCE database/reconcile_wallets.sql;`。网页和命令行共用[同一条查询](reconcile_wallets.sql)。

| 对照项目 | 通过条件 |
| --- | --- |
| 全站模拟资金 | 累计管理员充值等于当前可用余额与冻结余额之和 |
| 逐个钱包 | 可用和冻结余额分别等于对应流水变动之和。各买家冻结余额还要等于其待结算支付合计 |
| 逐笔支付 | 订单价格、买卖双方和状态相符。待交付有一条冻结流水，退款有冻结及解冻两条，成交有冻结、买家转出及卖家转入三条。零元订单同样检查 |
| 未关联支付 | 可能是启用钱包前的订单，单独列出供核实，不能据此判定已付款 |

总差额为零时，仍可能存在两个账户一增一减的错账。`tests/management_flow.py` 在临时库中构造一分钱的相反偏差，要求两户都被识别。页面列出首个异常关联的账号或订单，核对前不会自动调账。后台“交易统计”按成交完成时间计算，退款和充值不计入成交额。

## 商品分页与性能复现

课堂演示库和接口测试库在新建时会自动加入[商品分页索引](optional_feed_indexes.sql)。已有库保留原结构。若在已有库评估，先确认已完成 001～017，并在 MySQL 中用 `SELECT DATABASE();` 确认目标库。低峰时可从仓库根目录执行 `SOURCE database/optional_feed_indexes.sql;`。脚本只为在售列表新增二级索引，重复执行检查同名索引，不写入商品或订单数据。建索引会消耗磁盘及写入资源，不影响 `READY` 判定。

`tests/verify_performance.py` 在随机库中先后打印两组 `EXPLAIN ANALYZE`。最新发布按状态、发布时间、商品编号排序，高价优先在时间前增加价格。比较扫描节点的实际行数及排序操作，脚本还会校验两次建立索引后结果完全一致。首页显示 12 件，额外读取一件用于判断是否还有下一页。实验测量选出这 13 个编号的查询，不含总数查询、详情关联、网络和图片加载。价格升序与降序的同价商品都按最新发布优先，不能将降序计划直接推及升序。筛选选择性、页码和数据分布会影响结果。

商品、订单与钱包流水的分步查询使用 InnoDB 一致性快照，同一请求的计数和内容不会因另一用户下单或下架而错位。脚本通过第二条连接提交下架操作，验证当前读取保持原状且下一次读取可见更新。
