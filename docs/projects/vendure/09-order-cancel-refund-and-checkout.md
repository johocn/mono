# 09 订单取消 / 退款 / 支付回调 / 结算页

> 最后核对时间：2026-12-20（对应改动：取消口径统一、微信回调多渠道结算、结算页续付与商品图渲染）
> 代码基线：后端 `d:\zhao\vendure`，C 端 `d:\zhao\waimai`（站点 `https://www.lindabang.cn/waimai/`）
> 用途：再遇到「取消不了 / 退款没到 / 已付被当未付 / 结算页按钮卡住 / 商品图不显示」直接看这篇，不必重扫仓库。

## 1. 状态机速查

**订单（Vendure 原生，`Order.state`）**

```
AddingItems → ArrangingPayment → PaymentAuthorized → PaymentSettled → (履约) → Delivered / Cancelled
```

- `PaymentAuthorized`：**已下单、支付未结算**。微信 JSAPI 的 `Payment` 在调起收银台时就已创建为 `Authorized`，所以这个状态**既可能是没付，也可能是付了但回调没结算**——不要一律当“未付款”。
- `PaymentSettled`：回调结算成功，订单才进入真正的“已付款”口径（退款只认这个状态）。

**支付（`Payment.state`）**：`Created → Authorized → Settled`，异常/取消走 `Cancelled`。
`OrderService.refundOrder` 在 `order.state` 为 `AddingItems/ArrangingPayment/PaymentAuthorized` 时直接返回 `RefundOrderStateError`——这是“退款失败”的常见根因。

## 2. 取消订单：三条路径

入口固定为 Shop 端 `cancelMyOrder(orderId)`：`packages/cjk-plugin/src/order/my-orders-shop.resolver.ts`

| 订单状态 | 走哪条 | 做什么 | 注意 |
|---|---|---|---|
| `Created` / `AddingItems` / `ArrangingPayment` | 未付款分支 | `orderService.cancelOrder` | 无资金动作 |
| `PaymentAuthorized` | 未付款分支（“已下单未结算”） | 逐笔 `paymentService.cancelPayment` → `orderService.cancelOrder` | 这里**不主动退款**：若该笔微信支付其实已扣款（回调还没到），由第 4 节的「回调兜底自动退款」+「顾客自助重发」补退 |
| `PaymentSettled` | `cancelPaidOrder` | `refundAllPaid` → 原路退款 → 取消订单 | COD 单退款需凭证门禁，失败会落 `hallStatus=refund_failed` |

`PaymentAuthorized` 分支还有两条硬前置：含酒店行的单走酒店专用退改；支付集合里出现 `Settled/Error` 一律拒绝自助取消。

## 3. 取消窗口：三处口径必须一致

“已付款能不能自助取消”由三处共同决定，**改任一处必须同步另外两处 + 补测试**，否则会出现“按钮能点、后端报错”或“后端能退、前端没入口”。

| 位置 | 文件 | 内容 |
|---|---|---|
| 后端前置校验 | `cjk-plugin/src/order/my-orders-shop.resolver.ts` | `PAID_CANCELLABLE_HALL_STATUSES`、`assertPaidCancelable` |
| 后端状态迁移守卫 | `campus-delivery-plugin/src/cancel-guard.process.ts` | `IN_FLIGHT_HALL_STATUSES`、`pickedUpAt`、第三方在途 |
| C 端按钮 | `waimai/src/pkg-order/pages/order-detail.vue` | `canCancel`（`IN_FLIGHT_HALL`） |

当前口径（2026-12-20 起）：**未取货即可自助取消**。

- 允许：`''`、`scheduled`、`pending_merchant`、`open`、`accepted`、`pending_dispatch`、`owned_pool`、`grabbed`、`owned_dispatched`
- 拒绝：`pickedUpAt` 有值、`deliveryStatus ∈ {in_progress, delivered}`、`thirdPartyState ∈ {accepted, pickup}` 或已有 `thirdPartyOrderId`、`hallStatus ∈ {third_party, merchant_delivering}`、`deliveredAt` 有值

取消成功后的副作用由 `hall.service.ts` 的 `Cancelled` 事件统一处理（脱厅、释放骑手任务），`ACTIVE_HALL_STATUSES` 已含 `grabbed`。

## 4. 微信支付回调与结算

文件：`packages/wechatpay-plugin/src/wechatpay.controller.ts`，日志 `scope=wechatpay.notify`。

1. 回调**不做 Host 解析**：用各渠道凭证试解（`collectCredentials`）得到 `matchedChannelIds`，再和 `order.channels` 取交集定位渠道。
2. **历史坑（已修）**：外卖单同时挂店铺渠道 + 默认渠道，且所有渠道共用同一商户号 → 交集有 2 个 → 一律 `AMBIGUOUS_CHANNEL` 500。后果是 **付款成功但订单永远停在 `PaymentAuthorized`**：既不能退款（`RefundOrderStateError`），超时自动取消还会把支付记录直接置 `Cancelled` 造成资损。
3. 现行规则：命中多个渠道时，若所有命中凭证 `appId + mchId` 完全一致（同一商户，资金归属无歧义），按订单自身渠道顺序取第一个归属渠道结算，并打 `AMBIGUOUS_CHANNEL_RESOLVED` 警告日志；只有商户不一致才继续拒绝。
4. 观测/排障：

```bash
sudo grep -a 'wechatpay.notify' /home/vendure/.pm2/logs/vendure-out.log | tail -20
# 关键字：AMBIGUOUS_CHANNEL（拒绝）、AMBIGUOUS_CHANNEL_RESOLVED（同商户放行）、ORDER_NOT_FOUND、
#         NO_AUTHORIZED_PAYMENT（无待结算支付）、AUTO_REFUND_DONE / EXISTS / FAILED / SKIPPED
```

```sql
-- 订单与支付状态对账
select o.id, o.code, o.state, o."customFieldsHallstatus" as hall,
       (select string_agg(p.method || ':' || p.state, ',') from payment p where p."orderId" = o.id) as pays
from "order" o order by o.id desc limit 20;
```

5. **「已取消但已收款」兜底自动退款（2026-12-20 上线）**：`settleOrderPayment` 找不到 `Authorized` 支付时不再直接丢弃。若订单已是 `Cancelled`，回调里已知微信**确实收了款**，于是调用 `WechatpayService.refundCancelledOrder()` 补退：
   - `out_refund_no` 固定为 `AUTO-<订单号>`，微信侧按该编号幂等，回调重投/顾客重复点击都只会命中同一笔退款；
   - 退款额 = `min(回调金额, 该笔支付金额, 支付金额 − 已退额度)`；凭证按支付记录自身的 `payment.method`（`wechatpay-jsapi/mp/h5` 的 appid 不同，取错方法会 401）；
   - 失败抛 `AUTO_REFUND_FAILED` 500，让微信按重试策略继续投递；成功后把结果写进 `payment.metadata.wechatRefund`（管理端可见，C 端据此隐藏入口）；
   - 日志关键字：`AUTO_REFUND_DONE` / `AUTO_REFUND_EXISTS` / `AUTO_REFUND_FAILED` / `AUTO_REFUND_SKIPPED`。
6. **顾客自助重发**：Shop mutation `wechatpayRequestOrderRefund(orderId: ID!)`（`wechatpay-shop.resolver.ts`）。仅本人订单、仅 `Cancelled` 状态可调，内部与兜底共用同一编号；返回 `success / processing / already / no_need / failed`。C 端入口：订单详情 `canRequestRefund` → 「再次发起退款」按钮，`payment.metadata.wechatRefund.status` 为 `success/processing` 时自动隐藏。
7. 遗留数据要人工处理：`order.state=Cancelled` 且 `payment.state=Cancelled` 但微信侧已扣款的单（历史资损），直接按 `AUTO-<订单号>` 补退；对账口径见上面的 SQL + 微信退款查询。

## 5. 结算页（checkout）交互约定

文件：`waimai/src/pkg-order/pages/checkout.vue`（`submitOrder` / `payCurrentOrder`），续付：`waimai/src/utils/resume-pay.ts`。

1. **按钮 loading 必须 `try/finally`**：`submitting`/`showLoading` 若写在 `try` 之后的平级代码里，`if (!ok) return` 这类提前返回会把按钮永久锁在「处理中」。历史 bug 即此。
2. **订单已在 `ArrangingPayment` 时不要重跑下单流程**：地址/配送/`transitionOrderToState` 只对 `AddingItems` 生效，重复调用会被后端拒绝。正确做法是走 `resumePay()`（内部 `campusResumePaymentOrder` 把订单重新设为活跃单再发起支付）。
3. **`pay.status` 语义**：`success`（已结算）/`pending`（收银台已调起，等回调）/`fail`（取消或失败）/`unpaid`。`fail` **不跳转、不写埋点成功**，留在结算页并刷新活跃单，让顾客可再次发起支付。
4. 支付取消后要 `getActiveOrder` 回填金额与状态，避免用本地旧值继续渲染。

## 6. uni-app H5 渲染约定（图片 / 尺寸）

1. **内联 `style` 里的 `rpx` 不会被编译**：构建只处理 `<style>` 块（rpx→rem），`:style="{ width: '104rpx' }"` 会作为非法 CSS 被浏览器丢弃。统一走 `waimai/src/components/VImage.vue` 的 `toPx()`（运行时 `uni.upx2px`），或把尺寸写进 class。
2. **商品图字段链路**：`activeOrder.lines[].featuredAsset.preview` → 兜底 `productVariant.featuredAsset.preview` → 再兜底 `productVariant.product.featuredAsset.preview`；`OrderLine.featuredAsset` 是下单时从商品主图落到订单行的列（`featuredAssetId`），历史单可能为空。
3. 结算页商品行：`.goods-line__img` 在 CSS 里固定 `104rpx`，不要只依赖内联样式；`waimai/src/api/fragments.ts` 的订单 fragment 已包含上述三级图片字段，新增页面复用即可。

## 7. 改动自检（复制到 PR 描述）

- [ ] 取消窗口三处（resolver / cancel-guard / `canCancel`）口径一致
- [ ] 涉及 `PaymentSettled` 的退款分支有单测，COD 有凭证门禁说明
- [ ] 改到「已取消订单补退款」时，`AUTO-<订单号>` 编号规则与 `payment.metadata.wechatRefund` 口径保持一致（`wechatpay.service.ts::refundCancelledOrder`）
- [ ] 结算页新增提前 `return` 的分支都在 `finally` 里复位 loading/`submitting`
- [ ] 新增尺寸/图片依赖 `VImage.toPx()` 或 CSS class，不用内联 rpx
- [ ] 线上验证：`shop-api` 200 + 一条真实订单走完取消链路 + 日志无 `AMBIGUOUS_CHANNEL`
