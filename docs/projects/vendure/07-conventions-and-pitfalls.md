# 07 约定与坑（动手前必读）

本篇只写“踩过、会再踩”的内容。每条都给出代码依据。

## 1. 自定义字段与数据库列

### 1.1 列名规则

Vendure 默认命名策略：**`customFields` + 字段名首字母大写、其余字母小写**。

| 字段名 | 实际列名 |
|---|---|
| `deliveryFee` | `customFieldsDeliveryfee` |
| `freeShippingThreshold` | `customFieldsFreeshippingthreshold` |
| `serviceRadiusMeters` | `customFieldsServiceradiusmeters` |
| `monthlySales` | `customFieldsMonthlysales` |
| `shopName` | `customFieldsShopname` |
| `businessHours` | `customFieldsBusinesshours` |
| `copiedFrom` | `customFieldsCopiedfrom` |

依据：`cjk-plugin/src/migrations/migrate-channel-econ-columns.ts`、`migrate-hotel-order-line-columns.ts`、`dev-server/migrations/1791960000000-add_order_line_copied_from.ts`。

### 1.2 `DB_SYNC=0` 时的硬约束

生产 PostgreSQL 关闭了自动同步（见 02 文档第 5 节）。此时：

1. 新增 `customFields` 字段 = 新增数据库列，**必须在服务启动前补列**。
2. 不要指望在 `OnApplicationBootstrap` 里补列：Vendure 启动阶段就会读取实体元数据/加载渠道，列不存在会直接崩。
3. 正确做法：写一个幂等迁移，随启动的 `runMigrations` 执行；或上线前手工 `ALTER TABLE`（本次渠道经济字段就是“迁移 + 手工补列”双保险）。

### 1.3 JSON 用 text

Vendure 3.6.4 没有 `type: 'json'` 自定义字段类型。装修配置这类结构化数据用 `text` 存序列化 JSON：

```ts
{ name: 'shopContent', type: 'text', public: true }
```

读取侧统一 `parseShopContent` / `mergePageConfig`（C 端 `templates/shared/schema.ts`、`utils/merge-config.ts`），不要在每个页面各写一套 `JSON.parse`。

## 2. 迁移规范

### 2.1 两种迁移位置

| 位置 | 适用 |
|---|---|
| `packages/dev-server/migrations/时间戳-名称.ts` | 全局、跨插件、订单/商品等核心表 |
| `<plugin>/src/migrations/*.ts`，并在插件 `providers` 注册 | 插件私有表/列（campus、onebridge、cjk 都有） |

启动时 `runMigrations(devConfig)` 先执行全局迁移；插件迁移作为 provider 由 Vendure 收集执行。

### 2.2 必须幂等

现网迁移可能被重复执行（多环境、手工跑过、启动重试）。参考 `migrate-channel-econ-columns.ts` 的写法：

```ts
const hasColumn = async (runner, table, column) => { /* information_schema / pragma 查询 */ };
if (!(await hasColumn(queryRunner, 'channel', COL))) {
    await queryRunner.query(`ALTER TABLE "channel" ADD COLUMN "${COL}" integer`);
}
```

或使用 `ADD COLUMN IF NOT EXISTS`（PostgreSQL）。同时兼容 MySQL 时写分支判断（`queryRunner.connection.options.type`）。

### 2.3 迁移与实体同步

- 新增实体：在插件 `entities: [...]` 注册，同时写建表迁移。
- 新增列：先改实体/customFields，再写迁移。
- 改完跑一次 `migrations-coverage.spec.ts`（campus）或对应包测试，避免“代码有字段、库里没列”。

### 2.4 本 fork 的 `Order.shippingAddress` 是列，不是 relation

`packages/core/src/entity/order/order.entity.ts` 里它是 `@Column('simple-json')`。因此：

- **禁止**写 `find({ relations: ['shippingAddress'] })` 或 QueryBuilder `leftJoin('order.shippingAddress', ...)`，运行时会抛
  `EntityPropertyNotFoundError: Property "shippingAddress" was not found in "Order"`；
- 列本身随 `find`/`findOne` 默认返回，直接 `order.shippingAddress?.phone` 取值即可；
- 2026-12 曾因此让骑手端「导航去取货 / 全程导航 / 联系顾客」全部失败（`rider-ops.service.ts::riderNav`、`rider-task.service.ts::customerContact`），
  回归用例见 `rider-task-extra.spec.ts`。

## 3. 插件注册顺序

顺序不是审美问题，是行为覆盖问题。已证实的约束：

| 约束 | 原因 |
|---|---|
| `LogisticsPlugin` 在 `MarketplacePlugin` 之后 | 两者都设置 `stockLocationStrategy`，后注册生效 |
| `DeliveryGatewayPlugin` 在 `LogisticsPlugin` 之后 | 依赖物流策略已就绪 |
| `RelaxArrangingPaymentGuardPlugin` 在 Marketplace/Logistics 之后、`DisableSellerSplitPlugin` 之前 | 只替换默认订单流程，不影响自定义流程 |
| `DisableSellerSplitPlugin` 必须最后 | 覆盖 Marketplace 的 `orderSellerStrategy`，防止租户订单被拆成幽灵配送子单 |
| `DiyPlugin` 在价格策略设置之后 | Diy 的价格包装器要委托原策略 |
| `WechatpayPlugin` 无条件注册 | 曾因按 env 条件加载导致生产缺支付方式；现由渠道 `payConfig` 决定可用性 |

经验：新增插件若在 `configuration` 里改全局策略（订单流程、库存策略、价格策略、权限），先全文搜索 `config.orderOptions` / `stockLocationStrategy` / `orderItemPriceCalculationStrategy`，确认自己应该排在谁后面。

## 4. 鉴权与权限

1. **admin resolver 必须写 `@Allow`**。Vendure 的 `PermissionGuard` 在无 `@Allow` 时拿到空权限列表会直接放行，等于匿名可访问。历史漏洞见 `docs/vendure-hardening-plan.md`。
2. **GraphQL 未认证时 HTTP 仍是 200**。必须读 `errors[].extensions.code`：
   - `UNAUTHORIZED`：登录态失效；
   - `FORBIDDEN`：本 fork 里“无会话”和“权限不足”都可能返回，需再用 `me` 探测区分。
   两端 client 都已实现（`vshop/src/api/client.ts`、`web-admin/src/apis/client.ts`），新代码不要只看 `response.status`。
3. **`vendure-token` 是渠道 token，不是登录 token**。登录态用 `Authorization: Bearer` 或 Cookie。
4. **`COOKIE_SECRET` 必填且 ≥32 字符**，否则拒绝启动；生产禁止回落默认值。
5. **Cookie 名分离**：`vshop_sid`（C 端）/ `vadmin_sid`（后台），不要合并。
6. **写请求受 CSRF 守卫**：跨站 `Origin` 会被 403 `CSRF_BLOCKED`。新站点上线要把 origin 加进 `CSRF_ALLOWED_ORIGINS`。
7. **登录限速**：IP + 账号，5 次失败 / 15 分钟，进程内计数；多实例部署时该限速不共享。

## 5. 多租户

- 业务代码里优先用 `ctx.channel`，不要信任前端传来的 `channelId`；需要按渠道过滤订单时走 `order_channels_channel` 关联（见 `cjk-plugin/src/picking/pick-batch.service.ts` 注释）。
- 公开查询（`shopChannels`、`shopDiscovery`）只对“当前已解析渠道”返回 token，其余为 `null`，避免一次公开请求泄露全部渠道 token。
- **空 `vendure-token` 会静默落到默认渠道**，这是 C 端最隐蔽的 bug 来源。前端有租户闸门；后端新公开接口如果依赖渠道，要显式校验 `ctx.channel` 是否为预期渠道。
- 域名解析有缓存（前端 `sessionStorage`），换域名/换绑定后需要清缓存或换 key。
- 平台主域与独立租户域名的行为不同：前者进 `platformMode` 聚合首页，后者只展示本店。改首页逻辑先确认当前处于哪种模式。
- **骑手身份与自营单是跨渠道的**：自营池按渠道聚合、订单常落在营业渠道，而骑手 `Customer` 可能只在默认渠道。
  骑手端接口（`campusRiderNav`/`campusRiderCustomerContact`/`campusMyTasks`/接自营单）不能只用 `ctx.channelId` 查订单或顾客，
  否则前端 token 回落到默认渠道时会误判 `Forbidden`（表现为导航/联系顾客/接自营单全部不可用）。做法：先按当前渠道查，查不到再跨渠道直查，
  归属统一由 `deliveryStaffId` 校验（见 `rider-task.service.ts::findOrderAnyChannel`、`rider.service.ts::requireCustomer`）。
- **订单同时挂「下单渠道 + 默认渠道」，默认渠道会与所有卖家共享活跃订单/购物车**（2026-12-24 生产取证）：
  `ChannelService.assignToCurrentChannel`（core 原生行为，`packages/core/src/service/services/channel.service.ts`）给 ChannelAware 实体赋渠道时写的是 `unique([ctx.channelId, 默认渠道])`；`OrderService.create` 用它建单，于是每个卖家渠道订单在 `order_channels_channel` 里都有「卖家渠道 + 默认渠道」两条记录。
  `getActiveOrderForUser` / `DefaultActiveOrderStrategy.determineActiveOrder` / `ActiveOrderService.getOrderFromContext` 按 `channel.id = ctx.channelId` 过滤时，默认渠道会命中**所有**卖家订单 → 同一登录态在默认渠道与卖家渠道间切换共享同一个 activeOrder，同款 variant 跨渠道加购会合并成一行并按当前请求渠道重算价格（实测 t21 1 元 ↔ 默认渠道 25 元互相污染）；不同卖家渠道之间天然隔离（订单只含自己 + 默认）。
  **不要**改 `assignToCurrentChannel` 全局去掉默认渠道（商品/客户/支付方式等依赖默认渠道做平台侧可见性），也**不要**去掉订单的默认渠道归属（默认渠道视角的订单查询 `findOne`/`findAll`/`myOrders`/`order(id)` 与微信支付回调按 `order.channels` 交集定位渠道都建立在订单含默认渠道之上）。
  正确修法：活跃订单解析按「下单渠道」严格匹配——卖家渠道照旧按 channel 命中；默认渠道只认「仅属于默认渠道」的订单（`OrderService.findActiveOrderInChannel` 的 `applyDefaultChannelExclusiveGuard`，2026-12-24 修复）；`SessionService.createNewAuthenticatedSession` 的 guestOrder 也要走同一判定。平台购物车每组独立 `channelToken`（`getChannelClient`）是第二道保险，两者缺一不可。

## 6. 订单与支付

1. **`rawBody: true` 不可去掉**。微信支付 V3 回调验签基于原始报文字节，`JSON.stringify` 往返会因空白差异导致验签失败。
2. **支付状态机被放宽**：`RelaxArrangingPaymentGuardPlugin` 允许无顾客/无配送方式进入 `ArrangingPayment`；C 端 `payment.vue` 的 `PAYABLE_STATES` 含 `AddingItems` 并自行 transition。改订单流程时不要只改后端。
3. **Marketplace 会拆子单**：`DisableSellerSplitPlugin` 已强制恢复 `DefaultOrderSellerStrategy`。如果发现“一单变两单”，先确认这个插件是否还在最后。
4. **回调必须幂等**：支付回调、退款重试、超时补偿都可能重复触发。参考 `order-timeout-plugin` 的补偿字段（`customFieldstimeoutcompensatedat` 等）与 campus 的 `compensation-task`。
5. **售后有送达门槛**：`AfterSalesPlugin` 配置 `requireOrderCustomField: { field: 'deliveryStatus', value: 'delivered' }`，外卖单未送达不能售后；普通快递/自提单无配送档案会自动放行。
6. **支付回调路由**：微信按 `WECHATPAY_CALLBACK_METHOD_MAP` 从回调 Host 映射 PaymentMethod code；新增站点要同步维护。
7. **取消/退款口径三处联动**：`cjk-plugin/src/order/my-orders-shop.resolver.ts`（`PAID_CANCELLABLE_HALL_STATUSES`）、`campus-delivery-plugin/src/cancel-guard.process.ts`、C 端 `order-detail.vue` 的 `canCancel` 必须同口径（当前：未取货即可取消），改一处不同步会出现「按钮能点、后端拒绝」。详见 [09 文档](./09-order-cancel-refund-and-checkout.md)。
8. **微信回调多渠道歧义会吞掉整笔订单**：渠道共用商户号时，交集多个渠道曾被一律 `AMBIGUOUS_CHANNEL` 拒绝，导致付款成功却永远停在 `PaymentAuthorized`（无法退款/取消）。同商户（appId+mchId 一致）按订单首个渠道结算并打 `AMBIGUOUS_CHANNEL_RESOLVED`。详见 [09 文档](./09-order-cancel-refund-and-checkout.md#4-微信支付回调与结算)。
9. **骑手白跑要补偿，但金额必须按「已取货」判定**：客户在骑手取货后取消，骑手确实白跑，主流平台（美团/饿了么/达达）都按「已取货未送达」给补偿。`campus-delivery-plugin/src/cancel-compensation.service.ts` 的 `resolveCancelStage()` 只看 `deliveryStatus`（`in_progress`=已取货才赔，`assigned` 未取货不赔），`settle()` 幂等（`rider_earning` 以 `orderId+type` 唯一，重复事件不重复入账），补偿金额写 `type=compensation` 而不是混进配送费。坑：`OrderEvent` 里 `shippingWithTax` 在 `cancelShipping()` 之后已被清零，金额要回读 `shipping_line.listPrice`，否则补偿恒为 0。开关与每日封顶走后台「履约参数 → 取消补偿」（`cancelCompensationEnabled` / `cancelCompensationDailyCap`），冲正用 `adminAdjustBalance` + `remark=sandbox-rollback:<原因>`。

## 7. 定时任务与多实例

- 生产是 pm2 **单进程**，所以 `schedulerOptions.runTasksInWorkerOnly = false`。如果改成多进程/集群，要重新评估：同一任务会被每个进程各跑一次。
- `RUN_JOB_QUEUE=1` 才启动 JobQueue 消费者；漏设会导致队列任务堆积。
- campus 的冷却/限频/去重依赖 `CAMPUS_DEDUPE_DRIVER`：
  - 单实例可用 `memory`；
  - 多实例必须 `db` 或 `redis`，否则去重失效；
  - `CAMPUS_INSTANCE_COUNT` 扩容时同步修改。
- 关键任务有 advisory lock / job lock（`campus-job-locks.spec.ts`、`advisory-lock.ts`），新增任务照抄锁模式，避免重复执行。

## 8. GraphQL 限制

| 限制 | 值 | 位置 |
|---|---|---|
| 查询深度 | 默认 12（`GRAPHQL_MAX_DEPTH` 可调） | `dev-server/graphql-depth-limit.ts` |
| 生产复杂度 | 9500 | `HardenPlugin.init({ maxQueryComplexity: 9500, apiMode: 'prod' })` |
| 生产 introspection/playground | 关闭 | `IS_PROD` 分支 |
| 开发 Playground | 开启 | 非生产 |

C 端大首页查询容易触发复杂度上限。优化顺序：减少嵌套字段 → 拆查询 → 分页/懒加载，而不是直接调高上限。

## 9. 前端坑

1. **构建模式决定 API 域名**：`build:h5` → e.joho.cn，`build:h5:lindabang` → www.lindabang.cn。发错站点必炸，构建后跑 `verify:h5:lindabang`。
2. **租户闸门不能绕过**：页面首屏请求必须等 `tenantStore.token` 就绪，否则会拿到默认渠道数据。
3. **H5 与小程序能力不同**：H5 可 `<component :is>` 动态模板，小程序只能 `v-if` 静态链。新增模板两处都改。
4. **GraphQL 错误是 200**：统一看 `errors[].extensions.code`，不要只看 HTTP 状态。
5. **超时要显式传**：支付/下单用 `PAYMENT_REQUEST_TIMEOUT_MS`，普通请求默认 15s；不要写无限等待。
6. **后台部署路径固定 `/guanli/`**：改 base 要同步 `src/manifest.json` 的 `h5.router.base` 与 Nginx。
7. **环境变量只认 `VITE_`**：没前缀不会进产物；密钥禁止进前端，提交前跑 `npm run check:secrets`。
8. **条件编译**：跨端代码用 `// #ifdef H5` / `// #ifndef H5`，不要用 `window` 直接判断（小程序会报错）。
9. **骑手端跨端能力必须走适配层**：导航、定位、拨号统一走 `waimai/src/modules/nav/`（`planNav/planFullNav/planCall` + `executeNavPlan/executeCallAction` + `locateRider`），页面禁止直接 `window.location.href`、裸 `uni.makePhoneCall` 或 `uni.getLocation`。小程序用 `wx.openLocation`/`uni.openLocation`，H5 微信内优先腾讯 URI，手机浏览器走高德 URI，桌面复制地址；拨号在小程序/App 走系统拨号，H5 手机端可短信，桌面只复制。
10. **部署替换 hash 资源会让旧页面白屏**：用户停留在旧 index.html 时，点路由会 `import` 已删除的旧 chunk，报 `Failed to fetch dynamically imported module`。发布脚本已保留线上旧 `assets` 7 天，并写入 `version.json` 供页面提示刷新；排查该报错先看服务器上旧 chunk 是否还在，不要先怀疑业务代码。
11. **骑手信用分只影响「接新单」**：`rider.service.ts` 拆分两个守卫——`requireApprovedRider`（仅审核态，用于在途任务/导航/路线/联系顾客/取货送达/转单/钱包/大厅只读）与 `assertApprovedRider`（审核态 + 信用分≥60 + 合规未阻断，仅用于抢单/批量接单/接自营单/预约接力/上线）。新增骑手接口时按此口径选守卫，扣分不得导致已接订单无法送达。
12. **校外直送必须标点**：校内单靠楼栋坐标导航；校外（R3）没有楼栋，坐标来自顾客下单时标注——`campusSetDeliveryTarget(lat, lng)` 写入 activeOrder `customFields.lat/lng`（gcj02），`riderNav` 在无楼栋坐标时用订单坐标兜底。**未标注不阻断下单**：结算页黄色提示 + 提交前二次确认，骑手端降级为「复制收货地址」，不要报「未配置地图 Key」。换收货地址必须清空已标点，否则会把骑手导到上一个地址。详见 [10 文档](./10-delivery-address-and-coordinates.md)。**楼栋本身没配经纬度时**（2026-12-21 生产 channel 22 的 `campus_building` 多栋 `lat/lng` 为空）`riderNav` 的 `buildingLat/Lng` 也会是 null：R1/R2 第二段、R3 全程导航的客户坐标就会丢。前端在 `rider-delivering.vue` 的 `withGeocodedTarget` 用 `buildingDetail` 反查一次腾讯 geocoder 兜底；根治仍是后台把楼栋坐标补齐。
13. **H5 地图选点依赖 Key**：`LocationPicker` 使用 uni-app `map` 组件，H5 底图 key 由 `main.ts` 注入 `__uniConfig.qqMapKey`（来自 `VITE_QQMAP_KEY`）；初始中心用 `forwardGeocode(收货地址)` 解析，失败回退定位。小程序/App 用原生 `map` 点击取点。详见 [10 文档](./10-delivery-address-and-coordinates.md#4-坐标标点组件h5-地图)。
14. **内联 style 的 rpx 在 H5 不生效**：构建只把 `<style>` 里的 rpx 编译成 rem，`:style="{ width: '104rpx' }"` 会被浏览器当非法值丢弃（图片空白/尺寸错乱）。统一走 `waimai/src/components/VImage.vue` 的 `toPx()`（运行时 `uni.upx2px`）或把尺寸写进 class。
15. **结算页按钮卡「处理中」= 提前 return 没复位 loading**：`submitting`/`showLoading` 必须放在 `try/finally`；订单已在 `ArrangingPayment` 时要走 `resumePay()` 续付，不要重跑地址/配送/transition。详见 [09 文档](./09-order-cancel-refund-and-checkout.md#5-结算页checkout交互约定)。
16. **骑手大厅「只看到接力预约」≠ 接单权限坏了**：自营池（`hallStatus=owned_pool`）与在途单（`owned_dispatched`）是两套数据——骑手把自己的自营单接走后池子就是空的，单子只在 `campusMyTasks` 里（前端「进行中任务」卡）。排查顺序：① 查库 `select "customFieldsHallstatus", count(*) from "order" group by 1`；② 用当事人 session 打 `campusOwnedPoolAll`（空=池子确实没单）与 `campusMyTasks`（有 `owned_dispatched`=货已在手上）。**双角色门禁**：自营单未送到交接点前不展示别人的接力单，只保留本人已预约的接力单，并提示「先送完手上的自营单」；不要用改接口权限的方式"修"这个现象。`rider-home.vue` 大厅顺序固定为 自营任务 → 接力预约 → 第二段大厅。
17. **「接自营单要等 5 分钟」= 商户确认超时转池，不是故障**：`CampusFulfillmentConfig.selfDeliverEnabled`（默认 true）+ `selfDeliverTimeoutMinutes`（1–240，默认 5）决定客户下单后的去向——`true`：R1 先 `pending_merchant`，商户自行配送到交接点/客户地址，超时仍未接单才转 `owned_pool`（或第二段大厅）；`false`：R1 支付成功直接写 `owned_pool` 且 `deliveryPlan='owned'`，客户下单立刻上接单大厅。R2 仍要先过商户出餐闸门，开关只改超时时限（`selfDeliverTimeoutMinutes ?? merchantAcceptMinutes`）。入口：后台「履约参数 → 商户配送方式」（`campusUpdateConfig` 的 `selfDeliverEnabled` / `selfDeliverTimeoutMinutes`）。排查「骑手大厅没单」先看这个开关再看 `hallStatus` 分布，不要靠改 `merchantAcceptMinutes` 冒充「立即上架」。
18. **预约接力看板只给「租户已接单」的单**：`relay-reservation.service.ts` 的 `PRE_HANDOVER_STATUSES = accepted / merchant_delivering / third_party / owned_dispatched`，刻意不含 `scheduled` / `pending_merchant`——客户刚下单、租户还没接单时，第二段骑手看不到预约机会。要调整候选范围只改这一个常量（`reserve()` 与看板同源）。
19. **订单时间线与状态文案必须状态驱动**：`order-fulfillment.service.ts`（后端投影，跟踪页 / `campusFulfillmentSnapshot` 用）与 `waimai/src/utils/timeline.ts`（详情页用）都按 `hallStatus` + `deliveryPlan` 生成节点，`done` 只表达已发生的事实：`pending_merchant` 不能把「商家接单」打勾，`owned_pool` 不能出现「商家接单」节点（商户并未自送）。`deliveryStatus` / `assignedAt` 在同一单上先后属于第一段自营骑手与第二段传信者，只有 `hallStatus ∈ open/grabbed/delivered` 时才归第二段。R1/R2 恒两段（第一段承运方文案按 `deliveryPlan` 切换，第二段固定传信者），R3/R5 一段到底；改文案必须两处同步，否则详情页与跟踪页打架。
20. **骑手导航/定位只许走 `waimai/src/modules/nav/`**：跨端导航（H5/微信内/微信小程序/其他小程序/App）、坐标纠偏、定位兜底、位置上报全部收口在这个目录，页面**不得**再直接调 `uni.getLocation` / `wx.openLocation` / `window.location.href`。改导航只动这里，不再牵连任务页/大厅。模块出口 `index.ts` 按 `coords → env → plan → exec → locate → report → route` 分层：纯函数（计划、纠偏、降级链）必须有单测（`tests/rider-nav-phone.spec.ts`、`tests/nav-locate.spec.ts`、`tests/rider-nav.spec.ts`），平台 API 只出现在 `exec.ts` / `locate.ts` / `report.ts` 且都做 `typeof` 守卫。
21. **单点导航也必须传骑手起点（origin）**：`planNav(env, point, { key, origin })` 的 `origin` 是必填参数（取不到传 `null`），高德 URI 带 `from=lng,lat,name`、腾讯带 `from/fromcoord`、复制文案带「从：…」。H5 不传起点时由设备自行定位，而微信内恰好是「定位失败」重灾区——历史现象「第一段/全程导航都定位不到骑手」就是同一根因。定位本身走 `locateRider()` 五级兜底：本机缓存（2 分钟）→ 微信 JS-SDK → 浏览器 geolocation（**wgs84 必须按 GCJ02 纠偏**，否则偏 100~700m）→ `uni/wx.getLocation`（拒绝时 `promptLocationSetting()` 给 openSetting 引导）→ 后端最后上报 `customFields.riderLat/riderLng` → 交接点/店铺坐标（`approximate=true`，UI 提示核对）。全链路有总预算（默认 4s，导航入口 3s），耗尽即降级为复制地址，不允许白屏或无限等。
22. **H5 的 `window.uni` 只有 4 个跳转方法，不能当完整 uni 运行时**：生产实测 `window.uni` 仅 `navigateTo/reLaunch/redirectTo/switchTab`，`makePhoneCall/sendSms/setClipboardData/getLocation/getStorageSync/setStorageSync` 全为 `undefined`（uni-app H5 把完整 API 编译进模块内部，只有裸 `uni` 能用；`globalThis.uni` 是残缺 shim）。因此 `modules/nav` 统一走 `platform.ts`：H5（含微信内 H5）用 `localStorage` / `navigator.clipboard` / `tel:` / `sms:` / `navigator.geolocation`；非 H5（小程序/App）才用 `uni` 运行时（`#ifndef H5` + `typeof uni` 守卫）。历史故障：H5 点联系顾客拨号/复制报「获取联系方式失败」、`nav_origin_v1` 缓存永不写入、`uni.getLocation` 兜底空转、缺坐标复制地址失败。另：全程导航腾讯 URI 必须 `type=ride`（不是 `type=drive`）；起点近似锚点按 `resolveNavAnchor` 分流（接力第二段交接点优先、第一段/直达店铺优先）；单点导航与全程导航都要 `withGeocodedTarget`；`privacy.resolve` 用订单所属渠道而非 `ctx.channelId`。
23. **微信内 H5 定位必须复用结算页 `utils/geo.ts::getCurrentPosition`（含腾讯 IP 粗定位兜底）**：微信内 `navigator.geolocation` 常被拒，旧导航链路只有 JS-SDK + 浏览器 geolocation，导致「导航去取货/全程导航」取不到骑手起点；uni-h5 的 `uni.getLocation` 在 geolocation 失败后会走 `apis.map.qq.com/ws/location/v1/ip` JSONP 返回城市级粗坐标，精度差但可用。现 `locateRider` H5 `geo` provider 直接调 `getCurrentPosition(false)`，与首页距离排序/首页就近楼栋/结算页自动定位共享 `geo_position_v1` 缓存与 in-flight 请求；H5 预算 12s/13~14s。外卖首页 `autoPickNearestTarget` 按定位跨分区就近选楼栋写 `delivery_target`（`auto:true` + `channelToken`），`manual:true` 手动选择不覆盖；渠道解析优先 `delivery_target.channelToken` → `lastStoreToken()`（`waimai_last_store_token`）→ `tenantStore.token` → 首个营业店铺 `channelToken`。首页楼栋弹层「重新定位」走 `getCurrentPositionDetailed(true)` 并返回失败原因：`denied` 弹「定位权限被拒绝」，提供「手动选择」（打开楼栋弹层）与「去授权」（小程序 `uni.openSetting` 授权后自动重试；H5 展示微信/浏览器开启步骤后重试）；非 denied 弹「定位失败」可重试或手动选。注意 `uni.showModal`/`uni.showToast` 的 z-index 是 999，低于 `target-mask` 的 1000，弹窗前必须先关闭楼栋弹层，否则按钮被遮罩挡住无法点击。首页 `onShow` 可能早于 `load()`：校园定位/楼栋查询必须等店铺列表 `channelToken` 就绪（`storesReady` + `ensureCampusChannelToken`），禁止用空 token 查默认渠道校园数据（会查到默认渠道测试校区/楼栋或空数据，表现为「结算新增地址定位有效、首页左上角定位失败」）。
24. **vshop 主站（`https://www.lindabang.cn/#/`）平台首页 H5 定位也必须走 `uni.getLocation` + `qqMapKey` 注入**：`usePlatformLocation.ts` H5 旧实现只有微信 JS-SDK + `navigator.geolocation`，微信内被拒即失败，没有外卖结算页的腾讯 IP 粗定位兜底。现 H5 `probePosition`：微信 JS-SDK 5s → `uni.getLocation({type:'gcj02', isHighAccuracy:true, highAccuracyExpireTime:≤6000})`（uni-h5 内部浏览器定位失败/被拒后请求 `apis.map.qq.com/ws/location/v1/ip` JSONP，外层预算 12s）；`vshop/src/main.ts` 必须把 `VITE_QQMAP_KEY` 注入 `window.__uniConfig.qqMapKey` 与 `sdkConfigs.maps.qqmap`（`.env.lindabang`/`.env.production` 配置），否则 `getMapInfo().type` 为空不会走 IP 兜底。不要再按 `vshop:platform:geo-denied-at` 做 24h 自动定位冷却，否则旧用户即使修复后也不会自动重试。
25. **跨渠道按单号查订单不能用 `orderByCode`，也不能在跨渠道查询里选 `shippingLines.shippingMethod`**：`orderByCode` 按 `ctx.channelId` 过滤，批量结算「全部结算」生成的各店订单用当前渠道 token 查会 FORBIDDEN/查不到；而 core 的 `ShippingLineEntityResolver.shippingMethod` 内部 `shippingMethodService.findOne(ctx, id)` 也按当前渠道过滤，跨渠道查订单时选到该字段会报 `Cannot return null for non-nullable field ShippingLine.shippingMethod`（`myOrdersAcrossChannels` 同理）。做法：后端 cjk-plugin 新增 `myOrderByCode(code)`（按顾客维度跨全部渠道查 + 归属校验 + 回填 `channelCode/channelName`）；前端支付结果页轮询用 `getMyOrderByCode` 的**轻量选择集**（只取 `id/code/state/total/channelCode/channelName/lines{...}`，不取 shippingLines），需要完整详情时用返回的 `channelCode` 换渠道 token 走 `getOrderByCodeInChannel`（`order-detail.vue` 已按此回退）。2026-12-24 生产验证：两店批量结算 → 余额支付 → 结果页两单均「已支付」→ 跨店详情正常打开。
26. **支付方式「渠道挂载」≠「租户可用」，档案控制由 `resolvePaymentMethodsForChannel` 前端过滤**：`payment_method` 挂到渠道后 `eligiblePaymentMethods` 会返回全部渠道可用方法；默认只开通微信支付由全局兜底档案 `wechatpay-global`(methods `23/24/27`) 表达，租户默认档案 `isTenantDefault=true` 优先。任何结算/续付/跑腿入口都必须先按 `resolvePaymentMethodsForChannel`（或商品级 `eligiblePaymentMethodsByProfile`）过滤，再走 `filterWechatMethodsForRuntime` 兜底链（小程序 `wechatpay-mp` → 微信内 H5 `wechatpay-jsapi` → `wechatpay-h5`）。**微信支付 `addPaymentToOrder` 返回 `PaymentAuthorized` 不是支付成功**，必须调起 `wx.requestPayment` / `WeixinJSBridge` / H5 跳转，再由结果页轮询 `PaymentSettled`；余额支付无第三方回调，必须 `PaymentSettled` 才算成功。COD（`cash-on-delivery`）与余额（`balance-pay`）只在租户支付档案包含时展示。

## 10. 代码约定

- **API 分层**：页面不直接拼 GraphQL。C 端放 `src/api/queries|mutations`，后台放 `src/apis/*.ts`。
- **金额单位**：后端/接口链路大量使用“分”；展示层用 `src/utils/format.ts` / `shopDisplay.ts` 转元，不要在页面里手写 `/100`。
- **纯函数优先**：优惠计算、装修合并、距离/排序等写成纯函数并补 vitest（现有 `utils/*.test.ts` 是范例）。
- **i18n**：后台菜单用 `menu.*` key，C 端文案走 `vue-i18n`；硬编码中文只应出现在注释或兜底。
- **权限点集中定义**：campus 在 `src/permissions.ts`，cjk 在 `tenant-permissions.ts` / `pickup-permissions.ts`；不要散落字符串。
- **迁移与实体同改**：任何 schema 变更都要有对应迁移，并考虑 `DB_SYNC=0`。
- **生产日志**：生产 `LogLevel.Info`，不要用 `console.log` 打业务细节；调试用 `Logger` 并带 `loggerCtx`。

## 11. 改动前检查清单

```
[ ] 改的是插件还是 dev-server？业务代码不要写进 dev-server
[ ] 新增 customFields 是否有迁移？DB_SYNC=0 时列是否已存在？
[ ] 新增 admin resolver 是否写了 @Allow 权限？
[ ] 插件注册顺序是否影响全局策略（订单/库存/价格/权限）？
[ ] 新增定时任务是否幂等、是否加锁、多实例是否安全？
[ ] 前端是否用对构建模式？tenant token 是否就绪？
[ ] 后台新页面是否注册 pages.json + menus.ts + 权限点？
[ ] 是否补了对应单测（*.spec.ts / *.test.ts）？
[ ] 是否跑了相关包的 test/build？产物是否包含新包？
[ ] 是否误提交密钥、构建产物、临时脚本？
```
