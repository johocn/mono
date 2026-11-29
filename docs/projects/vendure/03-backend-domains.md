# 03 后端业务域地图

后端所有业务都在 `d:\zhao\vendure\packages\*` 里。本篇按“核心三插件 → 其余插件 → 跨插件协作”组织，目标是让你拿到需求后能直接定位到文件。

## 1. cjk-plugin：多租户与平台底座

路径：`d:\zhao\vendure\packages\cjk-plugin`

插件注册（`dev-config.ts`）：

```ts
CjkPlugin.init({
    i18n: { enabled: true },
    regions: { enabled: true },
    tenant: { enabled: true, defaultPublicDomain: process.env.DEFAULT_PUBLIC_DOMAIN || 'www.youshop.cn' },
    cod: { enabled: true },
    storePickup: { enabled: true },
    pickupPoint: { enabled: true },
    employeePickup: { enabled: true },
    promotionPolicy: { enabled: true },
    authSecret: process.env.AUTH_SECRET || 'dev-auth-secret-key',
});
```

### 1.1 子模块（`src/` 目录即职责）

| 目录 | 职责 |
|---|---|
| `tenant/` | 渠道/租户解析、租户成员与权限、租户配置、域名绑定 |
| `admin/` | 租户配置后台 resolver（`tenantConfig` 等） |
| `auth/` | 登录方式开关、SSO 认证策略、邀请码、加密 |
| `payment/` | 支付配置、支付档案（payment profile）、COD/聚合支付 handler |
| `shipping/` | 运费模板、配送档案、阶梯运费计算器/资格检查 |
| `pickup/` | 自提点、门店自提、员工自提、企业客户 |
| `inventory/` | 库存模式、库位绑定、预警规则、物理仓策略 |
| `order/` `order-scope/` | 订单自定义字段、订单范围过滤、商家结算台账 |
| `picking/` | 拣货批次 |
| `map/` | 地图服务商注册与配置 |
| `asset/` `storage/` | 素材库、存储 |
| `customer/` `product/` `promotion/` | 客户/商品/促销的自定义字段与策略 |
| `regions/` `i18n/` | 行政区划、国际化文案 |
| `hotel/` | 酒店预订相关实体与流程 |
| `wallet/` `redeem/` `reconcile/` `stocktake/` `tax/` | 钱包、核销、对账、盘点、税务 |
| `migrations/` | 渠道字段、支付加密、酒店、库存等迁移类 |

### 1.2 店铺发现（平台首页的核心查询）

Resolver：`src/tenant/domain-shop.resolver.ts`
Service：`src/tenant/domain-resolver.service.ts`

公开查询（`@Allow(Permission.Public)`）：

| GraphQL 查询 | 作用 |
|---|---|
| `resolveChannelByDomain(host)` | 按域名解析渠道，返回 `{ token, code }` |
| `resolveChannelByCode(code)` | 按渠道 code 解析，返回 token + 店铺 customFields |
| `shopChannels` | 全部可用店铺（店铺切换器数据源） |
| `shopDiscovery(...)` | 平台首页店铺发现：大类/行业/关键词/评分/价格/定位/配送筛选 + 分页 |
| `platformHotProducts(limit)` | 平台“今日热销”跨店商品流 |
| `platformShopHotProducts(limit)` | 当前店铺热销 |
| `similarShops(limit)` | 同城同类好店 |
| `platformSearchProducts(keyword, ...)` | 平台站内跨店商品搜索 |

`shopDiscovery` 入参（与前端 `src/api/queries/channel.ts` 对应）：

```
group, industry, keyword, sort, page, pageSize,
minRating, priceMin, priceMax,
lat, lng, onlyServiceable, freeDelivery,
maxMinOrder, maxDeliveryMinutes, hasPromo
```

返回的 `ShopChannelEntry` 关键字段：`code/token/name/channelId/industryType/industryGroup/logo/rating/businessHours/geo/monthlySales/deliveryMinutes/deliveryFee/freeShippingThreshold/promoText/promoTags/openNow/serviceRadiusMeters/distanceMeters/serviceable/topProducts`。

距离与可服务判定在 service 内完成：传 `lat/lng` 时才计算 `distanceMeters`，`serviceRadiusMeters` 为空表示不限范围，`serviceable` 未传定位或未配置半径时为 `null`。

### 1.3 渠道自定义字段

- `src/tenant/tenant-channel-custom-fields.ts`：租户业务字段（行业、营业时间、定位、域名、支付配置等）。
- `dev-config.ts` 的 `customFields.Channel`：装修与展示字段（`displayTemplate`、`themeId`、`shopContent`、`detailConfig`、`orderDetailConfig`、`orderListConfig`、`promoSchemes`、`serviceSchemes`、`pageCategoryConfig`、`pageCartConfig`、`pageProfileConfig`、`balanceMinWithdrawalAmount`、`lotteryFixedCost` 等）。
- 配送经济字段（`deliveryFee`、`freeShippingThreshold`、`serviceRadiusMeters`、`monthlySales`）由迁移 `ChannelEconColumnMigration` 补列，`campus` 配置保存时会同步写入渠道。

**注意**：新增 `customFields.Channel` 字段时，Vendure 的列名是 `customFields` + 首字母大写的字段名（其余小写）。`DB_SYNC=0` 的生产环境必须先补列，否则启动早于 `OnApplicationBootstrap` 的迁移会崩溃。

### 1.4 租户配置后台

- Resolver：`src/admin/tenant-config-admin.resolver.ts`，前端查询 `tenantConfig(channelId)`。
- 权限：`TenantSettingsManage`（支付/地图/登录方式等）、`TenantPromotionManage`（本渠道秒杀/拼团/预售）。
- 前端入口：`web-admin/src/pages/platform/`、`web-admin/src/pages/decorate/`。

## 2. campus-delivery-plugin：校园外卖与同城配送

路径：`d:\zhao\vendure\packages\campus-delivery-plugin`

特点：**没有拆子目录**，180+ 文件全部平铺在 `src/`，通过文件名区分领域；`src/feishu/` 和 `src/migrations/` 是仅有的两个子目录。

### 2.1 子系统速查

| 子系统 | 关键文件 |
|---|---|
| 履约配置/分区/宿舍楼 | `campus-config.service.ts`、`campus-config-admin.resolver.ts`、`campus-zone.entity.ts`、`campus-building.entity.ts`、`campus-fulfillment-config.entity.ts` |
| 营业时间/闭店日历 | `business-hours.ts`、`closure-calendar.ts`、`campus-time.ts` |
| 商家与店铺 | `campus-merchant-store.entity.ts`、`campus-merchant-store.service.ts`、`merchant-admin.resolver.ts`、`merchant-admin.service.ts`、`waimai-store.service.ts`、`waimai-shop.resolver.ts` |
| 下单门槛与费用 | `min-order.process.ts`、`packing-fee.ts`、`addon-fee.ts`、`order-gate.process.ts`、`cancel-guard.process.ts`、`delivery-fee-tiers.ts`、`dynamic-pricing.ts` |
| 容量/限流 | `capacity.service.ts`、`daily-limit.ts`、`capacity-alert.job.ts` |
| 骑手 | `rider.service.ts`、`rider-task.service.ts`、`rider-wallet.service.ts`、`rider-ledger.service.ts`、`rider-credit.service.ts`、`rider-compliance.ts`、`rider-withdrawal.entity.ts`、`rider-admin.resolver.ts`、`rider-shop.resolver.ts`、`rider-task-shop.resolver.ts`、`rider-ops.entities.ts` |
| 派单/抢单/调度 | `dispatch-admin.service.ts`、`dispatch-admin.resolver.ts`、`dispatch-job.service.ts`、`dispatch-scoring.ts`、`hall.service.ts`、`hall-grab.service.ts`、`hall-shop.resolver.ts` |
| 路线与距离 | `route-plan.ts`、`route-matrix.ts`、`campus-route-plan.service.ts`、`tencent-distance-matrix.ts`、`tencent-route.ts` |
| 接力/时段/交接 | `relay-reservation.service.ts`、`relay-staffing.service.ts`、`relay-stats.service.ts`、`delivery-slot.entity.ts`、`slot-lock.service.ts`、`slot-reconcile.job.ts`、`handover-slot.ts`、`handover-code.ts` |
| 售后 | `after-sales-*.job.ts`、`after-sales-sla.ts`、`after-sales-review.service.ts`、`refund-payment.ts`、`refund-retry.job.ts`、`pending-refund-audit.job.ts`、`compensation-task.service.ts` |
| 退款/COD | `cod-receipt.service.ts`、`cod-refund-policy.service.ts`、`refund-lock.ts` |
| 自提柜 | `campus-locker.entity.ts`、`campus-locker.service.ts`、`campus-locker.resolver.ts` |
| 广告 | `campus-ad.entity.ts`、`campus-ad.service.ts`、`campus-ad.resolver.ts`、`ad-slots.ts` |
| 通知/短信 | `campus-notify.service.ts`、`campus-sms.service.ts`、`privacy-number.service.ts` |
| 聊天/客服/工单 | `chat.entities.ts`、`chat.service.ts`、`chat-admin.resolver.ts`、`chat-shop.resolver.ts`、`support.entities.ts`、`support.service.ts`、`support-admin.resolver.ts`、`support-shop.resolver.ts` |
| 飞书集成 | `src/feishu/`：`feishu.controller.ts`、`feishu.event.service.ts`、`feishu-card.service.ts`、`feishu-rider-grab.service.ts`、`feishu.command.service.ts` |
| 打印/KDS | `cloud-print.service.ts`、`campus-print-job.entity.ts`、`kitchen-queue` 相关 |
| 埋点/统计 | `telemetry.entities.ts`、`telemetry.service.ts`、`telemetry.resolver.ts`、`sales-stats.*`、`delivery-stats.*` |
| 定时任务 | `*.job.ts`：自动接单、补偿重试、售后 SLA、骑手合规提醒、日报推送、巡检、售罄自动恢复、黑名单扫描、提现对账等 |

### 2.2 与 Vendure 的集成点

- 订阅 `OrderPlacedEvent`、`OrderStateTransitionEvent`、`PaymentStateTransitionEvent`，驱动外卖订单状态。
- 通过 `configureDefaultOrderProcess` + 自定义 `orderProcess`（`order-gate.process.ts`、`min-order.process.ts`、`cancel-guard.process.ts`）插入起送价、接单门槛、取消守卫。
- 订单自定义字段（`custom-fields.ts`）承载配送状态、异常类型、售后状态等；`deliveryStatus=delivered` 是售后是否放行的门槛之一。
- 权限点集中在 `src/permissions.ts`，前后台页面都用同一套 code。

### 2.3 迁移方式

campus 的迁移不是放在 `dev-server/migrations`，而是每个迁移类（`P3DataCleanupMigration`、`P7OpsTablesMigration`、`P8P0Migration` … `P119DailyPushFailMigration`）在 `campus-delivery.plugin.ts` 的 `providers` 中注册，随插件启动执行。新增表/列时照此模式加一个幂等迁移类，并同步 `migrations-coverage.spec.ts`。

## 3. onebridge-plugin：ONE BRIDGE 跨境

路径：`d:\zhao\vendure\packages\onebridge-plugin`

### 3.1 业务模型

- 14 个跨境阶段（`src/stages.ts`）：`lost`、`wait_pay`、`quoting`、`requirement`、`sourcing`、`risk`、`sample`、`producing`、`shipping`、`qc`、`refund`、`delivered`、`customs`、`done`。
- 三条业务线（`BusinessLine`）：`net`（日常）、`pond`（集运/拼柜）、`hook`（项目/代采）。
- 阶段流转规则在 `src/transitions.ts`，纯函数 + 单测（`src/__tests__/transitions.spec.ts`）。

### 3.2 核心文件

| 区域 | 文件 |
|---|---|
| 实体 | `src/entities/`：`Rfq`、`RfqQuote`、`RfqSample`、`StageEvent`、`InspectionReport`、`CustomsRecord`、`ExchangeRate`、`ContentEntry` |
| API | `src/api/shop.resolver.ts`、`src/api/admin.resolver.ts`、`src/api/schema.ts` |
| 服务 | `src/services/`：`rfq.service.ts`、`content.service.ts`、`inspection.service.ts`、`customs.service.ts`、`order-summary.service.ts`、`channel-context.ts` |
| 支付 | `src/payments/korea-pg.handler.ts`、`payment-callback.service.ts`、`payment.controller.ts` |
| 订阅 | `src/subscribers/order-lifecycle.subscriber.ts` |
| 自定义字段 | `src/custom-fields/`：channel / customer / order / product |
| 迁移 | `src/migrations/create-onebridge-tables.ts` |
| 国际化 | `src/i18n/zh.ts`、`src/i18n/ko.ts` |

渠道绑定：`OnebridgePlugin.init({ channelToken: process.env.ONE_BRIDGE_CHANNEL_TOKEN })`。未设置 token 时按请求 `ctx.channel.token` 工作。

## 4. 其余插件速查（按业务域）

| 业务域 | 插件包 |
|---|---|
| 认证/账号 | `phone-auth-plugin`、`wechat-auth-plugin`、`douyin-auth-plugin`、`customer-service-plugin` |
| 支付/资金 | `alipay-plugin`、`wechatpay-plugin`、`bill-pay-plugin`（代买单）、`installment-plugin`（分期）、`payment-schedule-plugin`、`recharge-card-plugin`、`vcash-pos-plugin`（门店收银）、`vcash-offline-plugin`（离线同步）、`invoice-plugin`、`invoice-pdf-plugin` |
| 分销/会员 | `distribution-plugin`、`member-level-plugin`、`points-mall-plugin`、`checkin-plugin`、`coupon-plugin`、`voucher-plugin` |
| 营销活动 | `flash-sale-plugin`、`group-buy-plugin`、`pre-sale-plugin`、`lottery-plugin`、`subscription-plugin`（周期购）、`shopping-circle-plugin`（种草圈） |
| 交易/售后 | `after-sales-plugin`、`order-timeout-plugin`、`sales-plugin`、`review-plugin`、`favorite-plugin`、`feedback-plugin` |
| 履约/配送 | `delivery-plugin`、`delivery-gateway-plugin`（达达/美团等配送商）、`logistics-plugin`、`logistics-api-plugin`（快递 100）、`pickup-plugin`、`campus-jianghu-plugin` |
| 商家/多店 | `merchant-plugin`、`marketplace-plugin`、`shop-plugin`、`shop-template-plugin`、`diy-plugin` |
| 装修/内容 | `shop-template-plugin`（风格模板库）、`diy-plugin`（DIY 商品/方案）、`live-streaming-plugin`、`tcm-clinic-plugin`（中医诊所 SSO） |
| 基础设施 | `oss-plugin`、`meilisearch-plugin`、`redis-stock-plugin`、`message-plugin`、`notification-plugin`、`operations-plugin`、`eco-plugin`、`telemetry-plugin`、`harden-plugin`、`graphiql-plugin` |
| 行业/其他 | `rental-plugin`、`pre-sale-plugin`、`product-survey-plugin`、`hotel` 相关（在 cjk 内） |

> 说明：上表只做定位。具体 resolver/service 名称请进包内 `src/index.ts` 或 `src/*.plugin.ts` 查看导出。

## 5. 跨插件协作关系

```
cjk-plugin（Channel / 租户 / 配置 / 配送档案）
   ├── campus-delivery-plugin   读渠道配置、写配送经济字段、挂订单流程
   ├── shop-plugin / shop-template / diy   读渠道装修字段
   ├── merchant-plugin / marketplace-plugin  商家与多店
   └── onebridge-plugin         跨境渠道（token / customFields / 权限）

订单链路：
OrderService → orderProcess（cjk 默认 + campus 门槛/守卫）
           → OrderPlacedEvent / OrderStateTransitionEvent
           → campus 配送单、after-sales、distribution 佣金、notification 通知
           → onebridge 跨境阶段事件（跨境渠道）
```

排查跨插件问题时，先看 `dev-config.ts` 的插件顺序，再看事件订阅（`subscribers/`）和 `configuration` 钩子，最后看 `orderOptions.process` 的组装顺序。
