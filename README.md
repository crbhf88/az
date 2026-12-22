# DroidDesk 安卓设备工作台

DroidDesk 是基于 reDroid、Laravel、Vue 和 Python 的安卓模拟器管理平台。支持多用户授权、多屏控制、设备独立代理及网页摄像头。首次部署请阅读[换机部署](#换机部署)。

登录后选择设备，在画面上点击、按住或拖动。工具栏可唤醒屏幕、操作音量、发送文本、打开 Play 商店和保存截图。右上角账号菜单可以修改密码和退出。

## 账号与目录

管理员登录后，进入「系统管理 → 用户管理」创建账号，设置角色和同时运行上限。进入「目录管理」新建一级目录，点击「分配用户」勾选可访问的普通用户。普通用户默认可同时运行 1 台，管理员受主机容量限制。停用账号会使其会话失效，已运行的设备可由管理员另行关闭。最近 150 条操作记录可在「操作日志」查看。密码和键盘内容不进入操作日志。

用户可以在获授权的目录中创建设备，同目录成员仅看到自己的设备。管理员可操作全部设备并在「编辑」中移动设备。移动时必须保证原所有者有目标目录权限。撤销授权前先移走该用户在目录中的设备，删除目录前先清空目录。设备的所有者、代理配置不会随目录变更。管理员代管他人设备时只能检测或轮换当前线路，代理绑定由设备所有者修改。

## 手机上的操作

手机默认打开单台设备。点左上角菜单或设备名打开设备抽屉，可以切换目录、搜索和添加设备。右上角进入多屏或全屏。横屏时导航键移至右侧。多屏支持单列、双列、筛选和批量操作，点预览画面返回单屏。

点安卓输入框后可直接用安卓键盘。要用手机本机输入法，点控制栏的键盘图标，支持中文、粘贴、回车和退格。更多工具里可以共享摄像头、切换镜头、打开 Gmail、截图、设置代理及管理设备。共享时更多工具旁会出现红点。

## 默认应用

两台已配置的主机在新设备首次开机时会后台安装 Gmail、Claude 和 ChatGPT。安装期间可以继续使用模拟器。每个应用有独立安装标记，单个应用安装失败不影响其余应用，用户卸载后不会在开机时强制重装。控制服务启动时也会处理已运行的设备。应用安装完成后，Launcher3 会在主屏空位添加图标，不移动其他图标或小组件。桌面已满时可以从应用列表打开。不会代用户登录。

安装包仅在各主机的 /opt/droiddesk/apps 下保存。Git 仓库不分发安装包，新服务器需单独配置这些文件。缺失的应用会跳过，已经安装的应用不会被覆盖。升级时需先验证官方签名和 Android 13 兼容性，再更新 agent/preinstall.py 内的摘要并重新部署控制服务。

### Gmail

Gmail 为可选的私有部署资源。仓库不包含 APK。此版使用 Google 签名的 Gmail 2026.12.07.1044564123.Release（版本号 66261326）通用单包，要求含 x86_64 原生库。使用有权安装的原版包，构建机需要 aapt、apksigner 和 sha256sum。在项目根目录运行以下命令。若分开发行，在构建机验证后通过 SSH 复制，接收端核对同一摘要再安装。

```bash
apk=/path/to/gmail.apk
./deploy/verify-gmail.sh "$apk" &&
sudo install -d -o root -g www -m 0750 /opt/droiddesk/apps &&
sudo install -o root -g www -m 0640 "$apk" /opt/droiddesk/apps/gmail.apk &&
sudo systemctl restart droiddesk
```

每次安装前都会核对固定的 SHA-256。卸载 Gmail 后可在「更多工具」中手动补装。

### Claude 和 ChatGPT

当前锁定 [Claude](https://play.google.com/store/apps/details?id=com.anthropic.claude) 1.261218.19 和 [ChatGPT](https://play.google.com/store/apps/details?id=com.openai.chatgpt) 1.2026.342。每个应用使用原始签名的主包、ARM64、中文和 xxhdpi 分包，适用于本项目支持 ARM64 转译的 Android 13 镜像。签名指纹可与 [Anthropic](https://claude.ai/.well-known/assetlinks.json) 和 [OpenAI](https://chatgpt.com/.well-known/assetlinks.json) 的 Android App Links 声明核对。

在构建机准备私有目录，分别在 claude/ 和 chatgpt/ 下放置 base.apk、config.arm64_v8a.apk、config.xxhdpi.apk、config.zh.apk。只重命名主包文件，不修改 APK 内容。在项目根目录验证每一个分包后再部署。下面的命令适用于构建机和部署机位于同一主机的情况，跨主机时请通过 SSH 安全传输已验证的这八个文件。

```bash
set -e
src=/path/to/private/apps
python3 -B deploy/verify-splits.py "$src"
for app in claude chatgpt; do
    dst="/opt/droiddesk/apps/$app"
    sudo install -d -o root -g www -m 0750 "$dst"
    sudo install -o root -g www -m 0640 "$src/$app"/{base,config.arm64_v8a,config.xxhdpi,config.zh}.apk "$dst/"
done
sudo systemctl restart droiddesk
```

安装程序逐个核对摘要并在同一个 Android 安装会话中提交该应用的全部分包。应用登录及服务可用性仍取决于设备兼容性、网络和应用提供商的要求。

## 多屏控制

打开「多屏控制」选择目录、状态及列数，管理员还可以按用户过滤。点击画面独立操作，键盘只发往当前输入焦点，点击右上角放大回到单屏。每页最多展示 4 台，服务端所有用户共用 4 路实时画面。选中设备走原尺寸画面，其他设备使用低帧率预览。切换焦点或离开页面会结束当前摄像头共享。

勾选设备后可批量启动、关机和重启。按选择顺序执行，逐项显示结果。已启动设备和启动中的设备都计入个人配额，容量不足时可先关闭空闲设备。主机默认最多运行 2 台，增加显示列数不会改变运行上限。

## 主机资源

管理员在「设备管理」的主机资源栏点击「调整主机上限」（手机先打开设备列表），或进入「系统管理 → 主机资源」。可输入 1–100 台或点击加减号，点击「保存设置」后立即生效，无需重启。普通用户的个人运行上限只能限制该用户，无法提高主机总上限。每台服务器单独保存设置，修改记录可在「操作日志」查看。

| 设置 | 默认值 | 生效时间 |
| --- | --- | --- |
| 同时运行上限 | 2 台 | 保存后限制所有账号的新开机操作，降低上限不会关闭正在运行的设备 |
| 开机所需可用内存 | 1100 MiB | 每次开机前检查系统 MemAvailable，不预留内存 |
| 单台 CPU 上限 | 3 核，最多为主机核数 | 新建容器或关机后再开机，直接重启不更新 |
| 单台内存上限 | 2400 MiB | 同上，按需占用，过低可能导致应用退出 |

每个账号最多保存 100 台设备。添加设备时可取消「创建后尝试开机」。个人配额已满、主机运行数已满或可用内存不足时，自动保存为关机状态，释放资源后需手动启动。首次开机和 Google 更新时内存消耗较高，增加运行台数时请观察主机负载。实时画面仍为所有用户共用 4 路。

## 直接打字

用鼠标点击画面里的安卓输入框，左上角出现「键盘已连接」后可以直接打字。支持电脑中文输入法选词、粘贴、Ctrl/Cmd+A、方向键、回车、退格、Delete 和 Tab。按 Esc 或点击画面以外的位置退出。单次粘贴最多 1024 个字符，也可通过工具栏「发送文本」输入多行内容。文字按输入顺序排队，慢速设备上请等文字显示后再切换设备。网页不接管其他表单的键盘。

普通英文走 Android 系统按键。首次输入中文、表情、百分号或多行文字时，控制服务会在该设备安装本项目签名的 DroidDesk 输入组件，可能需要数秒。组件无网络权限，不读取剪贴板，通过安卓输入法接口写入当前编辑框，完成后自动切回原输入法。组件留在该设备上供后续使用。自绘键盘、限制第三方输入法的安全控件可能不接受文字。不要在未启用 HTTPS 的站点输入敏感信息。

组件源代码位于 android/keyboard，部署使用 agent/keyboard.apk。修改源码后以普通用户运行 ./deploy/build-keyboard.sh，再执行 sudo ./deploy/install-agent.sh。构建使用 JDK、android-sdk-platform-23、dalvik-exchange、aapt、zip、apksigner 和 openssl。请妥善备份 ~/.local/share/droiddesk/keyboard.jks 及同目录的 keyboard.jks.pass，更新已安装的组件需要相同的签名。不要将密钥放入网站目录。

## 网页摄像头

通过受信任的 HTTPS 或服务器本机回环地址访问。为设备启用摄像头后，点击共享并允许浏览器使用摄像头，安卓应用即可读取画面。宝塔内网测试可运行 `sudo ./deploy/install-camera-web.sh <服务器IPv4地址>` 生成自签名证书并配置 Nginx，需先建立对应的 IP 站点。已有 HTTPS 的站点请直接使用现有证书。

项目包含 Android 13 x86_64 镜像所需的摄像头组件及源代码。通常无需重新编译。可选的 `deploy/build-camera.sh` 需要 Pillow、NDK r25c 和与目标镜像匹配的 Android 13 编译依赖。将 `CAMERA_SDK` 指向包含 `gen/aidl` 生成头文件、`hardware`、`cutils`、`system` 头文件及 `lib` 链接库的目录，使用 `ANDROID_NDK_HOME` 指定 NDK 路径。

## 本机维护

- 宝塔 Nginx 的站点根目录必须指向项目的 public 子目录。
- 站点使用 PHP 8.4、Laravel 12、Vue 3、MySQL 数据库 和本机 Redis。Redis 保存会话和锁。数据库凭据及应用密钥只在服务器 .env 中配置，不要提交。管理员账号和密码由安装者设置。通过下面的交互命令创建账号或重设已有账号的密码。
- 设备以用户为单位隔离，重命名不影响运行。关机后才可调整分辨率。各设备有独立的 Docker 数据卷 gg-<UUID>-data 。删除会清空整个卷，包括登录状态与应用数据。关机、重启和调整分辨率保留数据。宿主机重启后可在网页手动开机。
- Python 服务由 systemd 管理，通过本地 Unix socket 供 Laravel 和 Nginx 使用。Docker 网络 droiddesk 禁止容器间直接通信，无主机 ADB 端口映射。画面由 Android screencap 采集，经 JPEG 编码后按帧推送。网页退出或切换后台会中断传输。连接定期重新鉴权。画面无音频，帧率随主机负载变化。
- 更新旧部署时请同步 agent/desk.py 和 deploy/droiddesk.service 到 /opt/droiddesk/desk.py 和 /etc/systemd/system/droiddesk.service，执行 `sudo systemctl daemon-reload && sudo systemctl restart droiddesk`。控制服务通过 systemd StateDirectory 持久保存 /var/lib/droiddesk-resources/limits.json。首次保存前使用服务环境变量 MAX_RUNNING 和默认资源设置，保存后以配置文件为准。

```bash
cd /path/to/az
php -d disable_functions= artisan desk:user admin --admin
php -d disable_functions= artisan migrate:status
sudo systemctl status droiddesk
sudo journalctl -u droiddesk -n 50
sudo docker ps -a --filter label=io.droiddesk.managed=1
python3 -B -m unittest discover -s tests
php -d disable_functions= tests/accounts.php
php -d disable_functions= tests/network.php
```

以下命令分别用于更新前端、PHP 依赖、数据库结构和 Python 服务。PHP 的 CLI 参数只作用于当前命令。修改 Python 源码后需重新安装服务副本。

```bash
./deploy/build-web.sh
composer install --no-dev
php -d disable_functions= artisan migrate --force
sudo ./deploy/install-agent.sh
```

## 换机部署

1. 准备 Linux x86_64、带 binderfs 的 binder_linux、Docker、Python 3.11+ 和 Pillow、PHP 8.4 FPM（含 fileinfo、pdo_mysql、redis、curl、mbstring）、Composer 2、Node 22.12+、npm、Redis 和 MySQL。此部署脚本使用宝塔的 www 组。Web 进程不应加入 docker 组。
2. 预先准备空 MySQL 库和有建表权限的专用账号。准备 Redis、/dev/net/tun 和支持 nftables 的内核。按下列步骤安装依赖及系统服务。在新服务器上先不要创建项目根目录的 .env 文件。单独部署的 Web 账号不需要 Docker 或 sudo 权限。
3. 将站点根目录指向 `public`，在服务器本地生成 30 分钟有效的一次性安装口令。首次访问首页会进入 `/install`。向导支持 HTTP 和 HTTPS，可通过 `http://服务器IP:端口/install` 或 `https://域名/install` 检查环境、配置数据库和 Redis、创建管理员及首个目录。若口令失效，可在安装完成前重新运行口令命令。

HTTP 会明文传输安装口令和密码，仅建议在可信内网使用。公网安装请使用 HTTPS。若宝塔或 Nginx 已启用强制 HTTPS，访问 HTTP 地址仍会跳转。安装完成后，两种协议的安装入口都会关闭。

```bash
mkdir -p storage/framework/{cache/data,sessions,views} storage/logs storage/app bootstrap/cache
composer install --no-dev
npm ci && npm run build
sudo chown -R www:www storage bootstrap/cache
sudo ./deploy/build-image.sh
sudo ./deploy/build-gateway.sh
sudo ./deploy/install-agent.sh
sudo -u www php deploy/prepare-install.php

# 安装页面显示完成后，启用代理监控及队列
sudo ./deploy/install-network.sh
```

若刚生成口令就提示找不到或无法读取，请确认终端所在的项目目录与浏览器访问的站点一致。旧版脚本用 root 生成的口令可能只有 root 能读取。在使用 `www` 的宝塔服务器上，更新代码后用 root 执行一次 `php deploy/prepare-install.php`，脚本会修复旧安装目录权限，切换到 `www` 写入新口令。每次重新生成都会使旧口令失效。不要删除安装锁或将目录权限改为 777。

向导生成的 .env 和安装锁保存在 storage/app/desk-install，只有网站运行用户能读取。备份该目录及数据库，避免丢失 APP_KEY。向导不会覆盖非空数据库，建表中断后使用新的空库重试。已配置根目录 .env 的旧站点继续读取原文件。升级时备份数据库、原配置和代码，运行迁移和服务更新命令即可。已有 admin 账号自动升级为管理员，已有设备保留所有者并移入默认目录。旧站使用其他账号名时，可用 php artisan desk:user 账号名 --admin 设置管理员并重置其密码。不要在已安装站点重新生成 APP_KEY。

Nginx 站点保留 PHP-FPM 的映射，设置站点根目录为 public，并把 deploy/stream.conf 放在宝塔对应站点的 extension 目录内。下列指令需位于 server 作用域，避免重复定义 location。

```nginx
fastcgi_intercept_errors off;
location / { try_files $uri $uri/ /index.php?$query_string; }
```

## 管理接口和测试

在安装了 Playwright 和 Chromium 的构建机上，完成前端构建后可运行 `node tests/mobile.cjs`。脚本使用本地模拟数据测试触控、手机输入、设备切换、Gmail 快捷入口、多屏及横竖屏布局，无需连接实际设备。

在已安装 Composer 依赖且没有配置站点的源码副本中，可使用临时应用密钥运行测试。PHP 测试需要 pdo_sqlite，Python 测试需要 Pillow。

```bash
export APP_KEY="base64:$(openssl rand -base64 32)"
php -d disable_functions= tests/accounts.php
php -d disable_functions= tests/network.php
python3 -B -m unittest discover -s tests
unset APP_KEY
```

同源请求使用 JSON，携带会话 Cookie 和 Accept: application/json。先 GET /api/session，随后把返回的 csrf 放入 X-CSRF-TOKEN 请求头。登录、改密、退出后使用新返回的 csrf。所有设备接口都校验登录和设备归属。

| 方法和路径 | 用途 |
| --- | --- |
| GET /api/directories | 当前账号可以访问的一级目录 |
| GET、POST /api/admin/users | 用户列表及新建用户 |
| PATCH /api/admin/users/{id} | 修改 role、enabled、max_running 或重置 password |
| GET、POST /api/admin/directories | 目录及授权成员、新建目录 |
| PATCH、DELETE /api/admin/directories/{id} | 重命名或删除空目录 |
| PUT /api/admin/directories/{id}/users | members 为授权账号 ID 数组 |
| GET、PUT /api/admin/resources | 读取主机资源，保存时提交整数 max_running、cpus、memory_mib、min_available_mib |
| GET /api/admin/logs | 最近 150 条操作日志 |
| POST /api/devices/batch | action 取 start、stop 或 restart，ids 为设备 UUID 数组，results 按设备返回结果 |
| POST /api/login | name、password 登录 |
| GET /api/devices | 设备状态、Google 服务、可用内存和 gmail 状态（installed / installing / missing / unavailable / failed / disabled / unknown） |
| POST /api/devices/{id}/gmail/install | 异步安装或补装 Gmail，返回 HTTP 202，轮询设备列表查看结果 |
| POST /api/devices/{id}/gmail/open | 打开当前设备中的 Gmail |
| POST /api/devices | name、directory_id、resolution，auto_start 默认 true，返回 started 和 reason。分辨率可选 540x960、720x1280、1080x1920 |
| PATCH /api/devices/{id} | 同时提交 name、resolution，管理员可附带 directory_id 移动设备 |
| POST /api/devices/{id}/start 或 stop 或 restart | 对指定设备执行开机、关机或重启 |
| POST /api/devices/{id}/input | key 为 tap 时提交 x、y，swipe 另传 endX、endY、duration 毫秒。也支持 home、back、recent、store 等快捷键 |
| GET /api/devices/{id}/stream | 重复读取 4 字节大端长度和对应长度的 JPEG，连接结束后重新请求 |
| DELETE /api/devices/{id} | 永久删除设备和对应数据卷 |
| POST /api/logout | 注销会话 |

使用专用测试账号执行以下集成测试，需有一个空闲运行名额。测试会创建并清理一台临时设备。

```bash
DESK_URL=https://desk.example.com DESK_USER=test python3 tests/lifecycle.py
```

## 使用边界

当前 HTTP 站点限可信内网。输入敏感账号前请配置受信任的 HTTPS 证书，更新 APP_URL 和 SESSION_SECURE_COOKIE=true。reDroid 容器使用 privileged 模式，仅允许可信管理员运行可信软件。不要公开 Docker socket、控制服务或 ADB。Web 显示 Google 服务已启用表示检测到启用的 GMS、GSF、Play 商店三个包。Google 账号登录、设备认证和具体应用兼容性需分别验证。

参考 [reDroid 部署文档](https://github.com/remote-android/redroid-doc) 和 [MindTheGapps Android 13 x86_64 发布页](https://github.com/MindTheGapps/13.0.0-x86_64/releases)。

## 代理管理

从左侧「代理管理」添加线路，选择「测试」查看最近一次检测的出口和延迟。回到「我的设备」点击画面上方的「绑定代理」，也可在添加、编辑设备时选择出口。首次绑定和明确解绑会重建正在运行的容器并保留数据卷。已隔离设备在不同代理之间切换时不重启 Android，但原有 TCP 连接会中断。解绑会恢复直连。既有设备默认直连。

| 接入类型 | 配置方法 |
| --- | --- |
| 固定线路 | 填写 HTTP CONNECT 或 SOCKS5、公网 IPv4 或域名、端口以及可选的账号密码 |
| 动态网关 | 填写服务商给出的网关。可在账号和密码中使用 {session} 和 {device}，实际会话参数以服务商为准 |
| API 提取 | 输入 HTTP(S) URL，GET 查询参数直接写到 URL，POST 正文按服务商要求填写，请求头为 JSON 对象。优先用 HTTPS。 |
| 代理池 | 按使用顺序勾选已有线路。间隔填 0 表示保持当前线路，正整数表示轮换分钟数 |

在「代理管理 → 批量导入」中选择默认协议，直接粘贴多行或点击「从剪贴板粘贴」。每行一条，忽略空行，每批最多 200 条。默认自动识别，支持混合以下格式。

```text
hostname:port:username:password
socks5://username:password@host:port
username:password@hostname:port
hostname:port@username:password
```

也支持 `host:port` 和 `http://username:password@host:port`。带协议的地址优先使用自身协议，URL 中的特殊字符应进行百分号编码。遇到账号和地址难以区分的情况，单独选择对应格式导入。任一行出错都会提示行号并撤销整批写入。浏览器不允许读取剪贴板时，可在文本框里直接粘贴。

API 提取自动取文本首行，或读取 JSON 对象、数组、data/list 等常见结构中的第一条代理，支持 host 或 ip 搭配 port，以及字符串形式的 host:port。示例响应为 `{"data":[{"ip":"proxy.example.com","port":1080,"ttl":300}]}`，对应字段映射为 `{"host":"data.0.ip","port":"data.0.port","ttl":"data.0.ttl"}`。可映射 username、password 和 expires（Unix 秒级时间戳）。无有效期时用默认 TTL。请求 URL、请求头值、正文可以用 {session} 和 {device}。提取测试会消耗一次服务商请求，测试出口和设备实际使用的出口可能不同。

使用 1024proxy 白名单 API 时，请先将部署本站的服务器公网出口 IPv4 添加到服务商白名单。浏览器、模拟器和服务器可能使用不同的出口。选择「添加代理 → API 提取」，粘贴完整链接，使用 GET，建议每次取 1 条。time=10 表示 10 分钟，可点「将有效期设为 600 秒」。白名单模式通常不填代理账号密码，账密模式请单独配置动态网关。收到 “not added to whitelist” 时，先按页面提示添加服务商看到的服务器出口，再点「提取测试」。

- 服务商 API 限制公网 IPv4 和端口 80、443、8080、8443，不跟随跳转。检测先用 api.ipify.org，若站点不可用则通过同一代理尝试 checkip.amazonaws.com，网关使用经代理的 Cloudflare DoH。宿主机遇到本地 198.18.0.0/15 映射时用 Google DoH 查询代理或服务商的公网地址。
- 已绑定设备只接入自己的网络空间，不连接宿主机直连网桥。独立网关通过 veth、nftables、sing-box TUN 转发。IPv6 外网和 HTTP 不支持的 UDP 被阻断。SOCKS5 可按需勾选 UDP，需上游接受 UDP ASSOCIATE 且中继与代理同 IP。握手成功不能保证具体游戏或语音服务可用。
- 代理列表会显示最近一次失败原因。TCP 已连接但未收到 SOCKS5 握手响应时，先向服务商确认该端口是否提供标准 SOCKS5、线路是否在有效期内、是否限制服务器来源 IP。只有完成握手后才能验证账号密码。
- 后台约每 60 秒检测一次。连续三次失败会尝试下一条线路，单线路会重新申请或连接。动态租约通常提前 60 秒续取，短租约提前一半时间。租约到期网关自行阻断。过短的租约可能在网络延迟或队列繁忙时出现断网，建议至少 120 秒。出口 IP 会随服务商策略变化，平台无法强制固定或保证每次不同。
- 设备栏显示上次检测结果。「检测出口」从设备网络空间验证出口，异常时会触发恢复逻辑。「切换线路」会尝试下一条池成员，单独绑定时重新建立会话。代理故障和应用断网不会影响 Docker 画面及控制通道。
- 密码、动态 API 配置和当前租约由 Laravel APP_KEY 加密保存。务必备份 APP_KEY。编辑时空白的账号密码沿用旧值。API 地址留空保留整套旧提取配置，重新输入地址时一并填写请求头、正文和字段映射。日志仅显示结果。当前 HTTP 站点没有传输加密，请在可信网络中配置 HTTPS 后再提交真实凭据。

### 部署和测试

下面的命令适用于当前 amd64 宝塔主机。换机还需要 curl、Docker、Redis、可用的 /dev/net/tun 和 nftables 内核支持。网关构建脚本校验 sing-box 1.14.9 的下载摘要。应用变更后重启常驻监控和队列服务，Python 网络模块需重新安装副本。

```bash
php -d disable_functions= artisan migrate --force
sudo ./deploy/build-gateway.sh
sudo ./deploy/install-network.sh
./deploy/build-web.sh
sudo systemctl status droiddesk droiddesk-monitor droiddesk-worker
sudo journalctl -u droiddesk-worker -u droiddesk-monitor -n 40
python3 -B -m unittest discover -s tests
php -d disable_functions= tests/accounts.php
php -d disable_functions= tests/network.php
```

安装脚本创建两个常驻服务。monitor 定期扫描到期的绑定并将设备 ID 发到 Redis 队列 droiddesk-net，worker 负责健康检测、续期和轮换。每台运行中的代理设备会额外使用一个轻量网络容器和一个网关容器。不要单独清理仍在使用的网络容器。停机时自动清理，重新开机时重建。

| 接口 | 用途 |
| --- | --- |
| GET /api/proxies | 当前账号的线路、代理池和最近 100 条事件 |
| POST /api/proxies | 创建线路，kind 选 static、gateway 或 api |
| PATCH 或 DELETE /api/proxies/{id} | 编辑或删除线路 |
| POST /api/proxies/import | 批量导入，参数为 lines、默认 protocol 和可选的 format（auto、colon、url、auth_first、host_first） |
| POST /api/proxies/{id}/test | 检测代理，API 类型会实际提取 |
| POST /api/proxy-providers/{id}/fetch | 重新提取并验证，不回传认证信息 |
| POST /api/proxy-pools | 创建代理池，提交 name、members、interval_minutes |
| PATCH 或 DELETE /api/proxy-pools/{id} | 修改或删除代理池 |
| PUT /api/devices/{id}/proxy | route 为 proxy:1 或 pool:1，明确提交空字符串解除绑定。新建设备也可携带 route |
| GET /api/devices/{id}/network | 读取最近网络状态 |
| POST /api/devices/{id}/network/test | 立即检测当前出口 |
| POST /api/devices/{id}/proxy/rotate | 手动切换 |
