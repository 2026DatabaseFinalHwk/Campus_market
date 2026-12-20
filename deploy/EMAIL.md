# 中大校园二手集市 · 校园邮箱注册

适用服务器为 Ubuntu 22.04，已部署 `975b58c` 和 HTTPS，数据库完成 001 到 017。保留旧数据库、上传目录和原有网站代码。支持已有内测账号的站点，也支持未安装内测包的普通站点。不会创建管理员、导入样例、修改表结构或更改 Nginx。

## 1. 准备发件邮箱

- 学生使用完整的 `@mail2.sysu.edu.cn` 邮箱收信。中山大学对学生邮箱的说明见 [网络与信息中心](https://inc.sysu.edu.cn/article/537)。离校后邮箱可能有过渡期，验证只确认邮箱使用权。项目未接入校方统一认证。
- 使用集市专用的发件邮箱，收件人可以看到这个地址。可在 QQ 邮箱网页版的设置中找到 POP3/IMAP/SMTP 服务，按页面提示启用 SMTP 并生成客户端授权码。不要将邮箱密码、NetID 密码、授权码或验证码发给任何人。不要把真实凭据放入项目目录、截图、聊天或 GitHub。
- 安装程序可自动匹配 QQ、163 和 126 邮箱的 SMTP 主机及 465 端口。其他服务商按提示输入主机名、端口和登录名，支持 465 隐式 TLS 和 587 STARTTLS。无需开放任何新的入站端口。服务端登录成功不保证收件箱一定收到邮件，请完成最后的实际注册测试。
- 站点启用了邮箱验证后，学生邮箱与账号一一绑定。数据库保存校验过的地址与时间。应限制数据库和备份的访问，并按课程需要管理保留期。

## 2. 上传与安装

在阿里云 Workbench 打开文件管理，右键左侧 `root` 文件夹，上传 `CampusMarketMail.zip` 到 `/root`，不用解压。原有内测包不要重新安装或退出。在 Ubuntu 的 root 终端运行以下命令。

```bash
cd /opt/Campus_market
.venv/bin/python /root/CampusMarketMail.zip check
```

确认显示正确站点类型（已安装内测的站点应显示“检测到内测站”）和 `CHECK OK`。此命令不修改数据库或发信。若实际与预期不符，请先核对原有服务。升级前建议确保已有可恢复的数据库备份。

```bash
.venv/bin/python /root/CampusMarketMail.zip install
```

输入 `INSTALL`，再根据提示输入完整的发件地址和 SMTP 授权码。授权码在终端输入时隐藏。若 SMTP 连接失败，不会切换服务。成功后短暂重启集市并检查接口，看到 `EMAIL READY` 再开始注册。升级脚本不会主动发送测试邮件。

## 3. 上线验证

1. 打开 [登录页](https://sysumarket.duckdns.org/market/login.html)，如页面仍是旧版，用 Ctrl+F5 刷新。可先在隐私窗口操作，以保留管理员会话。
2. 点击“没有账号？立即注册”，设置单独的集市用户名、昵称和集市密码，输入学生邮箱，点击“发送验证码”。请在原浏览器和原域名提交验证码。验证成功会自动登录，并由数据库触发器创建零余额钱包。已有普通账号可登录后从个人中心补验。
3. 检查个人中心显示“校园邮箱已验证”。退出后用集市用户名和密码登录，验证是否能发布商品。新账号需要管理员发放模拟余额后才能购买有价商品。测试买家和卖家仍可使用原密码。测试账号不绑定校园邮箱，不标记为已认证。管理员只负责管理。
4. 收不到邮件时，检查垃圾箱、发件邮箱的退信记录和服务商额度。若登录或投递失败，可重新生成授权码并再次执行 install 更新发信配置。不会重建用户或重复导入商品。请勿公开真实邮箱、凭据或日志全文。

## 4. 运行和回退

- 邮箱服务沿用原站 `campus-market.service`、虚拟环境、数据库及上传路径。新增独立目录 `/opt/campus-market-mail-v1` 和 systemd 覆盖配置 `zzz-campus-mail.conf`。授权码存放在 root 专用的 `/etc/campus-market/campus-smtp.json`（权限 0600），由 systemd LoadCredential 提供给服务。该文件没有额外加密，备份时也须保护。Git 工作区更新不会自动替换运行目录。
- 同一邮箱 60 秒内只能发一次，验证码 5 分钟有效，最多输错 5 次，重发即作废旧码。每小时每邮箱最多 5 次、每来源 IP 最多 20 次、全站最多 60 次，24 小时全站最多 200 次。限额含失败的投递尝试。每组验证码只用于对应的浏览器与操作，服务重启会清空未使用验证码及限额计数。该设计适用于当前单进程 Waitress，扩展到多进程或多机前需要共享状态。
- 如需回退，先处理未完成的订单和争议，在 Workbench 中运行以下命令并输入 `ROLLBACK`。回退保留数据库内容，恢复先前网站的登录策略，原内测模式将只允许三个测试账号登录。必要时到发件服务商撤销旧授权码。

```bash
cd /opt/Campus_market
.venv/bin/python /root/CampusMarketMail.zip rollback
```

## 5. 本地开发

离线验证可运行 `python -m unittest discover -s tests -p test_student_mail.py`。集成测试 `tests/email_flow.py` 只应在全新独立 MySQL 实例上运行。打包可在仓库根目录执行 `python deploy/pack_course.py --email ../output/CampusMarketMail.zip`。

开发机如果确需真实投递，可在仓库外创建仅本人可读的 JSON 配置文件，键为 host、port（整数）、sender、password（授权码），可选 username。设置 `CM_EMAIL_REGISTRATION=1` 与 `CM_SMTP_FILE` 指向该文件，再启动 `python -m backend`。不要同时使用 `--demo` 或 `--enrich`。校内测试使用独立账号和数据。
