# 05 运营后台（web-admin）

路径：`d:\zhao\vshop\web-admin`
形态：uni-app + Vue 3 + TypeScript 的 **移动端 H5 管理后台**，通过 Vendure Admin API 工作，部署在 `https://e.joho.cn/guanli/`。

## 1. 技术栈与入口

| 项 | 值 |
|---|---|
| 框架 | uni-app + Vue 3.5 + Pinia |
| GraphQL | `graphql-request` |
| 构建 | Vite 5 + `@dcloudio/vite-plugin-uni` |
| 开发端口 | `5280`（`vite.config.ts`） |
| H5 路由 | hash 模式，base `/guanli/`（`src/manifest.json`） |
| API 前缀 | `/admin-api` |
| 入口 | `src/main.ts` + `src/App.vue` |

`App.vue` 的 `onLaunch` 依次做：

1. `installTelemetry()`（source=admin）
2. 语言/多语言初始化、导航标题 i18n
3. `installRouteGuard()`：安装路由守卫
4. 监听 `admin:session-expired` 事件并登出（client 只清 storage，Pinia 需同步）
5. 若已登录：`auth.loadAccess()` 拉取权限上下文，然后 `enforceSessionPolicy()` 补判首登强改密
6. H5 增强：`enableH5Nav()`（悬浮返回首页）、`startOrderAlertHub()`（新订单提醒轮询）

## 2. 路由与登录

- 页面清单在 `src/pages.json`，主入口页：
  - `pages/login/index`：登录
  - `pages/change-password/index`：首登/重置强改密
  - `pages/channel-select/index`：选择店铺（多租户）
  - `pages/dashboard/index`：工作台
- 守卫：`src/utils/routeGuard.ts`
  - 除登录页外全部业务页都要求登录
  - 拦截 `navigateTo / redirectTo / switchTab / reLaunch`
  - H5 深链进入时按当前 hash 补判一次
  - 已登录但 `mustChangePassword` 未完成时，强制跳改密页
- 页面级权限：`src/composables/usePermGuard.ts`，直链进入业务页时校验权限点，无权限提示并离开。
- 会话失效：`src/apis/client.ts` 清 storage、重置 client、`uni.$emit('admin:session-expired')`，100ms 后 `reLaunch` 登录页。

## 3. 菜单与权限

**唯一数据源**：`src/constants/menus.ts` 的 `menuGroups`。Drawer 与工作台首页共用，避免两处入口不一致。

菜单项结构：

```ts
interface MenuItem {
  label: string;
  url?: string;
  tier: 1 | 2 | 3;          // 层级/常用度
  perm?: string | string[];  // 需要的权限点，任一命中；缺省不校验；超管全放行
  binOnly?: boolean;         // 仅启用库位功能时可见
}
```

现有分组：

| 分组 | 代表页面 |
|---|---|
| 商品 | 分类、新增商品、商品列表、库存预警、采购入库、移库、盘库、手动出库、库存流水、仓库、库区库位、图片库 |
| 交易 | 订单、支付超时观测、配货台、发货、售后、评价、POS、酒店预订、收款台账 |
| 履约 | 配送方式、支付方式、自提、校园配置、校园商家、调度看板、统计、监控、骑手审核/收益/提现、楼栋、地址变更、广告、自提柜、打印 |
| 装修 | 首页/商品详情/分类/购物车/我的页装修、主题风格、店铺信息 |
| 营销 | 优惠券、券包、券销售订单、券结算等（完整见文件后半段） |

已使用的权限点示例（均可在 `campus-delivery-plugin/src/permissions.ts` 与 cjk 权限定义中找到）：

```
CampusConfig、CampusMerchant、CampusViewDispatch、CampusDispatch、
CampusAuditRider、StocktakeCount、ManageOwnShop
```

`isSuperAdmin` 一律放行；普通用户走 `hasPermission(p)`。

## 4. API 层

`src/apis/client.ts`：

```ts
export const ADMIN_API_PATH = '/admin-api';

export function buildClientUrl(): string {
  const base = import.meta.env?.VITE_API_URL?.replace(/\/$/, '') || '';
  const origin = typeof window !== 'undefined' ? window.location.origin : '';
  return `${base || origin}${ADMIN_API_PATH}`;
}
```

- 默认 `VITE_API_URL` 为空时走同源 `/admin-api`（生产由 Nginx 反代）。
- 开发时 `.env.development` 设 `VITE_API_URL=http://localhost:3000`，Vite 代理 `/admin-api`。
- 请求头：
  - `Authorization`：由 `authHeaders(getAuthToken())` 生成
  - `vendure-token`：当前店铺渠道 token（`getChannelToken()`）
  - `credentials: 'include'`：兼容 HttpOnly Cookie 会话
- 超时：常规 30s，会话探测 8s。
- 响应头 `vendure-auth-token` 自动保存。
- 401 / `UNAUTHORIZED` → 直接登出；`FORBIDDEN` → 先 `me` 探测，避免把权限不足误判为掉线。

`src/apis/` 按域拆分：`auth.ts`、`product.ts`、`order.ts`、`afterSale.ts`、`campus.ts`、`campus-ops.ts`、`inventory.ts`、`coupon.ts`、`flashSale.ts`、`groupBuy.ts`、`distribution.ts`、`memberLevel.ts`、`points-mall.ts`、`pickup.ts`、`payment.ts`、`payment-profile.ts`、`payment-template.ts`、`shipping` 相关、`marketplace.ts`、`merchant-admin.ts`、`meili.ts`、`operations.ts`、`reconcile.ts` 等。

新增后台功能时：先在对应 `apis/*.ts` 封装 GraphQL，再在页面调用；不要页面里直接建 client。

## 5. 状态与多租户

| Store | 职责 |
|---|---|
| `stores/authStore.ts` | 登录、token、`loadAccess()`、`hasPermission`、`isSuperAdmin`、`mustChangePassword` |
| `stores/tenantStore.ts` | 当前店铺/渠道 token、店铺切换 |
| `stores/languageStore.ts` / `localeStore.ts` | 语言与文案 |

登录后的典型流程：

1. `adminLogin` 拿到 token 并持久化。
2. 选择店铺（`pages/channel-select/index`）或自动恢复上次渠道，写入 `tenantStore`。
3. `fetchMyTenantAccess` / `loadAccess` 拉取角色与权限点。
4. 进入工作台，`menus.ts` 按 `perm` 过滤可见入口。

## 6. 页面地图（`src/pages/`）

| 目录 | 业务 |
|---|---|
| `login/`、`change-password/`、`channel-select/` | 登录、改密、选店 |
| `dashboard/` | 工作台 |
| `product/`、`inventory/`、`media/` | 商品、库存、素材 |
| `order/`、`after-sale/`、`review/` | 交易与售后 |
| `campus/`、`rider/` | 校园履约、调度、骑手、商家工作台 |
| `decorate/`、`templates/` | 店铺装修 |
| `coupon/`、`promotion/`、`points/`、`lottery/`、`circle/`、`member/` | 营销与会员 |
| `distribution/`、`balance/`、`settle/`、`billpay/` | 分销、余额、结算、代买单 |
| `shipping/`、`payment/`、`pickup/`、`in-store/`、`hotel/` | 履约配置、到店、酒店 |
| `data/`、`kb/`、`feedback/`、`wechat/` | 数据看板、知识库、反馈、微信 |

## 7. 构建与部署

```powershell
cd d:\zhao\vshop\web-admin
npm install
npm run dev:h5      # http://localhost:5280
npm run build:h5    # 产物 dist/build/h5
```

- H5 base 固定 `/guanli/`，Nginx 把 `/guanli/` 指向该产物目录；hash 路由，刷新不会 404。
- 生产 `VITE_API_URL` 留空 → 同源 `/admin-api`，由 Nginx 反代到 Vendure `3020`。
- 若部署到其他路径，必须同时改 `src/manifest.json` 的 `h5.router.base` 与 Nginx location。
- 无前端单测；`package.json` 里的 `test:*` 是 Python 端到端/校验脚本（盘库、操作手册渲染、打印基线等）。

## 8. 常用改动路径

| 需求 | 改哪里 |
|---|---|
| 新增一个菜单入口 | `src/constants/menus.ts` + `src/pages.json` 注册页面 + 权限点 |
| 新增一个业务页面 | `src/pages/<域>/...`，在 `pages.json` 注册，`apis/<域>.ts` 封装接口 |
| 控制页面权限 | 菜单 `perm` + 页面 `usePermGuard('权限码')` |
| 改登录/选店流程 | `stores/authStore.ts`、`pages/channel-select/`、`apis/auth.ts` |
| 改店铺装修表单 | `pages/decorate/`，字段需与后端 `Channel.customFields` 对齐 |
| 改请求地址/超时 | `src/apis/client.ts`、`.env.*` |
