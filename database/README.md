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

基础表与字段说明见 [数据库设计文档](../docs/database-design.md)；钱包流程、过程接口与调用示例见 [模拟钱包与支付说明](../docs/wallet-payment.md)。本项目使用站内模拟余额，不连接真实支付，也不提供真实资金提现。SQL 过程是数据库业务入口，前后端页面和接口仍需组员实现。

## 导入前检查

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

## 执行初始化

确认没有冲突后，在 **`mysql>`** 中按顺序执行：

```sql
SOURCE database/001_schema.sql;
SOURCE database/002_seed_categories.sql;
SOURCE database/003_wallet_schema.sql;
SOURCE database/004_wallet_routines.sql;
```

上述相对路径以启动 MySQL 客户端时所在的项目根目录为基准。如果提示找不到文件，退出客户端，进入正确目录后重新登录。

已经完成 `001`、`002` 的组员，在核对现有表结构后执行 `003`、`004` 即可，不需要删除原数据库。这里“导入 SQL”是在本机 MySQL 执行文件里的语句；GitHub 上的文件或其他组员的数据库都不会因此改变。

迁移会给现有用户补充初始余额为 0 的钱包；新用户通过触发器自动获得钱包。此前已有的订单不会被补写成“已经支付”：缺少付款记录的旧订单不能直接调用新的收款或退款过程，需由数据库负责人核实后另行处理。

建表脚本不会通过删除表来升级结构；分类脚本只补充缺少的分类。数据库或表已存在的提示不等于迁移已完成。**每个文件执行后检查输出；如出现错误，先停止并解决，不要继续执行下一份脚本。** 业务过程的安装与更新应在暂停业务写入时进行。

## 检查结果

```sql
USE campus_market;
SHOW TABLES;
SELECT category_id, category_name FROM categories ORDER BY category_id;
SHOW CREATE TABLE orders\G
SHOW CREATE TABLE wallets\G
```

完整导入后应得到以下 11 张表：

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

## 后端调用约定

管理员充值、购买、确认收货、取消订单分别调用 `sp_admin_top_up`、`sp_purchase_product`、`sp_complete_order`、`sp_cancel_order`，参数与示例见 [模拟钱包与支付说明](../docs/wallet-payment.md)。

- 这些过程自行开启、提交或回滚事务；调用连接应启用自动提交且没有正在进行的事务，不要在外层再包一层事务。
- 管理员 / 买家等操作者 ID 必须来自后端已验证的登录身份，不能直接采用前端随意填写的 ID。
- 每笔新的充值或购买使用新的 `request_key`；同一笔请求发生超时重试时保留原来的键，避免重复充值或扣费。不要把一个键复用于不同金额、商品或用户。
- 购买时传入用户确认的 `expected_price`，过程会与数据库内商品价格核对。页面显示价格不等于后端可以相信前端指定的扣款金额。
- 一次购买同时完成下单与冻结，余额不足会失败；`pending` 表示已冻结款项、等待交付，不能当作“尚未付款”。

## 后续修改与共享

初始化后的结构变更应保存为新的编号 SQL，例如 `005_add_user_status.sql`（编号需先与数据库负责人确认），写明执行条件与影响，并在测试库验证后共享。不要悄悄修改已经被大家执行过的初始化脚本，让各人的数据库出现差异。业务过程版本有变化时，也应提交新的迁移脚本，并明确旧版本如何升级。

组员更新 Git 仓库只会获得新的文件，不会自动执行 SQL。数据库负责人需在 Pull Request 中说明新增脚本及执行顺序，各成员更新仓库后自行执行。

公共初始化数据应使用虚构内容。不要提交本机 MySQL 安装目录或数据目录、真实个人信息、实际密码、私有连接配置或含真实数据的备份。网站用户的 `password_hash` 应由后端使用密码哈希算法生成，不填写 MySQL root 密码，也不直接保存明文登录密码。

后端应根据已经验证的登录身份传入操作者，不能直接相信前端传来的用户 ID。应用连接使用专用数据库账号并按需授权，不把 root 凭据交给页面或组员客户端。直接用 root 修改钱包、付款或订单记录会绕开业务入口，应只用于维护和排查。
