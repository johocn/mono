# 01 架构总览

## 1. 工作区与仓库划分

`d:\zhao` 是工作区根目录，里面并存多个独立项目。本指南只覆盖电商这套：

| 目录 | 角色 | 技术栈 | 默认分支 |
|---|---|---|---|
| `d:\zhao\vendure` | 后端服务 + 全部业务插件 | Vendure 3.6.4 / NestJS / TypeScript / TypeORM | `release/m3-onebridge` |
| `d:\zhao\vshop` | C 端商城 | uni-app + Vue 3 + TypeScript + Pinia | `master` |
| `d:\zhao\vshop\web-admin` | 运营后台（独立 uni-app 子项目） | uni-app + Vue 3 + TypeScript + Pinia | 跟随 vshop |

`web-admin` 虽然物理上在 `vshop` 仓库内，但是独立应用：独立 `package.json`、独立 `pages.json`、独立构建产物，不要和 C 端混着改。

## 2. 后端形态：Vendure monorepo + 自研插件

Vendure 官方是“core + 插件”架构，本项目把它用到了极致：

```
vendure/
├── packages/
│   ├── core/ common/ admin-ui/ dashboard/ ...   # Vendure 官方包（尽量不改）
│   ├── dev-server/                              # ★ 启动装配层：配置、插件注册、迁移、脚本
│   ├── cjk-plugin/                              # 多租户 / 平台首页 / 渠道配置 / 履约底座
│   ├── campus-delivery-plugin/                  # 校园外卖、骑手、调度、售后
│   ├── onebridge-plugin/                        # ONE BRIDGE 跨境
│   └── *-plugin/                                # 其余 30+ 自研业务插件
├── pnpm-workspace.yaml / pnpm-lock.yaml
└── package.json                                  # lerna 脚本 + pnpm 工作区
```

判断哪些是自研：`packages/<name>/package.json` 里版本为 `0.0.1`（或 `1.0.0`），并在 `dev-server/dev-config.ts` 的 `plugins` 数组中被显式 `init()`/注册。

**关键认知**：业务代码不要写进 `dev-server`。`dev-server` 只负责“装配”（配置、插件顺序、迁移目录、启动参数），业务实现放在各自插件内。

## 3. 前端形态：uni-app 双端 + 多品牌构建

C 端同一套源码通过构建模式区分站点：

| 构建命令 | 读取环境文件 | API 域名 | 产物 |
|---|---|---|---|
| `npm run dev:h5` | `.env.development` | `http://localhost:3000` | 内存 dev server（5180） |
| `npm run build:h5` | `.env.production` | `https://e.joho.cn` | `dist/build/h5` |
| `npm run build:h5:lindabang` | `.env.lindabang` | `https://www.lindabang.cn` | `dist/build/h5`（构建后自动校验域名） |
| `npm run build:mp-weixin` | `.env.production` | 同上 | 微信小程序包 |

`build:h5:lindabang` 之后会执行 `scripts/verify-api-base.cjs`，检查产物里是否包含目标域名、是否残留旧域名。**发 lindabang 站点一定用这个命令**。

## 4. 多租户模型

整个系统用 Vendure 的 **Channel** 表达“租户/店铺”：

- 每个 Channel 有自己的 `token`，前端请求头 `vendure-token: <token>` 指定当前渠道。
- Channel 的 `customFields` 承载店铺装修、支付配置、营业信息、配送经济字段等（字段定义在 `cjk-plugin` 中，见 03 文档）。
- 渠道可通过 `domain` 绑定独立域名，后端提供公开查询 `resolveChannelByDomain(host)`。
- 平台主域（如 `www.lindabang.cn`）在未绑定独立租户时进入 **平台聚合首页** 模式，展示全部可服务店铺；独立租户域名则只展示本店。

C 端租户解析优先级（`vshop/src/stores/tenant.ts`）：

```
?tenant=xxx  >  localStorage 记住的租户  >  域名解析 resolveChannelByDomain  >  默认渠道
```

**重要**：请求头缺少 `vendure-token` 时 Vendure 会静默落到默认渠道，导致所有租户看到默认渠道数据。因此 C 端有“租户就绪闸门”（`src/api/client.ts` 的 `openTenantGate`），入口页取数前必须等渠道 token 就绪。

## 5. 端口与端点

| 环境 | 服务 | 端口 / 路径 |
|---|---|---|
| 本地 | Vendure | `3000`（`API_PORT`） |
| 本地 | C 端 dev server | `5180` |
| 本地 | web-admin dev server | `5280` |
| 本地 | Vendure Dashboard dev | `5173`（`DASHBOARD_VITE_PORT`） |
| 本地 | Vendure Admin UI | `5001` |
| 生产 | Vendure | `3020`（Nginx 反代） |
| 生产 | C 端 | `https://www.lindabang.cn` / `https://e.joho.cn` |
| 生产 | 运营后台 | `https://e.joho.cn/guanli/` |

Vendure 暴露的 HTTP 端点（`e-joho-remote.conf` 有完整反代示例）：

```
/shop-api       C 端 GraphQL
/admin-api      后台 GraphQL
/admin          Vendure 官方 Admin UI
/dashboard      Vendure 官方 Dashboard
/assets         图片与静态资源
/mailbox        开发邮箱（EmailPlugin devMode）
```

## 6. 构建产物与运行方式

- 后端：每个包 `tsc` 输出 `lib/`；`dev-server` 由 `tsconfig.prod.json` 编译到 `dist/`，生产入口 `prod-start.js` 加载 `dist/index`。
- 生产进程：pm2 单实例，进程名 `vendure`，用户 `vendure`，目录 `/www/apps/vendure`。
- C 端：`dist/build/h5` 静态文件，由 Nginx 托管。
- 后台：`dist/build/h5`，路由 base 为 `/guanli/`。

## 7. 一次请求的完整生命周期（以首页为例）

1. 浏览器打开 `https://www.lindabang.cn/`，Nginx 返回 C 端静态页。
2. `App.vue` 的 `onLaunch` 调 `tenantStore.initTenant()`：先看 `?tenant=`，再查域名绑定，最后回退默认渠道；拿到渠道 token 后 `openTenantGate()`。
3. 首页 `pages/home/index.vue` 根据 `platformMode` 决定渲染平台聚合首页 `PlatformHome.vue` 或店铺模板。
4. 页面通过 `src/api/queries/*` 发 GraphQL 到 `/shop-api`，请求头带 `vendure-token` 与 `Authorization`。
5. Vendure 侧由 `cjk-plugin` 的 resolver/service 读取 `ctx.channel`，返回该渠道商品、店铺卡片、装修配置。
6. 图片走 `/assets`；支付跳转走 `alipay-plugin` / `wechatpay-plugin` 生成的三方或收银台地址。

## 8. 与旧文档的关系

`d:\zhao\docs\project-architecture.md` 是 **Strapi 项目** 的架构地图（`d:\zhao\strapi`、`strapi-course` 等），与本套 Vendure/vshop 无关。本目录（`docs/projects/vendure/`）才是当前电商系统的权威说明。
