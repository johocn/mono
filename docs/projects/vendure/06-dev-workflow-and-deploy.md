# 06 开发流程、环境变量与发布

## 1. 本地环境要求

| 项 | 要求 |
|---|---|
| Node.js | 后端 `^20.19.0 \|\| >=22.12.0`（`vendure/package.json` engines）；前端与后台建议同为 Node 20/22 |
| 包管理器 | 后端根目录 `packageManager: pnpm@11.9.0`；前端/后台有 `package-lock.json`，仓库内命令统一写 `npm run ...` |
| 数据库 | 本地默认 MariaDB；建议用 PostgreSQL 贴近生产 |
| 其他 | 可选 Redis（库存插件）、MeiliSearch（搜索）、腾讯地图 key（后台地图） |

## 2. 首次启动

### 2.1 后端

```powershell
cd d:\zhao\vendure
pnpm install

# 1) 准备环境变量
Copy-Item packages\dev-server\.env.example packages\dev-server\.env
# 编辑 .env：至少填 DB_* 和 COOKIE_SECRET（≥32 字符，可用 openssl rand -base64 32）

# 2) 启动（server + worker）
pnpm --filter @vendure/dev-server dev

# 或只起 server
cd packages\dev-server
npm run dev:server
```

验证：

- `http://localhost:3000/shop-api` 返回 GraphQL 错误信封（说明服务已起）
- `http://localhost:3000/admin-api` 开发模式可打开 Playground
- `http://localhost:3000/admin` 官方 Admin UI（需先构建 admin-ui bundle）
- `http://localhost:3000/dashboard` 官方 Dashboard

可选数据：

```powershell
cd packages\dev-server
npm run populate          # 官方示例
npm run populate:china    # 中国本地化
```

### 2.2 C 端

```powershell
cd d:\zhao\vshop
npm install
npm run dev:h5
```

- 打开 `http://localhost:5180`
- `/shop-api` 由 Vite 代理到 `VITE_API_PROXY` 或 `VITE_API_URL`
- 本地联调多后端时，可在 `.env.local` 设 `VITE_API_URL=http://localhost:5180` + `VITE_API_PROXY=http://localhost:3000`

### 2.3 运营后台

```powershell
cd d:\zhao\vshop\web-admin
npm install
npm run dev:h5
```

- 打开 `http://localhost:5280`
- `/admin-api` 代理到 `VITE_API_URL`（默认 `http://localhost:3000`）

## 3. 环境变量速查

### 3.1 后端（`packages/dev-server/.env`）

| 分类 | 变量 |
|---|---|
| 数据库 | `DB`（postgres/mysql/sqlite/sqljs）、`DB_HOST`、`DB_PORT`、`DB_USERNAME`、`DB_PASSWORD`、`DB_NAME`、`DB_SCHEMA`、`DB_SYNC`（`0`=关闭自动同步） |
| 服务 | `API_PORT`、`COOKIE_SECRET`（必填）、`CSRF_ALLOWED_ORIGINS`（`trustProxy` 在代码中固定为 1，非环境变量） |
| 运行模式 | `NODE_ENV`、`IS_PROD`、`IS_INSTRUMENTED`、`RUN_JOB_QUEUE`、`SQL_LOG`、`GRAPHQL_MAX_DEPTH`、`DASHBOARD_VITE_PORT` |
| 调试旁路 | `DEV_BYPASS_SMS`、`DEV_BYPASS_WECHAT`、`DEV_BYPASS_WECHATPAY`、`DEV_BYPASS_ALIPAY`、`DEV_BYPASS_DOUYIN`、`SSO_MOCK` |
| 登录/短信 | `SMS_ACCESS_KEY_ID`、`SMS_ACCESS_KEY_SECRET`、`SMS_SIGN_NAME`、`SMS_TEMPLATE_CODE`、`PHONE_AUTH_REDIS_URL` |
| 微信/抖音 | `WECHAT_AUTH_APP_ID`、`WECHAT_AUTH_APP_SECRET`、`WECHAT_AUTH_MINI_APP_ID`、`WECHAT_AUTH_MINI_APP_SECRET`、`WECHAT_MESSAGE_TOKEN`、`WECHAT_MESSAGE_AES_KEY`、`DOUYIN_AUTH_APP_ID`、`DOUYIN_AUTH_APP_SECRET` |
| 支付 | `ALIPAY_NOTIFY_URL`、`ALIPAY_PUBLIC_KEY`、`ALIPAY_SELLER_ID`、`WECHATPAY_NOTIFY_URL`、`WECHATPAY_EXTRA_HANDLER_CODES`、`WECHATPAY_CALLBACK_METHOD_MAP` |
| 存储/搜索 | `OSS_REGION`、`OSS_ACCESS_KEY_ID`、`OSS_ACCESS_KEY_SECRET`、`OSS_BUCKET`、`MEILI_HOST`、`MEILI_ADMIN_KEY`、`ZHAO_SEARCH_REINDEX_URL`、`ZHAO_SEARCH_SHARED_SECRET` |
| 跨境 | `ONE_BRIDGE_CHANNEL_TOKEN` |
| 校园 | `CAMPUS_DEDUPE_DRIVER`（memory/db/redis）、`CAMPUS_INSTANCE_COUNT`、`CAMPUS_NOTIFY_FALLBACK_ALERT`、`JIANGHU_STRAPI_URL`、`JIANGHU_STRAPI_TOKEN` |
| 配送商 | `DADA_APP_KEY`、`DADA_APP_SECRET`、`DADA_SHOP_NO`、`DADA_SOURCE_ID`、`DADA_ENV`、`DADA_CALLBACK_URL`、`MEITUAN_APP_KEY`、`MEITUAN_APP_SECRET`、`MEITUAN_SHOP_ID`、`MEITUAN_SIGN_MODE`、`MEITUAN_BASE_URL`、`MEITUAN_CALLBACK_URL`、`MEITUAN_COURIER_PHONE` |
| 物流/其他 | `KUAIDI100_CUSTOMER`、`KUAIDI100_KEY`、`REDIS_URL`、`AUTH_SECRET`、`DEFAULT_PUBLIC_DOMAIN`、`ZHAO_SSO_BASE_URL`、`GAME_ECO_URL`、`GAME_ECO_SECRET`、`LIVE_PUSH_DOMAIN`、`LIVE_PLAY_DOMAIN`、`LIVE_COMMISSION_RATE`、`LIVE_WS_URL`、`LIVE_WS_SECRET` |
| 微信助手 | `PUBLIC_STOREFRONT_URL`、`PUBLIC_ASSET_URL`、`PUBLIC_PRODUCT_URL_TEMPLATE`、`PUBLIC_LOGIN_URL_TEMPLATE`、`PUBLIC_PAY_URL_TEMPLATE`、`WECHAT_ASSISTANT_OUTBOUND_MODE` |

规律：**第三方凭据缺失时相关插件通常降级不注册**（如 OSS、支付宝、配送商），而不是启动崩溃；但 `COOKIE_SECRET` 缺失会直接拒绝启动。

### 3.2 C 端（`vshop/.env*`）

| 变量 | 说明 |
|---|---|
| `VITE_API_URL` | API origin，拼 `/shop-api` |
| `VITE_API_PROXY` | 仅开发代理目标 |
| `VITE_APP_TITLE` | 站点标题 |
| `VITE_IMAGE_CDN_PREFIX` / `VITE_IMAGE_CDN_PARAMS` | 图片 CDN 前缀与参数模板 |
| `VITE_WECHAT_APP_ID` | 微信相关 |
| `VITE_CAMPUS_TELEMETRY_ENABLED` | 校园埋点开关 |
| `VITE_QQMAP_KEY` | 腾讯地图 key（后台用，构建期注入） |

### 3.3 后台（`web-admin/.env*`）

| 变量 | 说明 |
|---|---|
| `VITE_API_URL` | `/admin-api` 的 origin；留空走同源 |
| `VITE_CAMPUS_TELEMETRY_ENABLED` | 埋点开关（生产 `true`，开发 `false`） |
| `VITE_QQMAP_KEY` | 腾讯地图 key |

## 4. 构建

### 4.1 后端（本地构建，服务器不构建）

```powershell
cd d:\zhao\vendure
# 以管理员/普通 PowerShell 直接执行
.\build-prod.ps1
```

脚本流程：

1. 构建 `common`、`core`、`admin-ui-plugin`、`asset-server-plugin`、`email-plugin`
2. 逐包构建 `$bizPkgs` 中的业务插件
3. `packages/dev-server`：`tsc -p tsconfig.prod.json` → `dist/`
4. `packages/dev-server`：`vite build`（Dashboard），注入 `VITE_ADMIN_API_HOST=auto`、`VITE_ADMIN_API_PORT=auto`、`IS_PROD=true`

注意：

- 新增插件必须加入 `build-prod.ps1` 的 `$bizPkgs`，否则生产缺 `lib/`。
- 构建 Dashboard 前建议删除 `packages/dev-server/dist`，Vite 不清理旧 hash 文件；本机若有 5173 端口的旧 dev server，`DashboardPlugin` 会代理过去而不是用静态文件。
- 官方 Admin UI 若未构建：`cd packages/admin-ui; npm run build:app`。

### 4.2 C 端

```powershell
cd d:\zhao\vshop
npm run build:h5:lindabang     # www.lindabang.cn
npm run build:h5               # e.joho.cn
npm run build:mp-weixin        # 小程序
```

### 4.3 后台

```powershell
cd d:\zhao\vshop\web-admin
npm run build:h5
```

## 5. 发布流程

### 5.1 后端

```bash
# 服务器
cd /www/apps/vendure
git pull --ff-only
pm2 restart vendure
pm2 logs vendure --lines 100
```

或按现有习惯：本地构建后上传产物到 `/www/apps/vendure`，再 `pm2 restart vendure`。

发布后检查：

1. `curl -s https://<host>/shop-api -H 'Content-Type: application/json' -d '{"query":"{ __typename }"}'`
2. 后台登录 + 选店 + 打开工作台
3. 关键定时任务是否在跑（`pm2 logs` 搜 scheduled/job）
4. 支付回调域名与 `WECHATPAY_CALLBACK_METHOD_MAP` / `ALIPAY_NOTIFY_URL` 是否匹配

### 5.2 C 端

1. `npm run build:h5:lindabang`（或对应站点命令）
2. 校验产物域名（命令内置；也可单独 `npm run verify:h5:lindabang`）
3. 上传 `dist/build/h5` 到站点静态目录
4. 强刷/清 CDN，检查首页、店铺页、下单、支付

### 5.3 后台

1. `npm run build:h5`
2. 上传到 `/guanli/` 对应静态目录（`node scripts/deploy.mjs` 已内置：原子切换 + 失败回滚 + 旧 assets 保留 7 天）
3. 检查登录、选店、订单列表、装修保存

### 5.4 发布治理：旧 hash 资源与版本提示

- **旧 assets 保留 7 天**：`waimai/scripts/deploy-h5.mjs` 与 `vshop/web-admin/scripts/deploy.mjs` 在切换新产物后，会把上一版 `assets` 中 7 天内更新过的文件合并进来。原因：微信/Safari 会缓存 `index.html`，用户在旧页面上点路由会 `import` 旧 chunk，直接删掉就是整页 `Failed to fetch dynamically imported module`。
- **版本提示刷新**：waimai 部署时写入 `/waimai/version.json`（本次部署时间戳）；`src/utils/app-version.ts` 在 H5 `App.vue onShow` 比对本地缓存版本，发现变更弹窗提示刷新（首次访问只记录不打扰）。
- 发布后自检：`curl -s <站点>/waimai/version.json`、首页 200、入口 JS 200；后台再确认 `/guanli/` 首页 base 仍是 `/guanli/`。

## 6. Nginx 反代要点

参考配置：`d:\zhao\e-joho-remote.conf`

| 路径 | 目标 |
|---|---|
| `/shop-api` | `http://127.0.0.1:3020/shop-api` |
| `/admin-api` | `http://127.0.0.1:3020/admin-api` |
| `/assets` | `http://127.0.0.1:3020/assets` |
| `/admin` | Vendure Admin UI |
| `/dashboard` | Vendure Dashboard |
| `/guanli/` | web-admin 静态产物（hash 路由，需 `try_files` 回 index.html） |
| `/` | C 端静态产物 |

必须保留/正确设置：

- `proxy_set_header Host $host;`
- `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`
- `proxy_set_header X-Forwarded-Proto $scheme;`（Vendure `trustProxy=1` 依赖它）
- `X-Forwarded-Host` 用 `$host`，不要用 `$server_name`（支付回调 URL 依赖）

## 7. 排障速查

| 现象 | 优先检查 |
|---|---|
| 启动即退出：`COOKIE_SECRET 缺失或长度不足` | 在 `.env` 设置 ≥32 字符的 `COOKIE_SECRET` |
| 启动报列不存在 / `tables can have at most 1600 columns` | 生产用 `DB_SYNC=0`；先补迁移/手工补列；本地可临时 `DB_SYNC=1` |
| 所有租户都看到默认渠道商品 | 请求头 `vendure-token` 为空；检查 C 端租户闸门与域名解析 |
| C 端接口全部指向旧站/跨域 | 用错构建模式；lindabang 必须 `build:h5:lindabang` |
| 后台刷新 404 | H5 base 必须是 `/guanli/` + hash 路由；Nginx `try_files` |
| 登录 5 次后被拒 | `loginRateLimit`：IP+账号 5 次失败/15 分钟 |
| 写请求返回 `CSRF_BLOCKED` | 把页面 origin 加进 `CSRF_ALLOWED_ORIGINS` |
| 定时任务不执行 | 生产单进程必须 `schedulerOptions.runTasksInWorkerOnly=false`（已配置）；JobQueue 需 `RUN_JOB_QUEUE=1` |
| GraphQL 报查询过深/过于复杂 | `GRAPHQL_MAX_DEPTH`（默认 12）；生产 Harden 复杂度上限 9500 |
| 微信支付回调验签失败 | 确认 `rawBody: true`、Nginx 未改写 body、回调域名映射正确 |
| Dashboard 打开空白/资源旧 | 删除 `packages/dev-server/dist` 重新构建；关掉本机 5173 旧 dev server |
| 插件改动没生效 | 是否重新构建对应包 `lib/`，以及重启 dev-server；dev-server 通过 TS paths 引用源码，生产引用 `lib/` |

## 8. 分支与提交

- 后端当前分支：`release/m3-onebridge`；前端：`master`。
- 仓库有 commitlint（conventional commits），提交信息需符合规范。
- **未经明确要求不要 commit/push**；提交前先确认工作区改动范围（业务代码与文档分开）。
