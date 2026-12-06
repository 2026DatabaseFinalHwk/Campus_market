# 数据库初始化说明

本目录保存可供每位组员执行的 SQL 文件。数据库服务运行在各自电脑上，GitHub 不会自动同步数据库中的新增记录。

## 环境与文件

推荐全组统一使用 MySQL 8.4。不要把 SQL 文件导入不兼容的旧版 MySQL 或直接当作 SQLite 脚本执行。

| 文件 | 用途 |
| --- | --- |
| `001_schema.sql` | 创建 `campus_market` 数据库与 8 张基础表、索引和约束 |
| `002_seed_categories.sql` | 补充五个公共分类，不创建真实用户、商品或订单 |

表与字段说明见 [数据库设计文档](../docs/database-design.md)。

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
```

上述相对路径以启动 MySQL 客户端时所在的项目根目录为基准。如果提示找不到文件，退出客户端，进入正确目录后重新登录。

脚本不包含 `DROP TABLE` 或清空数据的语句。已有表结构一致时可以再次执行：建表语句会跳过已有表，分类脚本只补充缺少的分类。数据库或表已存在的提示不等于迁移已完成；执行中如出现错误，应先解决再继续开发。

## 检查结果

```sql
USE campus_market;
SHOW TABLES;
SELECT category_id, category_name FROM categories ORDER BY category_id;
SHOW CREATE TABLE orders\G
```

新建空库应得到以下 8 张表：

- `users`
- `categories`
- `products`
- `product_images`
- `orders`
- `order_status_logs`
- `favorites`
- `reviews`

分类包含“教材书籍、数码产品、生活用品、文体用品、其他”。如果库里原本还有其他分类，脚本会保留它们；不要依赖某个分类的固定编号，应通过查询取得实际 `category_id`。

## 运行数据库验证

验证脚本需要 Python 3.10 或以上版本，现有 Python 3.13 可以使用；只使用 Python 标准库，无需额外安装 Python 包。先启动 MySQL，并使用具有创建、访问和删除临时数据库权限的账号，开发环境的 root 账号可以运行。

在项目根目录的 **PowerShell** 中执行：

```powershell
python tests/verify_database.py --mysql mysql --protocol TCP --host 127.0.0.1 --port 3306 --user root --password-prompt
```

按提示输入自己的 MySQL 密码，密码输入不会显示。`--mysql mysql` 要求 MySQL 客户端已加入 PATH；如果没有，可把第二个 `mysql` 换成带引号的 `mysql.exe` 完整路径。

脚本为每次运行创建独立的 `campus_market_verify_<uuid>` 临时数据库，在其中导入两份 SQL 并检查约束，结束时清理这个临时库。**它不会修改业务数据库 `campus_market`，也不会替你完成业务库的初始化。** 正常成功输出包含 `All 29 checks passed.` 和临时数据库已移除的提示。

2026-12-06 已在隔离 MySQL 8.4.13 实例通过全部 29 项检查，范围和限制见 [数据库验证记录](../docs/database-validation.md)。这份结果不代表任何组员的本机业务库已经导入或验证。

## 后续修改与共享

初始化后的结构变更应保存为新的编号 SQL，例如 `003_add_user_status.sql`，写明执行条件与影响，并在测试库验证后共享。不要悄悄修改已经被大家执行过的初始化脚本，让各人的数据库出现差异。

组员更新 Git 仓库只会获得新的文件，不会自动执行 SQL。数据库负责人需在 Pull Request 中说明新增脚本及执行顺序，各成员更新仓库后自行执行。

公共初始化数据应使用虚构内容。不要提交本机 MySQL 安装目录或数据目录、真实个人信息、实际密码、私有连接配置或含真实数据的备份。网站用户的 `password_hash` 应由后端使用密码哈希算法生成，不填写 MySQL root 密码，也不直接保存明文登录密码。

本阶段完成基础表设计；视图、存储过程、触发器、前后端接口及完整交易流程在后续任务中实现。
