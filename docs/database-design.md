# 校园二手交易集市：基础数据库设计

本文详述最初的 8 张基础表、后续新增的商品和订单字段，以及 `008` 的订单留言表。升级到 `017` 后共 20 张业务表。新增设计见[消息、议价与管理](#消息议价与管理)。钱包相关 3 张表及组内 E-R 图见[数据库设计 V2](marketplace-v2.md)与[模拟钱包与支付](wallet-payment.md)。`005`、`006` 补充开户时间、标签快照、评价与视图，`007` 添加学生认证字段。数据库为 MySQL 8.4 的 `campus_market`，使用 InnoDB、`utf8mb4` 字符集和 `utf8mb4_0900_ai_ci` 排序规则。

## 业务范围与假设

- 同一个账号可以同时是买家和卖家；`role` 区分普通用户与管理员，不区分买卖身份。
- 一条商品记录表示一件物品，不设计数量库存、购物车、多商品订单或真实支付。
- 商品价格为 0 时表示赠送；当前购买流程同时创建订单并冻结模拟余额，随后线下交付、确认收货并结算。
- 同一件商品最多有一个待交付或已完成订单，可以保留多个已取消订单。
- 一个订单最多有一条买家评价。首版不实现买卖双方互评。
- 下单后买卖双方可读取该订单的留言，只有订单为 `pending` 时可以发送；完成或取消后保留历史。权限和发送时的状态检查由后端执行。
- 商品发布后不转移卖家，订单创建后不改变其商品、买家或成交快照。`004`、`006` 和 `009` 的触发器保护这些字段，后端也应校验。
- 用户名与分类名称采用当前排序规则进行唯一性比较，不能依赖大小写差异注册两个账号。

## 表关系

核心交易关系：

```mermaid
erDiagram
    direction TB
    users ||--o{ products : "发布"
    categories ||--o{ products : "分类"
    products ||--o{ orders : "关联订单历史"
    users ||--o{ orders : "购买"
```

商品与订单的附属数据：

```mermaid
erDiagram
    direction TB
    products ||--o{ product_images : "图片"
    products ||--o{ favorites : "被收藏"
    orders ||--o{ order_status_logs : "状态历史"
    orders ||--o| reviews : "买家评价"
    orders ||--o{ order_messages : "面交留言"
```

此外，`favorites.user_id` 关联收藏用户，`order_status_logs.actor_id` 关联执行操作的用户，`order_messages.sender_id` 关联留言发送者。评价者通过 `reviews.order_id → orders.buyer_id` 查询，卖家通过 `orders.product_id → products.seller_id` 查询。

## 消息、议价与管理

`014` 将 `products.campus` 独立为可空列，订单保留成交时的校区。`015` 用 `orders.delivered_at` 区分交付前和待买家确认。已申报交付后不能直接退款，超时由系统发起争议，管理员核对双方说明后裁决。退款后商品保持下架。`016` 支持隐藏已售或预订商品的违规展示，历史交易不变。

`017` 在 `notifications` 按 `(user_id, event_type, source_id)` 唯一标识接收者的一次事件。通知与业务事务一起提交，通知时间与读取时间分别存放在 `created_at`、`read_at`。消息中心按接收者合并订单通知、咨询和订单留言。每个用户可收到多条通知，一条通知可选关联一笔订单或一件商品。


`009` 在原有的三张表上补充信息。旧商品没有填写的成色、原价和面交点保留为空。用户常用校区与具体商品的面交校区分开维护。

| 原表 | 新增字段 | 业务规则 |
| --- | --- | --- |
| `users` | `avatar_url, campus, bio, session_version, is_suspended` | 头像保存为本站路径。改密和账号停用、恢复会更新会话版本，使旧登录失效 |
| `products` | `item_condition, original_price, negotiable, meetup_location, moderation_reason` | 原价是购入价，公开标价仍用 `price`。管理员下架后，仅管理员可解除限制，恢复发布由卖家决定 |
| `orders` | `campus_snapshot, category_snapshot, meetup_snapshot, expires_at` | 前三项下单时写入，此后不能改。新订单 48 小时内待交付，升级前没有期限的历史订单保留空值 |

```mermaid
erDiagram
    direction TB
    users ||--o{ inquiry_threads : "买家发起"
    products ||--o{ inquiry_threads : "商品咨询"
    inquiry_threads ||--o{ inquiry_messages : "双方私信"
    inquiry_threads ||--o{ product_offers : "历次报价"
    product_offers o|--o{ inquiry_messages : "报价通知"
```

`010` 以 `(product_id, buyer_id)` 唯一确定一段咨询。`inquiry_messages.read_at` 表示对方读过的时间。`product_offers` 通过生成列 `active_slot` 和唯一索引限制每段咨询最多一条待确认或已同意的报价。`013` 替换下单过程，锁定商品后查找当前买家的有效议定价，与 `expected_price` 核对后才冻结余额。下单后，该报价变为 `used`，其余有效报价变为 `expired`。

```mermaid
erDiagram
    direction TB
    orders ||--o{ order_message_reads : "每人一个已读位置"
    order_messages ||--o{ order_message_reads : "最后已读留言"
    orders ||--o| order_disputes : "最多一次争议"
    products ||--o{ product_reports : "商品举报"
    users ||--o{ admin_actions : "管理员执行"
```

| 表 | 约束与处理 |
| --- | --- |
| `order_message_reads` | 订单和用户组成主键。`last_message_id` 只向前移动。未读数汇总对方发来的新订单留言和未读咨询 |
| `order_disputes` | 交付前后每个阶段各限一条，保留发起人、原因、处理人、结论和时间。处理期间禁止确认、取消及超时退款 |
| `product_reports` | 同一用户对同一商品最多一条未结案举报。支持违规下架和驳回 |
| `admin_actions` | 记录停用或恢复用户、下架商品或解除限制、代取消订单的操作者、对应对象、时间和原因 |

`011` 和 `012` 通过订单日志触发器在原退款事务内完成争议结案、退款备注和管理员操作记录。退款仍复用 `sp_cancel_order`。常规启动程序在启动时及运行期间约每分钟检查一次到期订单。交付前争议驳回后，对有期限的订单重新计时 48 小时。后台处理工单不需要读取私人消息。

统计采用东八区 `completed_at`，只计入 `completed` 订单。分类与校区优先使用订单快照，旧单按当前商品信息归类并提示历史数据口径。天数无成交时补零，零金额订单计入成交笔数。

## 数据字典

约定：`BIGINT UNSIGNED` 是非负大整数；自增主键由数据库分配。下表未标“可空”的字段都不允许 `NULL`。`CURRENT_TIMESTAMP` 表示插入时的服务器时间，`updated_at` 在该行发生实际更新时自动刷新。

### users：用户

| 字段 | 类型 | 约束 / 默认值 | 含义 |
| --- | --- | --- | --- |
| `user_id` | `BIGINT UNSIGNED` | 主键、自增 | 用户编号 |
| `username` | `VARCHAR(50)` | 唯一 | 登录账号 |
| `password_hash` | `VARCHAR(255)` | 非空 | 后端生成的密码哈希 |
| `nickname` | `VARCHAR(50)` | 非空 | 展示昵称，允许重复 |
| `role` | `ENUM('user','admin')` | 默认 `user` | 用户权限角色 |
| `created_at` | `DATETIME` | 默认当前时间 | 账号创建时间 |
| `student_id` | `VARCHAR(30)` | 可空、唯一 | 学校核验的学号，保留前导零 |
| `school_email` | `VARCHAR(100)` | 可空、唯一 | 已验证的校园邮箱 |
| `is_verified` | `BOOLEAN` | 非空、默认 `0` | 是否通过平台认证，与管理员角色分开 |
| `verification_method` | `ENUM('email','sso')` | 可空 | 校园邮箱验证或学校统一认证 |
| `verified_at` | `DATETIME` | 可空 | 最近一次认证成功时间 |

最后五列由 [007](../database/007_student_verification.sql) 添加。未认证时只有 `is_verified=0`，其余四列为空。认证成功时后端一次写入 `is_verified=1`、方式、时间和核实的身份信息。`email` 要求邮箱并保留空学号，`sso` 要求校方核验的学号。变更绑定前应重新核验，撤销时一次清空四列并将状态置零。唯一索引允许多名未认证用户保留空值。

唯一索引 `uk_users_username(username)` 防止重复账号。密码哈希与 MySQL root 密码无关；不向表中存放明文登录密码。

### categories：分类

| 字段 | 类型 | 约束 / 默认值 | 含义 |
| --- | --- | --- | --- |
| `category_id` | `BIGINT UNSIGNED` | 主键、自增 | 分类编号 |
| `category_name` | `VARCHAR(50)` | 唯一 | 分类名称 |

唯一索引为 `uk_categories_name(category_name)`。初始分类脚本按名称补充记录，不假定编号为 1 至 5。

### products：商品

| 字段 | 类型 | 约束 / 默认值 | 含义 |
| --- | --- | --- | --- |
| `product_id` | `BIGINT UNSIGNED` | 主键、自增 | 商品编号 |
| `seller_id` | `BIGINT UNSIGNED` | 外键 → `users.user_id` | 发布者 |
| `category_id` | `BIGINT UNSIGNED` | 外键 → `categories.category_id` | 所属分类 |
| `title` | `VARCHAR(120)` | 去除首尾空格后长度大于 0 | 商品标题 |
| `description` | `TEXT` | 非空 | 商品说明 |
| `listing_tag` | `VARCHAR(50)` | 可空，非空时须包含非空白字符 | 当前可选标签，`005` 新增 |
| `price` | `DECIMAL(10,2)` | 大于等于 0 | 当前标价，0 表示赠送 |
| `status` | `ENUM('on_sale','reserved','sold','offline')` | 默认 `on_sale` | 在售、预订、成交、下架 |
| `created_at` | `DATETIME` | 默认当前时间 | 发布时间 |
| `updated_at` | `DATETIME` | 默认当前时间，自动更新 | 最近修改时间 |

金额使用定点小数，避免将二进制浮点数用于金额计算。商品描述的非空约束不等于非空字符串；前端与后端仍需校验内容长度。

### product_images：商品图片

| 字段 | 类型 | 约束 / 默认值 | 含义 |
| --- | --- | --- | --- |
| `image_id` | `BIGINT UNSIGNED` | 主键、自增 | 图片记录编号 |
| `product_id` | `BIGINT UNSIGNED` | 外键 → `products.product_id` | 所属商品 |
| `image_url` | `VARCHAR(1024)` | 去除首尾空格后长度大于 0 | 图片地址或相对路径 |
| `sort_order` | `SMALLINT UNSIGNED` | 默认 0 | 展示序号 |
| `created_at` | `DATETIME` | 默认当前时间 | 添加时间 |

图片文件本身存放在文件存储中，表内只保存引用。按 `sort_order, image_id` 排序；允许相同序号，`image_id` 用于稳定排序。

### orders：订单

| 字段 | 类型 | 约束 / 默认值 | 含义 |
| --- | --- | --- | --- |
| `order_id` | `BIGINT UNSIGNED` | 主键、自增 | 订单编号 |
| `product_id` | `BIGINT UNSIGNED` | 外键 → `products.product_id` | 购买的商品 |
| `buyer_id` | `BIGINT UNSIGNED` | 外键 → `users.user_id` | 买家 |
| `deal_price` | `DECIMAL(10,2)` | 大于等于 0 | 下单时的成交价格快照 |
| `product_title` | `VARCHAR(120)` | 去除首尾空格后长度大于 0 | 下单时的商品标题快照 |
| `product_tag_snapshot` | `VARCHAR(50)` | 可空，下单后不可变 | 由 `006` 的触发器从商品标签复制，历史订单保留空值 |
| `status` | `ENUM('pending','completed','cancelled')` | 默认 `pending` | 待交付、已完成、已取消 |
| `created_at` | `DATETIME` | 默认当前时间 | 下单时间 |
| `updated_at` | `DATETIME` | 默认当前时间，自动更新 | 最近修改时间 |
| `completed_at` | `DATETIME` | 可空 | 完成时间 |
| `cancelled_at` | `DATETIME` | 可空 | 取消时间 |
| `active_product_id` | `BIGINT UNSIGNED` 生成列 | 数据库计算，可空、唯一 | 限制同一商品的有效订单 |

`active_product_id` 不由前端或后端直接填写：

```sql
CASE WHEN status IN ('pending', 'completed')
     THEN product_id
     ELSE NULL
END
```

`uk_orders_active_product(active_product_id)` 使同一商品最多有一条 `pending` 或 `completed` 订单。MySQL 唯一索引允许多个 `NULL`，所以已取消订单可以保留多条，取消后可以重新下单。已完成订单仍占据这个唯一值，因此已成交商品不能再次产生有效订单。

`chk_orders_terminal_time` 检查状态和终结时间：

| 状态 | `completed_at` | `cancelled_at` |
| --- | --- | --- |
| `pending` | 必须为空 | 必须为空 |
| `completed` | 必须非空 | 必须为空 |
| `cancelled` | 必须为空 | 必须非空 |

更新状态和对应终结时间必须在同一条 `UPDATE` 中完成。此约束检查行内的一致性，不负责确认操作人权限或判断状态是否允许迁移；这些由后端事务处理。

### order_status_logs：订单状态记录

| 字段 | 类型 | 约束 / 默认值 | 含义 |
| --- | --- | --- | --- |
| `log_id` | `BIGINT UNSIGNED` | 主键、自增 | 日志编号 |
| `order_id` | `BIGINT UNSIGNED` | 外键 → `orders.order_id` | 对应订单 |
| `actor_id` | `BIGINT UNSIGNED` | 外键 → `users.user_id` | 执行操作的用户 |
| `from_status` | `ENUM('pending','completed','cancelled')` | 可空 | 原状态，首次创建时为空 |
| `to_status` | `ENUM('pending','completed','cancelled')` | 非空 | 新状态 |
| `remark` | `VARCHAR(255)` | 可空 | 操作说明 |
| `changed_at` | `DATETIME` | 默认当前时间 | 发生时间 |

检查约束要求 `from_status` 为空或与 `to_status` 不同。该检查不代表任意两个不同状态之间都允许迁移，也不保证日志与订单当前状态一致；应用应在同一事务中更新订单并写日志。

### favorites：收藏

| 字段 | 类型 | 约束 / 默认值 | 含义 |
| --- | --- | --- | --- |
| `user_id` | `BIGINT UNSIGNED` | 联合主键；外键 → `users.user_id` | 收藏者 |
| `product_id` | `BIGINT UNSIGNED` | 联合主键；外键 → `products.product_id` | 被收藏商品 |
| `created_at` | `DATETIME` | 默认当前时间 | 收藏时间 |

主键为 `(user_id, product_id)`，同一个用户不能重复收藏同一件商品。

### reviews：评价

| 字段 | 类型 | 约束 / 默认值 | 含义 |
| --- | --- | --- | --- |
| `review_id` | `BIGINT UNSIGNED` | 主键、自增 | 评价编号 |
| `order_id` | `BIGINT UNSIGNED` | 唯一；外键 → `orders.order_id` | 被评价的交易 |
| `rating` | `TINYINT UNSIGNED` | 1 至 5 | 评分 |
| `content` | `TEXT` | 可空 | 评价正文 |
| `created_at` | `DATETIME` | 默认当前时间 | 评价时间 |

`uk_reviews_order(order_id)` 保证一个订单最多一条评价。后端从登录会话中取用户编号，`sp_review_order` 检查其是否为已完成订单的买家。

### order_messages：订单留言

该表由 [008_order_messages.sql](../database/008_order_messages.sql) 创建，表注释以 `CM008` 开头，原有订单无需补写留言。

| 字段 | 类型 | 约束 / 默认值 | 含义 |
| --- | --- | --- | --- |
| `message_id` | `BIGINT UNSIGNED` | 主键、自增 | 留言编号，也用于稳定排序 |
| `order_id` | `BIGINT UNSIGNED` | 外键 → `orders.order_id` | 留言所属订单 |
| `sender_id` | `BIGINT UNSIGNED` | 外键 → `users.user_id` | 已登录的发送者 |
| `content` | `VARCHAR(500)` | 非空；去除首尾空格后长度为 1 至 500 | 面交沟通内容 |
| `created_at` | `DATETIME` | 默认当前时间 | 发送时间 |

`idx_messages_order_id(order_id, message_id)` 支持读取订单的留言并按编号排序；`idx_messages_sender(sender_id)` 支持发送者关联。`chk_messages_content` 拒绝空白内容，`fk_messages_order`、`fk_messages_sender` 保证引用存在，删除和更新父键均采用 `RESTRICT`。这些约束不保证发送者是买卖双方，也不检查订单状态，必须由 API 校验。

## 索引与删除规则

除各表主键和前文列出的唯一索引外，还设置以下普通索引：

| 索引 | 列 | 服务的查询 |
| --- | --- | --- |
| `idx_products_status_category_created` | `status, category_id, created_at` | 按状态、分类筛选商品并按发布时间排序 |
| `idx_products_seller_created` | `seller_id, created_at` | 某用户发布的商品 |
| `idx_products_category` | `category_id` | 分类关联与按分类查找 |
| `idx_product_images_product_sort` | `product_id, sort_order, image_id` | 商品图片的稳定展示顺序 |
| `idx_orders_product_created` | `product_id, created_at` | 商品的历史订单 |
| `idx_orders_buyer_status_created` | `buyer_id, status, created_at` | 买家的订单列表与状态筛选 |
| `idx_order_status_logs_order_changed` | `order_id, changed_at, log_id` | 订单状态历史 |
| `idx_order_status_logs_actor` | `actor_id` | 操作人关联与查询 |
| `idx_favorites_product` | `product_id` | 某商品的收藏记录 |
| `idx_messages_order_id` | `order_id, message_id` | 按订单读取和分页排序留言 |
| `idx_messages_sender` | `sender_id` | 留言发送者关联 |

联合索引依赖最左列匹配，不保证任意筛选组合都同样高效。真实接口完成后，应结合查询和 `EXPLAIN` 再调整索引。

所有外键的更新规则均为 `RESTRICT`，不随父表主键修改而级联更新。

- 删除商品会级联删除其图片和收藏；删除用户会级联删除其收藏。
- 商品的卖家与分类、订单的商品与买家、日志的订单与操作人、评价的订单均使用 `ON DELETE RESTRICT`，避免删除被引用的交易相关记录。
- 留言引用的订单和发送者同样使用 `ON DELETE RESTRICT`；完成、取消不会删除已保存的沟通记录。
- 例如，已有订单的商品不能直接删除，优先使用 `offline` 等业务状态处理展示；有交易关联的账号也不能随意物理删除。

## 规范化说明

按当前业务假设，将用户、分类、商品、订单及各类附属数据分开保存：商品只保存分类编号，不重复存分类名称；订单不重复存卖家编号；评价不重复存买家编号。收藏关系使用联合主键，其创建时间依赖完整的“用户与商品”组合。

订单中的 `deal_price`、`product_title` 和 `product_tag_snapshot` 表示下单时的价格、标题和标签。商品信息后续修改时，这些历史字段保持原值。`active_product_id` 是用于物理唯一索引的生成列。最终课程报告应列出候选键与函数依赖，按逻辑关系模式说明 3NF。

## 交易过程与后端权限

表约束不能替代完整业务逻辑。003/004 已提供模拟钱包交易过程，以下基础状态变化由这些过程连同资金变动一起完成，后端不要另写一套仅修改订单的流程。前端提交的用户编号、价格和状态都不能直接当作可信事实；后端应从登录身份和数据库当前记录获取它们。

### 下单

调用 `sp_purchase_product`：在同一事务中锁定商品，确认在售且买家不是卖家；校验价格与余额，创建 `pending` 订单与 `held` 付款，冻结金额，把商品改为 `reserved`，写入资金流水及 `NULL → pending` 状态日志；全部成功后提交，失败则回滚。

唯一索引是防止重复有效订单的额外保障。即使同时收到两次下单请求，也必须正确处理锁等待或唯一键冲突，向调用者返回商品已被预订的结果。

### 取消

调用 `sp_cancel_order`：允许买家、卖家或管理员取消未申报交付且无争议的订单；事务内锁定相关记录、退回冻结金额、将付款改为 `refunded`，在同一条订单更新中设置 `status='cancelled'` 和 `cancelled_at`，无违规限制的商品恢复在售，写流水和日志。取消后允许使用新请求标识重新购买。

### 完成

调用 `sp_complete_order`，只允许订单买家确认收货。事务内将买家冻结金额转入卖家可用余额、付款改为 `settled`；同时设置订单 `status='completed'` 与 `completed_at`，商品改为 `sold`，写双方流水和日志。`completed`、`cancelled` 为业务终结状态，不能通过过程恢复为 `pending`。旧订单若没有付款记录会被拒绝结算或退款。

### 评价

后端调用 `sp_review_order`。过程锁定订单、验证买家身份与完成状态、检查是否已有评价，接受 1 到 5 的整数评分和可空正文。卖家星级及评价数由 `v_seller_ratings` 统计，仅计入已完成的交易。

### 订单留言权限

后端根据登录身份和订单确定买卖双方，只向双方提供留言读取接口。发送时在事务内锁定订单行、重新核对参与方与 `pending` 状态，再插入留言；确认收货和取消也使用该订单行锁，因此不能在订单结束后继续发言。`sender_id` 不采用浏览器指定的任意用户编号。权限控制也适用于管理员，管理员身份不直接获得他人订单留言的读取权。

## 本阶段与后续交付

当前提供 20 张业务表、2 个视图、5 个存储过程、26 个触发器和五条公共分类数据。普通项目库按编号手动升级至 `017`。演示库使用[启动说明](../backend/README.md)自动升级。`tests/verify_marketplace.py` 验证数据库升级和钱包约束，`tests/verify_backend.py` 在另一个随机临时库验证网站接口、交易、管理权限和核账。

后续课程报告需补充需求分析、完整 E-R 与关系模式、函数依赖与 3NF 分析、典型查询与索引评估、事务设计、测试结果以及小组分工。对已有结构的修改使用新的增量 SQL 文件，并记录每位组员需要执行的顺序。

## 技术参考

- [MySQL 8.4：CHECK 约束](https://dev.mysql.com/doc/refman/8.4/en/create-table-check-constraints.html)
- [MySQL 8.4：生成列](https://dev.mysql.com/doc/refman/8.4/en/create-table-generated-columns.html)
- [MySQL 8.4：外键约束](https://dev.mysql.com/doc/refman/8.4/en/create-table-foreign-keys.html)
