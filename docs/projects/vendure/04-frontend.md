# 04 C 端前端（vshop）

对应仓库：`d:\zhao\vshop`，技术栈 uni-app + Vue 3 + TypeScript + Pinia + vue-i18n + graphql-request。

## 1. 目录职责

```
vshop/
├── src/
│   ├── pages/             主包页面（首页、分类、购物车、登录、我的、webview 等）
│   ├── pkg-product/       分包：商品列表/详情/评价/搜索
│   ├── pkg-order/         分包：结算、支付、支付结果、订单列表/详情、发票、评价
│   ├── pkg-after-sale/    分包：售后申请/列表/详情
│   ├── pkg-promotion/     分包：秒杀、拼团、优惠券、直播、好友拼单
│   ├── pkg-user/          分包：地址、充值、余额、提现、FAQ、反馈
│   ├── pkg-diy/           分包：作品广场、串珠设计器、方案
│   ├── pkg-circle/        分包：种草圈
│   ├── templates/         多套首页/店铺模板 + 平台聚合首页
│   ├── api/               GraphQL 客户端 + queries/mutations
│   ├── stores/            auth / cart / tenant / ui
│   ├── composables/       路由守卫、支付、定位、分享、分页等
│   ├── utils/             格式化、装修合并、埋点、地图、分享等
│   ├── components/        通用组件（TenantBar、ShopRecommend、BackTop…）
│   ├── core/tenant.ts     租户相关的底层逻辑
│   ├── i18n/              多语言与导航标题
│   └── types/             类型定义
├── scripts/               verify-api-base.cjs、check-secrets.cjs
├── vite.config.ts         dev server 5180 + /shop-api 代理
└── vitest.config.ts       单测配置
```

路径别名：`@/*` → `./src/*`（`tsconfig.json`）。

## 2. 启动流程（App.vue → 首页）

`src/App.vue` 的 `onLaunch` 大致顺序：

1. `installTelemetry()`：尽早安装埋点/错误上报。
2. `setupNavTitleInterceptor()` + `applyNavTitle()`：导航标题国际化。
3. `watch(tenantStore.themeTokens)`：把模板主题色写到根节点 CSS 变量。
4. `await tenantStore.initTenant()`：解析租户 + 拉渠道配置。
5. `openTenantGate()`：打开“渠道 token 就绪”闸门，页面请求才放行。
6. 恢复登录态、初始化购物车（`authStore` / `cartStore`）。
7. `setupRouteGuard()`：拦截未登录访问受保护页。

**为什么需要闸门**：`onLaunch` 是 async，但 uni-app 不会等它结束才挂载页面。入口页可能在 `tenantStore.token` 仍为空时发请求，Vendure 收到空 `vendure-token` 会静默使用默认渠道，导致每个租户都看到默认渠道数据。闸门逻辑在 `src/api/client.ts`（`gateOpen` / `gateWaiters` / `openTenantGate`）。

## 3. 多租户解析与平台首页

`src/stores/tenant.ts`：

- 租户来源优先级：`?tenant=` > `localStorage` > 域名解析 > 默认渠道。
- 域名解析调 `resolveChannelByDomain(host)`，结果在 `sessionStorage` 缓存（`domain_resolve_<host>`）。
- 默认渠道 code 别名：`default`、`__default_channel__`。
- 平台聚合首页判定 `platformMode`：根路径、无 `?tenant=`、域名未绑定独立租户时为 `true`。
- `tenantInvalid`：请求的租户不存在/停用时的标记，前端明示而不是静默回退。
- `shopChannels`：来自后端 `shopChannels` 查询，店铺切换器的运行时数据源，不再硬编码租户清单。

首页 `src/pages/home/index.vue`：

```
platformMode = true  → <PlatformHome />（templates/platform/pages/PlatformHome.vue）
platformMode = false → 按 homeLayout 选择模板组件
```

外卖入口（`hasTakeawayTenants`）在 H5 下整页跳到 `/waimai/` 子应用，以重置租户上下文。

平台首页定位（`composables/usePlatformLocation.ts` + `components/PlatformLocationSheet.vue`）：基准优先级 = 默认收货地址（城市中心近似） > GPS > 手动城市；`PlatformMapPicker` 用高德 JS 底图选点。H5 的 GPS 探测先走微信 JS-SDK `wx.getLocation`（`utils/wechat.ts::getWxLocation`，签名优先取同源 `GET /wechat-auth/jssdk-signature?url=`，zhao-sso 兜底），再退 `navigator.geolocation` —— 微信内后者经常直接被拒，是首页「重新定位」提示「定位权限未开启」的根因。

## 4. 模板体系与装修

`src/templates/` 下并存多套模板：

| 目录 | 用途 |
|---|---|
| `default/` | 默认店铺模板 |
| `fresh/` | 生鲜风格 |
| `marketplace/` | 多店/平台风格 |
| `usemall/` | 另一套商城骨架（自带楼层消费） |
| `platform/` | 平台聚合首页 |
| `shared/` | 共享楼层组件（`DynamicHome.vue`、`schema` 等） |

首页版式解析在 `src/utils/merge-config.ts`，注释里的五级口径：

```
L0 内建默认 'default'
 ← L1 模板全局配置 defaults.home.layout
 ← L2 渠道页面配置 pages.home.layout
 ← L3 渠道 customFields.displayTemplate
```

- H5 端支持运行时动态组件：`src/templates/layouts.ts` 的 `LAYOUT_COMPONENTS` 映射。
- 小程序端不支持 `<component :is>`，`home/index.vue` 用 `v-if` 硬编码链（Usemall/Dynamic/Fresh/Marketplace/Default）。新增模板时两处都要改。

装修 JSON 存放在渠道 `customFields`（`shopContent`、`detailConfig`、`orderDetailConfig`、`orderListConfig`、`pageCategoryConfig`、`pageCartConfig`、`pageProfileConfig`），后台 `web-admin/src/pages/decorate/` 写入，C 端 `parseShopContent` + `mergePageConfig` 读取合并。

## 5. 请求层（src/api/client.ts）

```ts
const API_BASE = import.meta.env?.VITE_API_URL || 'http://localhost:3000';
const API_URL = API_BASE + '/shop-api';
const SESSION_TOKEN_KEY = 'vendure_session_token';
```

关键行为：

| 能力 | 实现 |
|---|---|
| 渠道身份 | `getShopApiHeaders()` 注入 `vendure-token: tenantStore.token` |
| 登录态 | 优先 `authStore.token`，否则本地 `vendure_session_token`，统一 `Authorization: Bearer` |
| 会话续期 | 响应头 `vendure-auth-token` 自动写入本地存储 |
| 超时 | 普通请求 15s，支付类 20s；用 `AbortSignal.timeout`，不支持时降级 |
| 失效分流 | HTTP 401 或 GraphQL `errors[].extensions.code` 为 `UNAUTHORIZED` 时清 token 跳登录；`FORBIDDEN` 先调 `me` 探测，避免把“权限不足”误判为掉线 |
| 去重 | `handlingUnauthenticated` + 3s 抑制窗口，避免并发请求连环跳转 |
| 租户闸门 | `waitForTenant()`（内部 `gateWaiters`），8s 兜底放行 |

导出给其他模块复用：`getShopApiUrl()`、`getApiBase()`、`getShopApiHeaders()`、`getSessionToken()`、`setSessionToken()`。

### 5.1 查询/变更组织

```
src/api/queries/    channel, product, order, user, coupon, promotion, live,
                    points-mall, review, member, member-price, pickup,
                    distribution, diy, circle, invoice, lottery, region, trust, wechat, withdraw...
src/api/mutations/  auth, cart, checkout, order, address, after-sale,
                    coupon, invoice, promotion, recharge, diy, upload
src/api/fragments.ts 共享 GraphQL fragment
```

新增接口的惯例：查询放 `queries/<域>.ts`，变更放 `mutations/<域>.ts`，页面只调封装函数，不直接拼 GraphQL。

## 6. 路由、分包与登录

- 主包页面清单在 `src/pages.json`（首页、分类、分类聚合、购物车、登录、注册、我的、webview、商家上架、平台审批、分销结算、邀请）。
- 分包：`pkg-product`、`pkg-order`、`pkg-after-sale`、`pkg-promotion`、`pkg-user`、`pkg-diy`、`pkg-circle` 等，完整以 `pages.json` 为准。
- 路由守卫：`src/composables/useAuthGuard.ts`
  - 拦截 `navigateTo / redirectTo / switchTab / reLaunch`
  - 未登录跳 `/pages/login/index?redirect=<当前路径>`
  - 登录页自身放行，避免递归
- 登录方式由渠道配置 `authMethods` 决定（手机号验证码/密码、微信、抖音、SSO），入口在 `src/pages/login/index.vue`。

## 7. 状态管理

| Store | 职责 |
|---|---|
| `stores/tenant.ts` | 租户解析、渠道配置、装修配置合并、主题 token、平台首页模式、店铺列表 |
| `stores/auth.ts` | 登录态、token、用户信息、邀请码 |
| `stores/cart.ts` | 购物车（active order）与本地购物车状态 |
| `stores/ui.ts` | 全局 UI 状态 |

`tenantStore` 是事实上的“应用上下文”，几乎所有展示字段都从这里取；改租户相关展示优先看它。

## 8. 关键业务链路位置

| 链路 | 前端位置 |
|---|---|
| 商品列表/详情 | `pkg-product/pages/list.vue`、`pkg-product/pages/detail.vue` |
| 加购 | `stores/cart.ts` + `api/mutations/cart.ts` |
| 结算 | `pkg-order/pages/checkout.vue` |
| 支付 | `pkg-order/pages/payment.vue`、`pages/webview/index.vue`、`composables/usePayment.ts` |
| 支付结果 | `pkg-order/pages/pay-result.vue` |
| 订单 | `pkg-order/pages/orders.vue`、`order-detail.vue` |
| 售后 | `pkg-after-sale/pages/apply.vue`、`list.vue`、`detail.vue` |
| 首页店铺卡 | `components/ShopRecommend.vue`、`utils/shopDisplay.ts` |
| 平台首页 | `templates/platform/pages/PlatformHome.vue` |
| 骑手接单大厅 | `pkg-rider/pages/rider-home.vue`（块顺序固定：自营任务 → 接力预约 → 第二段大厅；双角色时自营单未送到交接点，不展示别人的接力单，只保留本人预约） |
| 骑手在途 / 全程导航 | `pkg-rider/pages/rider-delivering.vue` + `src/modules/nav/`（H5 订单里没有骑手坐标：起点走 `locateRider()` 五级兜底，缓存/后端上报/交接点都取不到才不传） |

支付状态机注意：`payment.vue` 的 `PAYABLE_STATES` 包含 `AddingItems`，页面会自行 transition；后端 `RelaxArrangingPaymentGuardPlugin` 放宽了进入 `ArrangingPayment` 的顾客/配送方式校验。

## 9. 构建与多品牌

| 命令 | 说明 |
|---|---|
| `npm run dev:h5` | 本地开发，5180 端口，`/shop-api` 代理到 `VITE_API_PROXY` 或 `VITE_API_URL` |
| `npm run build:h5` | 构建 e.joho.cn 版本（`.env.production` → `https://e.joho.cn`） |
| `npm run build:h5:lindabang` | 构建 lindabang 版本（`.env.lindabang` → `https://www.lindabang.cn`），并执行域名校验 |
| `npm run verify:h5:lindabang` | 单独校验产物内的 API 域名 |
| `npm run build:mp-weixin` | 微信小程序 |
| `npm run test` | vitest |
| `npm run check:secrets` | 检查是否把密钥写进仓库 |

`scripts/verify-api-base.cjs` 会：

1. 在 `dist/build/h5/assets/*.js` 中查找期望域名 `https://www.lindabang.cn`；
2. 禁止出现旧域名 `https://e.joho.cn` 等残留。

**最常见的发布事故**：给 lindabang 用了 `npm run build:h5`，产物指向 `e.joho.cn`，整站接口跨域/404。发布前务必确认命令与 `.env` 文件匹配。

构建产物目录：`dist/build/h5`（H5）、`dist/build/mp-weixin`（小程序）。

## 10. 测试与规范

- 单测：`vitest.config.ts`，现有测试集中在 `src/utils/*.test.ts`（`coupon-detail`、`coupon-pay-poll`、`html`、`login-error`、`merge-config`）。
- 工具函数优先写成纯函数并补测试，尤其是金额、优惠、装修合并这类逻辑。
- 环境变量只认 `VITE_` 前缀；密钥不要进前端。
- 小程序端不支持动态组件、部分 DOM API，跨端代码用 `#ifdef H5` / `#ifndef H5` 条件编译。
