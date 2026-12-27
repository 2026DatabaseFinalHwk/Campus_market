# 校园集市 · 课程内测

适配 975b58c 版本的 Ubuntu 云端部署。只在组长管理的 ECS 上安装。压缩包本身是 Python 的可执行 ZIP，包含可阅读的安装脚本与源码，无需解压。没有预设密码，没有 MySQL 数据文件。

从包含部署模块的 Git 工作区根目录执行 `python deploy/pack_course.py ../output/CampusMarketPilot.zip`。本地源码可以更新。云端安装器会核对原站 `/opt/Campus_market` 的提交，使用这套升级包时请保留原站的 `975b58c` 基线。

## 可选的公开体验

默认只提供内测用户名。仅限两个专用模拟账号，先确认没有个人信息或真实交易数据，也没有在其他地方复用密码。开放后任何访客都能使用这两个身份操作商品、订单、消息与模拟钱包。管理员始终手动输入，不能加入公开配置。

在服务器服务环境中分别设置 `CM_PUBLIC_PILOT_BUYER` 和 `CM_PUBLIC_PILOT_SELLER`，仅使用已明确允许公开的两组测试口令。不要将具体值写进源码、命令历史或发布包。重启服务后，登录页会核对两组账号与当前密码，匹配才会显示并允许一键填入。共享账号不能在个人中心改密。只配一组、账号停用、校验失败或启用学校认证或邮箱注册时，不显示密码。

结束公开体验时移除这两个配置、重启服务，并在继续使用账号前更换已公开的口令。关闭展示无法收回已经公开的信息。

## 更新已安装的内测站

已安装内测账号时使用本节。先在包含本次改动的 Git 工作区打包，将默认内测包放到 ECS 的 `/root/CampusMarketPilot-next.zip`，保留原来的安装包。不要在原站执行 `git pull`。以下操作仅适用于独立内测模式，若已启用其他认证配置或切换了目录，预检会停止。

```bash
cd /opt/Campus_market
.venv/bin/python /root/CampusMarketPilot-next.zip check-update
```

预检核对实际运行目录、登录模式、上传目录、内测账号和商品清单，在候选版本上请求商品列表。预检不重启服务。见到 `UPDATE CHECK OK` 后，在允许短暂停服的时间执行下面的更新。

```bash
.venv/bin/python /root/CampusMarketPilot-next.zip update
```

更新会再次预检，把旧版保留在 `/opt/.cm-previous-随机名/site`，切换程序目录，重新启动，核对登录选项、商品列表以及首页和脚本的实际内容。记下输出的备份名。启动或检查失败时脚本会尝试回退并复查。看到 `PILOT READY` 后，另在公网检查首页、商品详情及 `/api/auth/options`，后者应为 `{"demo":false,"pilot":true}`。若只需回退本次代码，用实际备份名替换下面的示例。

```bash
.venv/bin/python /root/CampusMarketPilot-next.zip rollback --backup .cm-previous-abcd1234
```

回退也会保存切换前的版本，并输出新备份名。仅切换代码，保留当前账号、登录配置、数据库和图片。更新与回退均不执行建表、加索引、导入或停用账号操作。网站正常运行的超时订单处理仍会在启动时执行。若服务无法恢复，先检查 `systemctl status campus-market --no-pager`，保留旧版目录和错误信息，不要使用 `retire` 恢复代码。

## 首次安装前

- 现有服务使用 `/opt/Campus_market/.venv`、`/etc/campus-market.env`、`campus-market.service.d/https.conf`、本机 MySQL 8.4 和 Nginx。数据库应已完成 001 至 017。无需修改安全组和证书。
- 安装会向云端 `campus_market` 写入三名用户、三个零余额钱包、107 件标明“样例”的商品和对应图片引用。不会导入本地密码、邮箱、学号、模拟订单、流水、充值或评价。已有账号不被接管。存在同名账号或未完成订单时停止。
- 访客可浏览。内测期间暂停公开注册和其他账号登录。原有用户仍保留。两个测试账号只能相互交易，可互换买卖角色。开通统一认证前，内测站不显示校方登录按钮。请勿输入或分享学校密码。后续统一认证需先向中大申请 [统一认证服务](https://inc.sysu.edu.cn/service/SSO)。
- 没有预设余额。完成模拟交易会在云端项目库留下订单、评价、钱包流水和统计。请将这套数据用于课程，真正对外运营前需分开存放测试数据。

## 上传与检查

使用阿里云 Workbench 的文件管理，将完整 ZIP 上传至 `/root/CampusMarketPilot.zip`。在 root 终端逐条执行。先检查数据库、旧版本及样例素材。

```bash
cd /opt/Campus_market
.venv/bin/python /root/CampusMarketPilot.zip check
```

看到 CHECK OK 后，建议先备份，尤其是数据库里已有其他组员的数据时。此处输入云端 MySQL root 密码，密码不会回显。备份只保存在服务器，另行妥善保存。

```bash
(
set -e
umask 077
dst=$(mktemp /root/campus-before-course-XXXXXXXX.sql)
mysqldump --single-transaction --no-tablespaces --set-gtid-purged=OFF --routines --triggers --events --databases campus_market -u root -p > "$dst"
test -s "$dst"
echo "Backup OK: $dst"
)
```

## 安装和使用

```bash
cd /opt/Campus_market
.venv/bin/python /root/CampusMarketPilot.zip install
```

确认库名和现有数量后输入 INSTALL。在交互终端依次为 demo_admin、demo_seller、demo_buyer 设置各自独立的密码，每个输入两次，12 至 128 个字符。管理员密码只由组长保管。安装时服务短暂停止，看到 PILOT READY 后再打开站点。已经安装时再次运行不会灌入重复数据。出现报错时保留提示，切勿发送密钥、密码及数据库备份。

1. 用隐私窗口访问 `/api/auth/options`，应看到 `"pilot":true` 和 `"demo":false`。首页搜索“样例”。如果页面仍然显示旧登录入口，强制刷新一次。
2. 到 `/market/login.html` 用 demo_admin 登录。进入 `/trade/admin.html` 查看管理页面。在 `/trade/admin-recharge.html` 按安装时显示的 buyer 数字编号，给测试买家发放例如 100.00 模拟余额。编号由 MySQL 分配，不能猜测。
3. 用另一浏览器或隐私窗口登录 demo_buyer，选择买得起的样例下单。再登录 demo_seller，在卖出订单中标记交付，最后由买家确认收货并评价。钱包和订单状态应同步变化。请勿真实面交或转账。

## 部署和退出

云端运行副本位于 `/opt/campus-market-pilot`，和原站共用数据库、虚拟环境和上传目录。原始 Git 工作区与 Nginx 配置不被覆盖。原仓库中执行 git pull 不会自动更新内测副本。服务通过 `/etc/systemd/system/campus-market.service.d/zz-course.conf` 切换启动目录。账号和商品编号保存在 `/etc/campus-market/course-batch.json`，不含密码。安装包只读预检及重跑会校验记录。

退出前请先完成或取消所有测试中的待交付订单，并备份数据库。只有在确实需要结束本轮内测时，才执行以下命令并输入 RETIRE。

```bash
cd /opt/Campus_market
.venv/bin/python /root/CampusMarketPilot.zip retire
```

这会下架三个测试账号名下仍在售的商品，停用三个账号，恢复之前的服务和注册政策。不会删除订单、历史流水、统计、图片或测试账号，退出后本包不会重新激活它们。退出并不等于还原数据库备份。如需重新开放试用，请先核对当前状态和账号归属。
