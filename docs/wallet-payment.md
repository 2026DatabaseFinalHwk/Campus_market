# 站内模拟钱包与支付

本模块用于课程演示：管理员发放模拟余额，用户购买商品，线下交付后确认收货，卖家获得余额。余额不能兑换现金，没有微信、支付宝、银行充值或提现。

`003_wallet_schema.sql` 和 `004_wallet_routines.sql` 在原有 8 张表上新增 3 张表，保留原数据，不给旧订单补造付款。`005` 和 `006` 保留以下调用方式，新增开户时间及按订单查询流水的视图。完整设计见[小组 E-R 图与数据字典](marketplace-v2.md)。网站页面、登录认证和 HTTP 接口仍待开发。

## 业务约定

同一个用户既能买也能卖，只需一个钱包。金额使用 `DECIMAL` 定点小数，精确到分；不要在后端用浮点数计算金额。钱包的可用余额与冻结余额均非负，两者之和不超过 `9999999999.99`。

| 操作 | 买家可用 | 买家冻结 | 卖家可用 | 结果 |
| --- | ---: | ---: | ---: | --- |
| 管理员给初始零余额买家充值 100 | 100 | 0 | 0 | 写入充值流水 |
| 买家购买 30 元商品 | 70 | 30 | 0 | 订单待交付，商品已预订 |
| 确认收货 | 70 | 0 | 30 | 订单完成，商品售出 |
| 或在确认前取消 | 100 | 0 | 0 | 订单取消，商品恢复可售 |

最后两行是两种不同的后续结果，不能先确认收货再调用取消。第一版不处理成交后的退货、部分退款、购物车、手续费或现金提现。

下单与余额付款是同一次操作；余额不足时整体失败，不留下占用商品的订单。`pending` 表示已冻结金额、等待交付，不是等待付款。0 元赠送商品仍允许下单，并留下金额为 0 的付款与流水。

## 表关系与字段

```mermaid
erDiagram
    direction TB
    users ||--|| wallets : "拥有"
    orders ||--o| payments : "付款记录"
    wallets ||--o{ payments : "买家或卖家"
    wallets ||--o{ wallet_transactions : "余额变动"
    payments |o--o{ wallet_transactions : "关联资金流水"
```

新用户通过触发器自动获得零余额钱包；003 为现有用户补充缺失钱包，已有钱包余额不变。一个订单最多一条付款；新业务下单必有付款，旧订单可能没有。充值流水不关联付款，其余流水关联付款。流水另有 `actor_id → users.user_id` 外键记录操作人。

### wallets：钱包

| 字段 | 含义 |
| --- | --- |
| `user_id` | 主键及用户外键，一人一个钱包 |
| `available_balance` | 可以用于购买的余额，`DECIMAL(12,2)` |
| `frozen_balance` | 已用于待交付订单、暂不能消费的余额 |
| `updated_at` | 最近实际变更时间 |
| `opened_at` | `005` 新增，新钱包记录开户时间，旧钱包未知时为空 |

### payments：付款记录

| 字段 | 含义 |
| --- | --- |
| `payment_id` | 自增主键 |
| `order_id` | 唯一订单外键，一单一付款 |
| `buyer_id`、`seller_id` | 下单时的买卖双方快照，关联钱包 |
| `amount` | 实际成交金额快照 |
| `status` | `held` 冻结、`settled` 已结算、`refunded` 已退回 |
| `request_key` | 购买请求标识，与买家编号组成唯一键 |
| `created_at`、`settled_at`、`refunded_at` | 创建、结算、退回时间；状态与终结时间有一致性检查 |

付款的交易双方、订单、金额和请求标识不可修改。订单的商品、买家、成交价格和标题快照不可修改；商品发布后不能更换卖家，防止历史交易错误归属。

### wallet_transactions：资金流水

| 字段 | 含义 |
| --- | --- |
| `transaction_id` | 自增主键 |
| `user_id` | 本条流水属于哪个钱包 |
| `payment_id` | 关联付款，充值时为空 |
| `kind` | `top_up`、`hold`、`settle_out`、`settle_in`、`refund` |
| `available_delta`、`frozen_delta` | 两种余额的变化量，可以为负数 |
| `available_after`、`frozen_after` | 本次变化后的余额快照 |
| `actor_id` | 发起操作的用户；充值时必须是管理员 |
| `request_key` | 充值请求标识，其他流水为空；与管理员编号组成唯一键 |
| `remark`、`created_at` | 操作说明与时间 |

流水只追加，触发器拒绝 `UPDATE` 和 `DELETE`。同一付款、同一钱包、同一流水类型最多一条。结算时有两条流水：买家冻结余额减少、卖家可用余额增加。

## 给后端组员：四个业务入口

后端应调用这些过程，不要在多个独立 SQL 中分别扣钱、改订单、写流水。过程通过 `SQL SECURITY DEFINER` 使用创建者权限执行，数据库账号只供可信后端使用；这不是让网页直接连接数据库的接口。

**业务用户 ID 必须来自后端验证过的登录会话。** 过程会检查指定操作人角色或订单归属，但不知道浏览器实际是谁：如果后端任由用户填写管理员 ID，仍然存在越权。MySQL `root` 是数据库账号，与 `users.role='admin'` 的网站管理员不是一个概念。上线接口时应使用专用数据库账号，限制直接修改钱包、付款、流水和订单，按所需过程授予 `EXECUTE`；不能把数据库密码发给最终用户。

### 1. 管理员充值

```sql
CALL sp_admin_top_up(管理员用户ID, 目标用户ID, 金额, '唯一请求标识', '充值原因');
```

返回 `transaction_id, user_id, available_balance, frozen_balance`。只允许管理员，目标用户须存在，金额必须为正数且最多两位小数。建议填写充值原因以便小组追踪演示资金来源。

同一管理员使用相同请求标识、目标、金额和备注重试，不会再次充值；相同标识配上不同数据会报错。返回的余额是本次调用读取的钱包余额，可能包含首次充值以后发生的其他交易；确认充值结果应使用返回的流水编号。

### 2. 下单并付款冻结

```sql
CALL sp_purchase_product(买家用户ID, 商品ID, 页面确认的价格, '唯一请求标识');
```

返回 `order_id, payment_id, payment_status`，首次成功状态为 `held`。

过程读取数据库当前商品价格，不信任客户端指定扣费金额；`expected_price` 只是核对买家确认的价格。价格变动时提示刷新后重新确认。校验商品在售、买家不是卖家、钱包余额充足后，在同一事务中创建订单和付款、冻结金额、预订商品、记录资金流水及订单状态日志。

相同买家、相同请求标识重复调用返回原订单；换商品或价格却重复使用旧标识会被拒绝。订单取消后再次购买，必须生成新的请求标识。原请求重试只查询原结果，不重新发起购买。

### 3. 确认收货，卖家收款

```sql
CALL sp_complete_order(买家用户ID, 订单ID);
```

只有订单买家可以确认。过程将买家冻结金额转入卖家可用余额，付款设为 `settled`，订单设为 `completed`，商品设为 `sold`，同时记录双方流水和状态日志。返回 `order_id, payment_id, payment_status`。重复确认返回原成功结果，不会重复转账。

### 4. 取消待交付订单

```sql
CALL sp_cancel_order(操作人用户ID, 订单ID);
```

买家、卖家或管理员可以取消待交付订单。过程把买家冻结金额退回可用余额，付款设为 `refunded`，订单设为 `cancelled`，商品恢复 `on_sale`。返回列同上。重复取消只返回原结果，不会重复退款，也不会干扰后来购买该商品的新订单。

已完成订单不能取消，已取消订单不能确认收货。现有但没有 `payments` 记录的旧订单会明确报错，需要单独核实历史交易，不能假定此前已经扣过余额。

## 调用规则、幂等和事务

- 在 `autocommit=1` 且当前连接没有活动事务时调用。每个过程自己开始、提交或回滚事务，调用端不能再包一层 `BEGIN`。外层事务会被拒绝，不会被偷偷提交或回滚。
- `request_key` 为 1–64 个 ASCII 字符，首字符为字母或数字，其余可用字母、数字、点、下划线、冒号、短横线；可使用后端生成的 UUID。新操作用新标识，超时重试沿用原标识。
- 充值和购买标识的作用域不同：充值按管理员区分，购买按买家区分。不要把每次 HTTP 重试都当作新充值或新购买。
- 对同一商品加行锁，使同时购买、确认、取消按顺序处理；涉及两个钱包时按用户 ID 从小到大加锁。同一买家的余额不会被并发消费成负数。
- 一次业务中的余额、付款、订单、商品、资金流水和订单日志一起提交；任一步骤报错会整体回滚。
- 数据库仍可能因其他模块的锁顺序或外部操作报死锁（1213）或锁等待超时（1205）。后端只对这类可重试错误做有限次重试，沿用原请求标识；余额不足、无权限、价格改变等业务错误不能盲目重试。
- 连接中断不等于交易失败：可能已提交但响应丢失。先用同一业务标识重试获取结果，不能换标识重新扣费。
- 后端驱动调用存储过程后应读取完返回结果集再把连接归还连接池。

触发器只提供部分数据库保护。可信数据库维护账号仍能执行其他直接写入或 DDL；完整性保证针对通过这四个过程执行的业务，不代表允许任意 SQL 修改余额后系统仍能自动纠正。商品管理接口也应禁止在预订或已售状态下绕过交易过程更改交易状态。

## 演示与核对

先执行 `SELECT user_id, username, role FROM users;` 和商品查询，找到实际存在的用户与商品编号。上述调用中的中文参数是说明性占位符，不能直接作为 SQL 执行；将其替换成实际编号与金额。当前脚本不会创建可登录的演示账号或自动提升任何账号的管理员权限，注册和密码哈希由后端实现。

```sql
SELECT user_id, available_balance, frozen_balance FROM wallets ORDER BY user_id;

SELECT o.order_id, o.product_title, o.status AS order_status,
       p.buyer_id, p.seller_id, p.amount, p.status AS payment_status
FROM orders AS o JOIN payments AS p ON p.order_id = o.order_id
ORDER BY o.order_id;

SELECT transaction_id, user_id, kind, available_delta, frozen_delta,
       available_after, frozen_after, actor_id, remark
FROM wallet_transactions ORDER BY transaction_id;
```

所有钱包以零余额起始、仅通过过程操作时，应符合：

1. 所有用户的可用余额加冻结余额之和，等于管理员累计充值金额。
2. 每个用户的当前两种余额，分别等于其对应流水变化量的累计和。
3. 每个用户的冻结余额，等于其所有 `held` 付款金额之和。

充值是唯一产生模拟资金的入口；冻结、结算、取消均不增加全站资金。用独立临时库运行 `tests/verify_wallet.py` 可验证这些规则，具体结果见 [验证记录](database-validation.md)。

## 技术参考

- [MySQL 8.4：事务与回滚](https://dev.mysql.com/doc/refman/8.4/en/commit.html)
- [MySQL 8.4：锁定读](https://dev.mysql.com/doc/refman/8.4/en/innodb-locking-reads.html)
- [MySQL 8.4：SET TRANSACTION 与活动事务限制](https://dev.mysql.com/doc/refman/8.4/en/set-transaction.html)
- [MySQL 8.4：存储对象的执行权限](https://dev.mysql.com/doc/refman/8.4/en/stored-objects-security.html)
