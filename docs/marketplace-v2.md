# 校园二手交易集市 · 数据库设计 V2

**小组图里的 8 个实体都能对应到现有表。** 另保留收藏、评价和支付记录，共 11 张表。本次为现有表增加 3 个字段，补上卖家星级、订单关联流水和买家评价的查询与写入规则。

数据库为 MySQL 8.4 的 `campus_market`。一条商品记录代表一件物品，一笔订单只买一件。用户可以同时买卖，管理员可以给用户充值模拟余额。

后续 [007](../database/007_student_verification.sql) 只给 `users` 添加认证字段，以下实体与联系保持不变。应用权限见[学生认证](../README.md#学生认证)。

## 小组图如何落到数据库

| 图中属性或关系 | 数据库实现 | 这样设计的原因 |
| --- | --- | --- |
| 用户的登录密码 | `users.password_hash` | 后端保存密码哈希，登录时校验，不存明文 |
| 用户的星级 | `v_seller_ratings.star_rating` | 对卖家已完成订单收到的评分求平均。两笔评分为 4、5 分，另一笔未评价，结果为 4.50 分。没有评价时为 `NULL`，页面可显示“暂无评价” |
| 钱包编号 | `wallets.user_id` 同时是主键和指向用户的外键 | 一个用户只有一个钱包，买卖共用同一份余额 |
| 钱包开户时间 | **新增** `wallets.opened_at DATETIME` | 新开户自动记录时间。旧钱包的真实开户时间未知，保留 `NULL` |
| 当前商品标签 | **新增** `products.listing_tag VARCHAR(50)` | 一件商品可填一个短标签，例如“附笔记”。分类仍可选“教材书籍”。不填标签请传 `NULL`，空字符串和纯空白会被拒绝 |
| 商品标签快照 | **新增** `orders.product_tag_snapshot VARCHAR(50)` | 下单时触发器复制标签，之后禁止修改。旧订单不倒填，商品没有标签时也为空 |
| 成交价和标题快照 | `orders.deal_price` 和 `orders.product_title` | 保留下单时的成交价和标题。即使取消后卖家修改了商品，历史订单仍展示原内容 |
| 钱包流水关联订单 | `wallet_transactions.payment_id` 连接 `payments.payment_id`，由 `payments.order_id` 找到订单 | `v_wallet_ledger` 已经完成连接。管理员充值没有对应订单，仍能查到流水 |

## E-R 图

三张图中同名的表指代同一张表。关系线两端的 `||` 表示恰好一条，`o|` 或 `|o` 表示零或一条，`o{` 表示零或多条。实线表示父表的键也参与子表主键，虚线表示普通外键关系。

### 发布、配图与收藏

每件商品只有一个卖家和一个分类，可以有多张图片。用户和商品之间的多对多收藏关系通过 `favorites` 记录。

```mermaid
erDiagram
    direction TB
    users ||..o{ products : "卖家发布"
    categories ||..o{ products : "归类"
    products ||..o{ product_images : "配图"
    users ||--o{ favorites : "收藏"
    products ||--o{ favorites : "被收藏"
```

### 下单、状态日志与评价

买家由 `orders.buyer_id` 确定，卖家由 `products.seller_id` 确定。下单人和变更订单状态的操作人可以不同，例如卖家可取消待交付订单。

```mermaid
erDiagram
    direction TB
    users ||..o{ orders : "买家下单"
    products ||..o{ orders : "历史订单"
    orders ||..o{ order_status_logs : "状态变更"
    users ||..o{ order_status_logs : "操作人"
    orders ||..o| reviews : "买家评价"
```

### 钱包、支付与流水

数据库的主键约束保证每人至多一个钱包，正常注册时触发器自动开户。新订单通过购买过程生成一条支付记录。历史订单可能没有支付记录，因此图中标为可选。

```mermaid
erDiagram
    direction TB
    users ||--o| wallets : "拥有"
    orders ||..o| payments : "对应支付"
    wallets ||..o{ payments : "买家钱包"
    wallets ||..o{ payments : "卖家钱包"
    wallets ||..o{ wallet_transactions : "记入钱包"
    payments |o..o{ wallet_transactions : "交易流水"
    users ||..o{ wallet_transactions : "操作人"
```

例如管理员给小王充值时，流水中的 `user_id` 是小王的编号，`actor_id` 是管理员编号，`payment_id` 和视图里的 `order_id` 都为空。

## 11 张表的数据字典

### 小组图中的 8 个实体

| 实体与表名 | 主键 | 其余字段和规则 |
| --- | --- | --- |
| 用户 `users` | `user_id` | 登录名 `username` 唯一，另存 `password_hash`、昵称 `nickname`、角色 `role`、注册时间 `created_at`。`007` 增加 `student_id`、`school_email`、`is_verified`、`verification_method`、`verified_at`，详见[数据字典](database-design.md) |
| 商品分类 `categories` | `category_id` | 分类名 `category_name` 唯一 |
| 商品 `products` | `product_id` | 卖家 `seller_id` 发布后不可更换，另存 `category_id`、`title`、`description`、`listing_tag`、当前标价 `price`、`status`、`created_at`、`updated_at` |
| 商品图片 `product_images` | `image_id` | `product_id` 对应商品，`image_url` 存图片路径或网址，按 `sort_order` 再按 `image_id` 升序展示，`created_at` 记录添加时间 |
| 订单 `orders` | `order_id` | `product_id`、`buyer_id`、`deal_price`、`product_title`、`product_tag_snapshot`、`status`、`created_at`、`updated_at`、`completed_at`、`cancelled_at`。`active_product_id` 由数据库生成并设为唯一 |
| 订单状态日志 `order_status_logs` | `log_id` | `order_id`、操作人 `actor_id`、`from_status`、`to_status`、`remark`、`changed_at`。创建订单时原状态为空 |
| 钱包 `wallets` | `user_id` | 可用余额 `available_balance`、冻结余额 `frozen_balance` 均不可为负，另存 `opened_at`、`updated_at` |
| 钱包流水 `wallet_transactions` | `transaction_id` | `user_id`、`payment_id`、业务类型 `kind`、可用和冻结变动 `available_delta`、`frozen_delta`，变动后余额 `available_after`、`frozen_after`，另存 `actor_id`、充值请求标识 `request_key`、`remark`、`created_at`。流水只追加 |

### 保留的 3 张业务表

| 表名 | 主键 | 其余字段和规则 |
| --- | --- | --- |
| 收藏 `favorites` | `(user_id, product_id)` | `created_at` 记录收藏时间，联合主键防止重复收藏 |
| 评价 `reviews` | `review_id` | `order_id` 唯一，存 1 到 5 的整数评分 `rating`、可选文字 `content` 和 `created_at`。从订单找到评价人和对应商品 |
| 支付 `payments` | `payment_id` | `order_id` 唯一，`buyer_id` 和 `seller_id` 分别关联买卖双方钱包。另存 `amount`、`status`、购买请求标识 `request_key`、`created_at`、`settled_at`、`refunded_at` |

标价和成交价使用 `DECIMAL(10,2)`，钱包、支付和流水金额使用 `DECIMAL(12,2)`，单位为元。标价为 0 可表示赠送。

## 一笔交易如何完成

假设买卖双方初始余额均为 0，管理员充值 100 元，买家购买一件 30 元的商品。最后两行是两种互斥的结果。

| 操作 | 商品状态 | 订单状态 | 支付状态 | 买家可用 / 冻结 | 卖家可用 | 新增流水 |
| --- | --- | --- | --- | ---: | ---: | --- |
| 管理员充值 | `on_sale` | — | — | 100 / 0 | 0 | `top_up` |
| 下单并冻结 | `reserved` | `pending` | `held` | 70 / 30 | 0 | `hold` |
| 买家确认收货 | `sold` | `completed` | `settled` | 70 / 0 | 30 | 买家 `settle_out` 和卖家 `settle_in` |
| 或在确认前取消 | `on_sale` | `cancelled` | `refunded` | 100 / 0 | 0 | `refund` |

同一商品可以有多笔已取消订单。`active_product_id` 在订单待交付或已完成时等于商品编号，取消后为空。唯一索引保证同一件商品最多有一笔待交付或已完成订单。卖家主动下架时商品状态为 `offline`。

### 后端调用约定

| 操作 | 存储过程与参数顺序 | 业务限制 |
| --- | --- | --- |
| 充值 | `sp_admin_top_up(操作人, 用户, 金额, 请求标识, 备注)` | 仅管理员，充值金额大于 0 |
| 购买 | `sp_purchase_product(买家, 商品, 页面显示价, 请求标识)` | 不允许自购。余额不足、商品不在售或标价变化时失败 |
| 确认收货 | `sp_complete_order(操作人, 订单)` | 仅买家确认，冻结资金结算给卖家 |
| 取消 | `sp_cancel_order(操作人, 订单)` | 买家、卖家或管理员可取消待交付且仍冻结的订单 |
| 评价 | `sp_review_order(操作人, 订单, 评分, 内容)` | 仅该订单买家可评价已完成订单，每单一次 |

操作人和买家编号从后端登录状态取得。充值、购买的每笔新请求都要使用新的请求标识，同一请求因网络超时重试时沿用原标识。

这 5 个过程都自己管理事务，使用 `autocommit=1` 且外层没有事务的连接调用。后端通过存储过程写入，避免分别改余额、订单和流水，也避免绕过评价权限检查。钱包调用示例见[钱包过程说明](wallet-payment.md)。

## 三个可直接验证的查询

在 MySQL 命令行选择数据库后执行。示例用户编号 `1` 可替换为自己的测试用户编号。新库没有交易或用户时，查询可能返回空集。

```sql
USE campus_market;
SET @uid = 1;

-- 1. 查看卖家平均星级和有效评价数量
SELECT seller_id, star_rating, review_count
FROM v_seller_ratings
WHERE seller_id = @uid;

-- 2. 比较下单时的商品信息与当前信息
SELECT o.order_id, o.status, o.product_title, o.deal_price,
       o.product_tag_snapshot, p.listing_tag AS current_tag,
       p.price AS current_price
FROM orders AS o
JOIN products AS p ON p.product_id = o.product_id
WHERE o.buyer_id = @uid
ORDER BY o.order_id DESC
LIMIT 20;

-- 3. 查询最近 20 条流水，充值行的 order_id 应为空
SELECT transaction_id, order_id, kind, available_delta, frozen_delta
FROM v_wallet_ledger
WHERE user_id = @uid
ORDER BY transaction_id DESC
LIMIT 20;
```

## 如何升级本地数据库

拉取 Git 代码只会更新脚本文件。每位使用本地 MySQL 的组员都要在自己的数据库里执行升级。请先按[数据库更新与验证步骤](../database/README.md)确认版本、暂停写入并备份。

新建数据库从 `001` 按顺序执行到 `007`。已有数据库先运行[只读检查](../database/check_marketplace.sql)，按结果决定从哪一步开始。每次执行后重新检查。

| 检查结果 | 下一步 |
| --- | --- |
| `NEED_003` | 只有 8 张基础表，先运行 [003 钱包表](../database/003_wallet_schema.sql)，再检查一次 |
| `NEED_004` | 先运行 [004 钱包过程](../database/004_wallet_routines.sql)，再检查一次 |
| `BASELINE` | 原有表和钱包过程已就绪，依次执行 [005 结构更新](../database/005_marketplace_schema.sql) 和 [006 业务逻辑](../database/006_marketplace_logic.sql) |
| `NEED_006` | 确认 `005` 已成功执行后，只运行 `006` |
| `NEED_007` | 运行 [007 学生认证字段](../database/007_student_verification.sql)，再次检查 |
| `READY` | 更新已完成，无需重跑升级脚本 |
| `CHECK_REQUIRED`、其他异常或 SQL 报错 | 停下来核对结构和报错，先不要继续运行后续脚本 |

升级后再次运行同一个只读检查，确认结果为 `READY`。完整版本包含 **11 张表、2 个视图、5 个存储过程和 8 个触发器**。这项检查只看数据库结构，不核对 `002` 写入的初始分类。
