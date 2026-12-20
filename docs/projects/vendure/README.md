# Vendure 电商项目开发指南

> 所属工作区：[docs 文档总览](../../README.md) · 项目目录：`d:\zhao\docs\projects\vendure`
> 适用项目：`d:\zhao\vendure`（后端）、`d:\zhao\vshop`（C 端商城）、`d:\zhao\vshop\web-admin`（运营后台）
> 最后核对时间：2026-12-20
> 编写原则：所有结论以当前仓库代码为准，路径、命令、类型名可直接检索验证。

## 1. 这套系统是什么

一套基于 **Vendure 3.6.x** 的多租户电商系统：

- **后端** `vendure`：Vendure monorepo，业务能力几乎全部以自研 `packages/*-plugin` 形式实现（多租户、校园外卖、跨境、支付、营销、履约等）。
- **C 端** `vshop`：uni-app + Vue 3 + TypeScript，一套代码构建 H5 与微信小程序，多品牌/多租户按构建模式区分。
- **运营后台** `web-admin`：uni-app H5（移动端管理后台），走 Vendure Admin API，部署在 `/guanli/`。

线上主站：`https://www.lindabang.cn`（C 端）与 `https://e.joho.cn`（旧站，API/后台）。

## 2. 请求链路全景

```
浏览器 / 小程序
      │  GraphQL
      ▼
Nginx（e.joho.cn / www.lindabang.cn）
  ├── /            → vshop 静态产物（dist/build/h5）
  ├── /guanli/     → web-admin 静态产物
  ├── /shop-api    → 127.0.0.1:3020
  ├── /admin-api   → 127.0.0.1:3020
  ├── /assets      → 127.0.0.1:3020（图片/文件）
  └── /admin, /dashboard → Vendure 自带管理界面
                      │
                      ▼
        Vendure 服务（生产 pm2 进程名 vendure）
        由 packages/dev-server/dev-config.ts 统一装配
          ├── Vendure core + 官方插件
          └── 自研插件 packages/*-plugin
                      │
                      ▼
        PostgreSQL（生产） / MariaDB（本地默认）
```

请求头里的 `vendure-token` 是**渠道 token**（即租户/店铺身份），不是登录 token；登录态在 `Authorization: Bearer ...` 或会话 Cookie 中。两端都遵循这一约定。

## 3. 10 分钟上手

### 3.1 后端

```powershell
cd d:\zhao\vendure
pnpm install
# 首次：复制 packages/dev-server/.env.example 为 .env，填 DB_* 与 COOKIE_SECRET（≥32 字符）
pnpm --filter @vendure/dev-server dev
```

- 默认地址：`http://localhost:3000`（`API_PORT` 可改）
- Shop API：`/shop-api`；Admin API：`/admin-api`；Playground 开发模式开启
- 本地默认数据库：`DB` 未设置时走 MariaDB `127.0.0.1:3306 / vendure-dev / vendure / password`
- 生产用 PostgreSQL，并把 `DB_SYNC=0`（详见 [07-conventions-and-pitfalls.md](./07-conventions-and-pitfalls.md)）

### 3.2 C 端

```powershell
cd d:\zhao\vshop
npm install
npm run dev:h5          # http://localhost:5180，/shop-api 代理到 VITE_API_URL
npm run build:h5:lindabang   # 构建 www.lindabang.cn 版本（会校验 API 域名）
```

### 3.3 运营后台

```powershell
cd d:\zhao\vshop\web-admin
npm install
npm run dev:h5          # http://localhost:5280，/admin-api 代理到 VITE_API_URL
npm run build:h5        # 产物部署到 /guanli/
```

## 4. 文档索引

| 文档 | 内容 | 什么时候读 |
|---|---|---|
| [01-architecture.md](./01-architecture.md) | 仓库划分、请求链路、多租户模型、端口与产物 | 第一次接触项目 |
| [02-backend.md](./02-backend.md) | 后端目录、启动装配、插件范式、数据库/迁移、鉴权、构建 | 改后端基础设施或新建插件 |
| [03-backend-domains.md](./03-backend-domains.md) | cjk / campus-delivery / onebridge 及全部插件业务地图 | 改具体业务 |
| [04-frontend.md](./04-frontend.md) | C 端启动流程、租户解析、模板体系、请求层、分包、构建 | 改商城页面或接口调用 |
| [05-web-admin.md](./05-web-admin.md) | 后台入口、路由守卫、菜单权限、API 层、部署路径 | 改运营后台 |
| [06-dev-workflow-and-deploy.md](./06-dev-workflow-and-deploy.md) | 本地联调、环境变量、构建发布、Nginx、排障 | 开发/发版/排查环境问题 |
| [07-conventions-and-pitfalls.md](./07-conventions-and-pitfalls.md) | 自定义字段、迁移、插件顺序、鉴权、常见坑 | 动手前必读 |
| [08-dev-checklist.md](./08-dev-checklist.md) | 开发/提测/发布/Code Review 的分场景检查清单 | 每次动手与合并前 |
| [09-order-cancel-refund-and-checkout.md](./09-order-cancel-refund-and-checkout.md) | 取消/退款三条路径、取消窗口三处口径、微信回调结算、结算页续付、H5 图片与尺寸 | 改订单取消/退款/支付/结算页 |
| [10-delivery-address-and-coordinates.md](./10-delivery-address-and-coordinates.md) | 校内/校外两种配送形态、`campusSetDeliveryTarget` 与订单字段、标点组件、骑手导航与联系顾客兜底 | 改下单地址/配送坐标/骑手导航 |

## 5. 快速定位：我要改 X

| 需求 | 先看 |
|---|---|
| 首页/店铺列表展示字段（配送费、月售、距离） | 后端 `packages/cjk-plugin/src/tenant/domain-resolver.service.ts`；前端 `src/api/queries/channel.ts`、`src/utils/shopDisplay.ts` |
| 新增一个租户配置项 | 后端 `cjk-plugin/src/tenant/tenant-channel-custom-fields.ts` + `admin/tenant-config-admin.resolver.ts`；后台 `web-admin/src/pages/platform/` |
| 校园外卖派单/骑手规则 | 后端 `packages/campus-delivery-plugin/src/`（见 03 文档子系统表） |
| 支付方式/回调 | 后端 `wechatpay-plugin`、`alipay-plugin`、`onebridge-plugin/src/payments/`；口径见 [09 文档](./09-order-cancel-refund-and-checkout.md#4-微信支付回调与结算) |
| 下单/支付页面 | 前端 `pkg-order/pages/checkout.vue`、`pkg-order/pages/payment.vue`、`composables/usePayment.ts`；续付与图片坑见 [09 文档](./09-order-cancel-refund-and-checkout.md#5-结算页checkout交互约定) |
| 订单取消/退款 | [09 文档](./09-order-cancel-refund-and-checkout.md)（`cjk-plugin/src/order/my-orders-shop.resolver.ts`、`campus-delivery-plugin/src/cancel-guard.process.ts`、`pkg-order/pages/order-detail.vue` 三处口径一致） |
| 下单地址/坐标/骑手导航 | [10 文档](./10-delivery-address-and-coordinates.md)（`campus-config.service.ts` 的 `setDeliveryTarget`、`LocationPicker.vue`、`rider-ops.service.ts` 的 `riderNav`、`pkg-rider/nav-phone.ts`） |
| 运营后台菜单/权限 | `web-admin/src/constants/menus.ts`、`src/stores/authStore.ts`、`src/composables/usePermGuard.ts` |
| 发布上线 | [06 文档](./06-dev-workflow-and-deploy.md#5-发布流程) |

## 6. 已有资料（避免重复造轮子）

`d:\zhao\docs\` 下已有若干专题文档，写代码前建议先检索：

- `vendure-hardening-plan.md`：生产安全加固、权限收紧记录
- `backend-gaps-waimai.md`：外卖链路历史缺口
- `token-httponly-migration-plan.md`：会话 token / Cookie 迁移方案
- `t3-代买单-技术设计-委托单模式.md`：代买单设计与操作手册
- `中国本地化电商方案-总览与路线图.md`：整体产品路线

注意：`d:\zhao\docs\project-architecture.md` 描述的是同工作区的 **Strapi** 项目，不是本指南覆盖的 Vendure/vshop，勿混用。

## 7. 文档维护约定

- 改动以下内容时同步更新对应文档：插件注册顺序、环境变量、构建/发布命令、目录结构、权限点。
- 文档中的路径统一使用仓库相对路径；命令以 PowerShell 为主。
- 本目录位于 `vendure` / `vshop` 两个业务仓库之外，但属于 `d:\zhao` mono 仓库（`docs/projects/vendure/`），随 mono 提交管理，不会进入业务仓库产物。
