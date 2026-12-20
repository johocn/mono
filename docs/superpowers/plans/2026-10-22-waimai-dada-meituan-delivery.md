# waimai 接入外部快递（美团/达达）+ 自营快递（R1–R5 履约矩阵）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在已有 R1–R5 履约矩阵上，为 waimai 接入「自营快递 / 外部快递（美团、达达）」，覆盖「商户 → 校园交接点 → 拾光传信者 / 直送学生 / 到店自取」，保留商户自送，全部可配置、可回退。**R6 取消，不实现。**

**Architecture:** 复用 `delivery-gateway-plugin` 的 Provider 机制（达达已实现，新增美团 Provider + 签名/回调）；`campus-delivery-plugin` 只依赖字符串 token（`DeliveryGatewayService` / `DeliveryStatusSink`）做懒解析，双向无编译依赖。路线矩阵用纯函数 `route-matrix.ts` 把「路线 R1–R5 × 店铺配置」解析为 `RoutePlan`，订单落库 `customFields.deliveryPlan` 快照，后续状态机全按快照走，配置变更不影响在途订单。派单策略按路线分为三套独立处理器（商户接单池 / 外部快递 API 推送 / 抢单大厅）。

**Tech Stack:** Vendure 3.6.4（TypeORM / GraphQL / NestJS）、vitest、uni-app（waimai C 端）、uni-app 风格 web-admin、pnpm workspace。

---

## 0. 事实基线（不要改，按此实现）

### 0.0 配送方案说明（先看这段；面向商户，不涉及代码）

**术语（全文统一，不再使用「平台运力」）**

| 术语 | 指谁 | 代码值 |
|---|---|---|
| 商户 | 商家自己送 | `merchant` |
| 自营快递 | 外卖网站运营者自己的配送队伍 | `owned` |
| 外部快递 | 美团 / 达达（具体哪家由运营中心派单时选） | `external` + provider |
| 传信者 | 拾光传信者 | `campus` |
| 学生 | 收餐 / 到店自取 | — |

**核心规则：一条路线有没有「二次接力」，由路线编号决定，商户不能改。**

| 路线 | 第一段 | 第二段 | 是否二次接力 | 商户可配置的项 |
|---|---|---|---|---|
| R1 商户送校园点 · 拾光传信者接力 | 商户 / 自营快递送到**校园交接点** | 拾光传信者接力上楼 | **有（固定）** | 第一段：商户 / 自营快递；校园交接点 |
| R2 外部快递送校园点 · 拾光传信者接力 | 外部快递送到**校园交接点** | 拾光传信者接力送达 | **有（固定）** | 仅开通/关闭 + 校园交接点 |
| R3 拾光传信者直送 · 一段到底 | 拾光传信者 / 自营快递 / 外部快递 | — | **无** | 第一段：拾光传信者 / 自营快递 / 外部快递 |
| R4 到店自取 | 学生到店 | — | **无** | 仅开通/关闭 |
| R5 跑腿代取 | 拾光传信者按取送点跑腿 | — | **无** | 仅开通/关闭 |

**接单方式（也由路线决定）**

| 路线 | 派单策略 |
|---|---|
| R1 | 配送单进**商户接单池**：商户先接 → 商户送校园交接点；商户超时未接 → 自动转**自营快递**接单并送校园交接点；到点后拾光传信者接力 |
| R2 | 订单**直接 API 推送外部快递**（运营中心推送时选美团或达达）→ 送校园交接点 → 拾光传信者接力 |
| R3 | 进**抢单大厅**：拾光传信者抢单，或自营快递接单 → 直送学生；运力不足时由运营中心转推外部快递 |
| R4 | 无需派单（学生到店核销） |
| R5 | 沿用现有跑腿派单 |

**商户只需记住四句话**

1. 有二次接力的只有 **R1、R2**；**R3 / R4 / R5 一段到底**。接力与否是路线属性，不是「配送方式」选项。
2. 商户能选第一段的只有 **R1（商户 / 自营快递）** 和 **R3（拾光传信者 / 自营快递 / 外部快递）**；R2 固定外部快递，不用选。
3. **美团还是达达，商户不用选**，由运营中心在派单/推送时决定。
4. 只有 **R1、R2** 需要配置**校园交接点**（外卖送到这里，再由拾光传信者接力）。

**运力不足、推送失败怎么办**

| 路线 | 回落行为 |
|---|---|
| R1 | 商户超时 → 自营快递；自营快递仍无人接 → 运营中心转派外部快递；再失败 → 回拾光传信者到档口取餐直送 |
| R2 | 当前外部快递推送失败 → 运营中心改推另一家外部快递；仍失败 → 回拾光传信者到档口取餐直送 |
| R3 | 拾光传信者/自营接单不足 → 运营中心转推外部快递；外部失败 → 回抢单大厅 |

订单在下单时固化一份履约快照（路线 + 第一段承运 + 外部快递 provider + 交接点坐标 + 交接方式），后台之后改配置**不影响在途订单**。

**配置页呈现原则（e.joho.cn/guanli/#/pages/campus/config 的「配送方式」区块）**

- 每条已开通路线固定展示一行「链路图 + 是否接力」，让商户一眼看懂：`商户/自营快递 → 校园交接点 → 拾光传信者 → 学生`。
- 只有 R1、R3 出现「第一段由谁送」的选择器（R1：商户 / 自营快递；R3：拾光传信者 / 自营快递 / 外部快递）；R2/R4/R5 只显示只读链路，不出现选择器。
- **不出现「美团 / 达达」选择器**：外部快递统一叫「外部快递」，具体用哪家由运营中心派单时选。
- R1、R2 展开「校园交接点」（名称 / 电话 / 地址 / 经纬度），各存一个、互不复用。
- 平台侧的门店编号按 provider 分别保存（达达一个、美团一个），只在对接配置里出现，不打扰商户。

### 0.1 既有 R1–R5 履约矩阵（来源：`d:\zhao\waimai\src\utils\store-display.ts:16-23`）

| 代码 | 链路 | 第一段（商户→） | 第二段（→用户） | 谁配送 |
|---|---|---|---|---|
| R1 | 商家自送 + 拾光达接力 | 商户送到**校园交接点** | 拾光传信者接驳上楼 | 商户 / 自营快递 + 拾光传信者 |
| R2 | 外部快递 + 拾光达接力 | 外部快递送到**校园交接点** | 拾光传信者送上门 | 外部快递 + 拾光传信者 |
| R3 | 拾光传信者直送 | 拾光传信者/自营快递/外部快递到**档口取餐** | 直送学生 | 拾光传信者 / 自营快递 / 外部快递 |
| R4 | 到店自提 | 用户到店 | — | 用户自取 |
| R5 | 校园跑腿 | 拾光传信者按 A/B 点取送 | — | 拾光传信者 |

补充事实：
- 后端仅放行 R1/R3/R4/R5（`campus-config.service.ts` 默认 `routesEnabled: ['R1','R3','R4','R5']`），checkout 仅展示 R1/R2/R3（`waimai/src/utils/errand.ts:68`）；**R6 取消，不引入**。
- 入厅判定（`hall.service.ts` 现状）：`errand` 或 R1/R3 入厅；R4 到店自提不入厅。本计划改为 R1/R2/R3 + errand（R2 为本次新增接力路线），并把 R1/R2 的第一段改为先完成再交接进厅（见 Task 9 的行为变更说明）。
- 订单 customFields 现有 `fulfillmentRoute` / `hallStatus` / `deliveryStatus` / `assignedAt` / `deliveryStaffId` / `campusCause` 等。

### 0.2 承运范围与配置口径（唯一口径）

「第一段由谁送」按路线分别配置（`routeFirstLeg`），不使用全局「配送方式」开关：

| 路线 | 可选的 `routeFirstLeg` | 默认值 | 第二段 | 需配交接点 |
|---|---|---|---|---|
| R1 | `merchant`（商户）/ `owned`（自营快递） | `merchant` | `campus_rider`（固定） | 必填：`handoverPoints.R1`（校园交接点） |
| R2 | 固定 `external`（外部快递） | `external` | `campus_rider`（固定） | 必填：`handoverPoints.R2`（校园交接点） |
| R3 | `campus`（拾光传信者）/ `owned`（自营快递）/ `external`（外部快递） | `campus` | 无 | 无 |
| R4 | 固定 `self_pickup`（学生到店） | — | 无 | 无 |
| R5 | 固定 `campus`（跑腿） | — | 无 | 无 |

外部快递的 **provider（`dada` / `meituan`）不在店铺配置里选**，由运营中心派单/推送时确定，写入订单快照 `thirdPartyProvider`。

约束（由 `route-matrix.ts` 强制，配置层只做枚举校验）：
- R1/R2 无论第一段是谁，第二段**恒为拾光传信者接力**，不允许配置成「直送用户」。
- R1 不接受外部快递；R2 只接受外部快递；R3 三种都接受；R4/R5 不接受任何承运配置。
- R1 的派单策略固定为「商户接单池 + 超时转自营」；R2 固定「API 推送外部快递」；R3 固定「抢单大厅 / 自营接单 + 运营转外部」。
- 交接点缺失、外部快递推送失败 → 按 §0.0 回落表执行。

**矩阵以 `route-matrix.ts` 纯函数为唯一事实来源，任何调用方（下单入厅、商家出餐、调度 job、C 端展示）都调用它，禁止在业务代码里写 `if (route === 'R1')`。**

---

## 1. 文件结构（先锁定边界）

### 新建

| 文件 | 职责 |
|---|---|
| `d:\zhao\vendure\packages\campus-delivery-plugin\src\route-matrix.ts` | R1–R5 矩阵纯函数：合法性校验、`RoutePlan` 解析、按路线的派单策略 |
| `d:\zhao\vendure\packages\campus-delivery-plugin\src\route-matrix.spec.ts` | 矩阵单测（全 5 路线 × 各路线可选承运） |
| `d:\zhao\vendure\packages\campus-delivery-plugin\src\third-party-delivery.service.ts` | 外部快递派单/取消/状态回调、交接后分流、商户自送完成、自营快递接单 |
| `d:\zhao\vendure\packages\campus-delivery-plugin\src\third-party-delivery.spec.ts` | 状态映射/快照解析单测 |
| `d:\zhao\vendure\packages\delivery-gateway-plugin\src\meituan-signature.ts` | 美团签名（legacy/open 两模式集中一处） |
| `d:\zhao\vendure\packages\delivery-gateway-plugin\src\meituan-signature.spec.ts` | 签名固定向量单测 |
| `d:\zhao\vendure\packages\delivery-gateway-plugin\src\meituan-http.adapter.ts` | 美团 HTTP（form-urlencoded、超时、错误归一） |
| `d:\zhao\vendure\packages\delivery-gateway-plugin\src\meituan-delivery-provider.ts` | 美团 Provider（quote/create/cancel/parseWebhook） |
| `d:\zhao\vendure\packages\delivery-gateway-plugin\src\meituan-webhook.controller.ts` | 美团回调入口（签名校验 + 状态映射） |

### 修改

| 文件 | 改动 |
|---|---|
| `delivery-gateway-plugin/src/delivery-provider.ts` | `DeliveryCreateRequest.providerShopNo?`；`DeliveryCreateResult.deliveryOrderNo` 语义注释 |
| `delivery-gateway-plugin/src/delivery-gateway.service.ts` | `cancelDelivery`、`findLatestByOrder`、`DeliveryStatusSink` 回调、落 `thirdPartyNo/fee/etaMinutes` |
| `delivery-gateway-plugin/src/dada-delivery-provider.ts` | 支持 `providerShopNo` 覆盖门店编号 |
| `delivery-gateway-plugin/src/delivery-gateway.plugin.ts` | 注册美团 Provider + 回调控制器 |
| `campus-delivery-plugin/src/campus-fulfillment-config.entity.ts` | `routeFirstLeg` / `handoverPoints` + 外部快递派单配置与门店坐标列 |
| `campus-delivery-plugin/src/waimai-store.service.ts` | 新字段读写 + 视图 + `ROUTE_WHITELIST` 校验 |
| `campus-delivery-plugin/src/campus-config.service.ts` | `setDeliveryTarget` 允许 R2/R3 |
| `campus-delivery-plugin/src/hall-shop.resolver.ts` | `campusSetDeliveryTarget` 入参类型加 R2 |
| `campus-delivery-plugin/src/hall.service.ts` | 入厅按矩阵分流、`enterHallForHandover` |
| `campus-delivery-plugin/src/merchant-admin.service.ts` | 新 hallStatus 分组、出餐分流、外部快递派单/自营接单/自送 |
| `campus-delivery-plugin/src/merchant-admin.resolver.ts` | 新 mutation |
| `campus-delivery-plugin/src/custom-fields.ts` | 订单新增 14 个 customField（另复用既有 `handoverAt`） |
| `campus-delivery-plugin/src/campus-delivery.plugin.ts` | 注册新服务/resolver、admin/shop GraphQL schema |
| `campus-delivery-plugin/src/dispatch-job.service.ts` | R1 商户超时转自营、外部快递超时回落 |
| `vshop/web-admin/src/apis/campus.ts` | 配置字段 + 工作台 mutation |
| `vshop/web-admin/src/pages/campus/config.vue` | 按路线配送区块（链路 + 是否接力 + 第一段承运 + 交接点） |
| `vshop/web-admin/src/pages/campus/merchant.vue` | 新分栏 + 按钮（含运营转派外部快递） |
| `vshop/web-admin/src/locale/zh-Hans.json` / `en.json` | 文案 |
| `waimai/src/pkg-order/pages/order-detail.vue` | 外部快递配送卡（运力/运单/交接点/骑手电话） |
| `waimai/src/api/fragments.ts` | 订单 fragment 补 `campusOrderDelivery`（订单字段，随订单一次取回） |
| `waimai/src/locale/zh-Hans.json` / `en.json` | 文案 |

---

## 2. 数据模型（唯一约定，后文全部按此命名）

### 2.1 店铺配置（`CampusFulfillmentConfig` 新列，全部可空 + 默认值）

```ts
/** 第一段由谁送：按路线存。R1 = merchant|owned；R2 固定 external；R3 = campus|owned|external。未出现的路线用默认（R1=merchant，R3=campus） */
@Column({ type: 'simple-json', nullable: true })
routeFirstLeg: Record<string, 'merchant' | 'owned' | 'campus' | 'external'> | null;
/** 校园交接点（R1/R2 各一个，互不复用）：键为 R1 / R2 */
@Column({ type: 'simple-json', nullable: true })
handoverPoints: Record<string, { name: string; address?: string; phone?: string; lat: number; lng: number }> | null;
/** 外部快递各 provider 的门店编号：{ dada?: string, meituan?: string }（运营中心派单时用） */
@Column({ type: 'simple-json', nullable: true })
providerShopNo: Record<string, string> | null;
/** R1 商户接单超时（分钟）：超时未接自动转自营快递；0 = 不自动转 */
@Column({ type: 'int', default: 5 }) merchantAcceptMinutes: number;
/** 等运营中心推送外部快递的超时（分钟）：超时退回抢单大厅 */
@Column({ type: 'int', default: 10 }) externalPushTimeoutMinutes: number;
/** 已推送外部快递但久未接单/取货的超时（分钟）：超时取消并退回抢单大厅 */
@Column({ type: 'int', default: 20 }) externalFallbackMinutes: number;
@Column({ nullable: true, type: 'float' }) storeLat: number | null;         // 取货点（商户/档口）
@Column({ nullable: true, type: 'float' }) storeLng: number | null;
```

**配置校验规则（保存时执行，报错文案要能直接读）：**
- `routeFirstLeg` 只允许键 `R1`/`R3`；值按路线限定：R1 ∈ `merchant|owned`，R3 ∈ `campus|owned|external`。出现其他键或值 → 保存失败。
- R1 只要开通，`handoverPoints.R1` 必须已有 `name/lat/lng`（R1 恒接力，没有交接点就无法接力）。
- R2 只要开通，`handoverPoints.R2` 必须已有 `name/lat/lng`（外部快递要送到这个点）。
- R2 不接受 `routeFirstLeg` 配置（固定 `external`）；R4/R5 不接受承运配置。
- 外部快递用哪家（`dada`/`meituan`）不在店铺配置里保存，由运营中心派单时选择；`providerShopNo` 只按 provider 存门店编号。

**（旧口径已废弃）** 不使用全局 `deliveryCarrier` / `thirdPartyRoutes` / 全局 `handoverMode` / `r3Drop`：路线结构（有没有接力）由路线编号决定，承运由 `routeFirstLeg` 决定；R3 恒一段到底，不存在「送到自提点」模式。

### 2.2 订单 customFields（新增）

```ts
deliveryPlan: string;              // 'campus_rider' | 'external_courier' | 'owned' | 'merchant' | 'self_pickup'
handoverMode: string;              // 'to_campus_rider' | 'direct_to_user' | ''
thirdPartyProvider: string;        // 'dada' | 'meituan' | ''（外部快递 provider，派单时确定）
thirdPartyDeliveryOrderId: string; // 网关 DeliveryOrder.id（用于取消/查询）
thirdPartyNo: string;              // 外部快递运单号
thirdPartyState: string;           // pending|accepted|pickup|delivered|cancelled|exception
thirdPartyFee: number;             // 分
thirdPartyCourierName: string;
thirdPartyCourierPhone: string;
handoverPointName: string;         // 下单快照（配置变更不影响在途单；按路线解析后的那一个点）
handoverPointAddress: string;
handoverPointLat: number;          // float，快照
handoverPointLng: number;
thirdPartyDispatchAt: string;      // datetime
handoverAt: string;                // datetime 第一段送达交接点（复用既有字段，非新增）
```

### 2.3 hallStatus 新增值

`third_party`（外部快递配送第一段中，含 R2/R3 转派）、`owned_dispatched`（自营快递接单配送中）、`merchant_delivering`（商户自送中）。`pickup_ready` 不再需要（R3 无自提点模式，R4 仍走原到店自取）。均为本地履约状态，不改 Vendure 订单状态机。

---

## Task 1: 网关支持取消/查询与状态回传钩子

**Files:**
- Modify: `d:\zhao\vendure\packages\delivery-gateway-plugin\src\delivery-provider.ts`
- Modify: `d:\zhao\vendure\packages\delivery-gateway-plugin\src\delivery-gateway.service.ts`
- Create: `d:\zhao\vendure\packages\delivery-gateway-plugin\src\delivery-gateway.service.spec.ts`

- [ ] **Step 1: 写失败测试**

```ts
import { describe, expect, it, vi } from 'vitest';
import { DeliveryGatewayService } from './delivery-gateway.service';

function makeService(row: any) {
    const repo = {
        findOne: vi.fn(async () => row),
        save: vi.fn(async (x: any) => x),
        create: vi.fn((x: any) => x),
        find: vi.fn(async () => [row]),
    };
    const svc = new DeliveryGatewayService();
    (svc as any).connection = { getRepository: () => repo };
    (svc as any).orderPackageLinker = null;
    (svc as any).injector = { get: () => null };
    return { svc, repo };
}

describe('DeliveryGatewayService', () => {
    it('applyStatusEvent 保存后回调 DeliveryStatusSink', async () => {
        const { svc, repo } = makeService({
            id: 9, code: 'D1', orderId: 100, packageId: 'p1', providerCode: 'dada',
            thirdPartyNo: 'T1', status: 'pending', courierName: null, courierPhone: null,
        });
        const sink = { onDeliveryStatus: vi.fn(async () => undefined) };
        (svc as any).statusSink = sink;

        await svc.applyStatusEvent({} as any, { deliveryOrderNo: 'D1', status: 'accepted', courierName: '张师傅', courierPhone: '13800000000' });

        expect(repo.save).toHaveBeenCalled();
        expect(sink.onDeliveryStatus).toHaveBeenCalledWith({} as any, expect.objectContaining({
            deliveryOrderId: 9, orderId: 100, status: 'accepted', courierName: '张师傅',
        }));
    });

    it('cancelDelivery 用 thirdPartyNo 调 Provider 并落 cancelled', async () => {
        const { svc, repo } = makeService({
            id: 9, code: 'D1', orderId: 100, packageId: 'p1', providerCode: 'dada',
            thirdPartyNo: 'T1', status: 'accepted',
        });
        const cancel = vi.fn(async () => ({ success: true }));
        (svc as any).providers.set('dada', { cancelDelivery: cancel });

        const res = await svc.cancelDelivery({} as any, 9, '商家关单');

        expect(cancel).toHaveBeenCalledWith({} as any, 'T1', '商家关单');
        expect(res.success).toBe(true);
        expect(repo.save).toHaveBeenCalledWith(expect.objectContaining({ status: 'cancelled', reason: '商家关单' }));
    });
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/delivery-gateway-plugin test`
Expected: FAIL，`DeliveryGatewayService` 上不存在 `cancelDelivery`（或测试文件找不到模块）。

- [ ] **Step 3: 改 `delivery-provider.ts`**

```ts
export interface DeliveryCreateRequest extends DeliveryQuoteRequest {
    orderId: ID;
    packageId: string;
    remark?: string;
    callbackUrl?: string;
    /** 平台侧门店编号覆盖（同一 Provider 多门店/多渠道时使用；不传则用 Provider 配置） */
    providerShopNo?: string;
}

export interface DeliveryCreateResult {
    deliveryOrderNo: string;   // 本地配送单号
    thirdPartyNo: string;      // 平台单号
    status: 'pending' | 'accepted';
    fee: number;
    /** 平台预估送达分钟数（可选；美团/达达不同接口返回字段不一） */
    etaMinutes?: number;
}

// DeliveryProvider 接口内追加（回调验签，达达已有实现，此时纳入契约）
    /** 校验平台回调签名（未实现则不校验） */
    verifyCallback?(payload: unknown): boolean;
```

- [ ] **Step 4: 改 `delivery-gateway.service.ts`**

在类字段区新增：

```ts
    /** 可选：业务侧（campus-delivery-plugin）注册的状态接收器，避免反向编译依赖 */
    private statusSink: DeliveryStatusSink | null = null;

    registerStatusSink(sink: DeliveryStatusSink): void {
        this.statusSink = sink;
    }
```

`init()` 中追加（放在 `orderPackageLinker` 之后）：

```ts
        try {
            // 业务侧可能先于 init 注册（插件 bootstrap 顺序不定），两者都尝试
            const sink = injector.get('DeliveryStatusSink');
            if (sink && typeof sink.onDeliveryStatus === 'function') {
                this.statusSink = sink;
            }
        } catch {
            /* 未注册，保持 null */
        }
```

`createDelivery` 中给 Provider 传门店编号，并落盘 eta。先把方法签名（现文件第 51 行）的内联入参类型补 `providerShopNo?: string`：

```ts
    async createDelivery(
        ctx: RequestContext,
        input: {
            orderId: ID;
            packageId: string;
            providerCode: string;
            pickup: any;
            dropoff: any;
            items: any[];
            remark?: string;
            providerShopNo?: string;
        },
    ): Promise<DeliveryOrder> {
```

调用 Provider 处改为（保留既有 `deliveryType: 'instant'`）：

```ts
            deliveryType: 'instant',
            remark: input.remark,
            providerShopNo: input.providerShopNo,
```

落库增加 eta：

```ts
            fee: result.fee,
            etaMinutes: result.etaMinutes ?? null,
```
（`DeliveryCreateResult` 增加可选 `etaMinutes?: number;`。）

`applyStatusEvent` 中 `await repo.save(delivery);` 之后、OrderPackage 回写之前插入：

```ts
        if (this.statusSink) {
            try {
                await this.statusSink.onDeliveryStatus(ctx, {
                    deliveryOrderId: delivery.id,
                    orderId: delivery.orderId,
                    packageId: delivery.packageId,
                    providerCode: delivery.providerCode,
                    thirdPartyNo: delivery.thirdPartyNo ?? event.deliveryOrderNo,
                    status: event.status,
                    courierName: delivery.courierName ?? undefined,
                    courierPhone: delivery.courierPhone ?? undefined,
                    reason: event.reason,
                });
            } catch (e: any) {
                // 业务侧异常绝不影响平台回调 200
                Logger.warn(`DeliveryStatusSink 处理失败 ${delivery.code}: ${e?.message ?? e}`, loggerCtx);
            }
        }
```

新增方法（放在 `findByOrder` 之后）：

```ts
    /** 取订单最新配送单（派单/展示用） */
    async findLatestByOrder(ctx: RequestContext, orderId: ID): Promise<DeliveryOrder | null> {
        const rows = await this.findByOrder(ctx, orderId);
        return rows.length ? rows[rows.length - 1] : null;
    }

    /** 取消外部快递配送（非终态才真正调用；终态直接返回幂等成功） */
    async cancelDelivery(ctx: RequestContext, deliveryOrderId: ID, reason?: string): Promise<DeliveryCancelResult> {
        const repo = this.connection.getRepository(ctx, DeliveryOrder);
        const delivery = await repo.findOne({ where: { id: deliveryOrderId } });
        if (!delivery) {
            throw new Error(`配送单不存在: ${deliveryOrderId}`);
        }
        if (delivery.status === 'delivered' || delivery.status === 'cancelled') {
            return { success: true, reason: 'already-final' };
        }
        const provider = this.getProvider(delivery.providerCode);
        if (!provider) {
            throw new Error(`未注册的配送商: ${delivery.providerCode}`);
        }
        const result = await provider.cancelDelivery(ctx, delivery.thirdPartyNo ?? delivery.code, reason);
        if (result.success) {
            delivery.status = 'cancelled';
            delivery.cancelledAt = new Date();
            delivery.reason = reason ?? delivery.reason;
            await repo.save(delivery);
        }
        return result;
    }
```

import 行补 `DeliveryCancelResult`：

```ts
import { DeliveryCancelResult, DeliveryProvider, DeliveryStatus, DeliveryStatusEvent, DeliveryStatusSink } from './delivery-provider';
```

`delivery-provider.ts` 末尾新增：

```ts
/** 网关 → 业务侧状态回传（业务侧用字符串 token 注册，避免循环依赖） */
export interface DeliveryStatusUpdate {
    deliveryOrderId: ID;
    orderId: ID;
    packageId?: string | null;
    providerCode: string;
    thirdPartyNo: string;
    status: DeliveryStatus;
    courierName?: string;
    courierPhone?: string;
    reason?: string;
}

export interface DeliveryStatusSink {
    onDeliveryStatus(ctx: RequestContext, update: DeliveryStatusUpdate): Promise<void>;
}
```

- [ ] **Step 5: 跑测试确认通过**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/delivery-gateway-plugin test`
Expected: PASS（2 passed）。若包未配置 vitest，先补 `vitest.config.mts`（参照 `campus-delivery-plugin/vitest.config.mts`），并在 `package.json` 加 `"test": "vitest --config vitest.config.mts --run"`。

- [ ] **Step 6: Commit**

```bash
cd d:\zhao
git add vendure/packages/delivery-gateway-plugin/src/delivery-provider.ts vendure/packages/delivery-gateway-plugin/src/delivery-gateway.service.ts vendure/packages/delivery-gateway-plugin/src/delivery-gateway.service.spec.ts
git commit -m "feat(delivery-gateway): cancel/findLatest APIs and DeliveryStatusSink hook"
```

---

## Task 2: 美团签名模块（集中一处，联调可切换）

**Files:**
- Create: `d:\zhao\vendure\packages\delivery-gateway-plugin\src\meituan-signature.ts`
- Create: `d:\zhao\vendure\packages\delivery-gateway-plugin\src\meituan-signature.spec.ts`

**背景（已核实）：** 美团配送存在两代开放平台，签名规则不同，必须可切换：
- `legacy`（旧版美团配送开放平台）：`sign = MD5(appkey + timestamp + version + appSecret)`，全部字符串直接拼接。
- `open`（新版美团开放平台/技术服务合作中心）：参数按键名升序拼接 `k=v&...`，再拼 `请求URL?` 前缀与 `&appSecret=...` 后 MD5。

两种都实现，配置项 `signMode` 决定；**上线联调时只需改配置，不改代码**。

- [ ] **Step 1: 写失败测试**

```ts
import { describe, expect, it } from 'vitest';
import { buildMeituanParams, buildMeituanSign, verifyMeituanCallback } from './meituan-signature';

const base = { appkey: 'mt-appkey', timestamp: '1700000000', version: '1.0' };

describe('meituan-signature', () => {
    it('legacy: MD5(appkey+timestamp+version+appSecret)', () => {
        expect(buildMeituanSign(base, 'mt-secret', 'legacy')).toBe('bfee0c6f9c29c7f332a007ec3fd14d41');
    });

    it('open: MD5(url?k=v&...&appSecret=secret)，参数按键名升序', () => {
        expect(
            buildMeituanSign(base, 'mt-secret', 'open', 'https://peisongopen.meituan.com/api/order/create'),
        ).toBe('bdbb31489b3c62bfdc13d8774305896f');
    });

    it('buildMeituanParams 返回 appkey/timestamp/version/body/sign', () => {
        const p = buildMeituanParams('mt-appkey', 'mt-secret', 'legacy', { delivery_id: 'WM1' }, 1700000000);
        expect(p).toMatchObject({ appkey: 'mt-appkey', timestamp: '1700000000', version: '1.0', sign: 'bfee0c6f9c29c7f332a007ec3fd14d41' });
        expect(JSON.parse(p.body)).toEqual({ delivery_id: 'WM1' });
    });

    it('verifyMeituanCallback 对篡改返回 false', () => {
        const payload = { ...base, order_id: 'MT1', status: '20', sign: buildMeituanSign(base, 'mt-secret', 'legacy') };
        expect(verifyMeituanCallback(payload, 'mt-secret', 'legacy')).toBe(true);
        // legacy 签名只覆盖 appkey/timestamp/version，篡改参与签名的字段才应失败
        expect(verifyMeituanCallback({ ...payload, timestamp: '1700000001' }, 'mt-secret', 'legacy')).toBe(false);
    });
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/delivery-gateway-plugin test -- meituan-signature`
Expected: FAIL，找不到 `./meituan-signature`。

- [ ] **Step 3: 实现 `meituan-signature.ts`**

```ts
import { createHash } from 'crypto';

export type MeituanSignMode = 'legacy' | 'open';

export type MeituanScalar = string | number;

/** 参与签名的标量字段（剔除 sign / 空值 / 对象），键名升序 k=v&... */
export function canonicalString(params: Record<string, unknown>): string {
    return Object.keys(params)
        .filter(k => k !== 'sign')
        .filter(k => {
            const v = params[k];
            return v !== undefined && v !== null && v !== '' && typeof v !== 'object';
        })
        .sort()
        .map(k => `${k}=${String(params[k])}`)
        .join('&');
}

function md5(input: string): string {
    return createHash('md5').update(input, 'utf8').digest('hex');
}

/**
 * 美团配送签名。
 * - legacy：MD5(appkey + timestamp + version + appSecret)
 * - open：MD5(`${apiUrl}?${canonicalString(params)}&appSecret=${appSecret}`)
 */
export function buildMeituanSign(
    params: Record<string, MeituanScalar>,
    appSecret: string,
    mode: MeituanSignMode,
    apiUrl = '',
): string {
    if (mode === 'legacy') {
        return md5(`${params.appkey}${params.timestamp}${params.version}${appSecret}`);
    }
    if (!apiUrl) {
        throw new Error('meituan open 签名模式必须提供 apiUrl');
    }
    return md5(`${apiUrl}?${canonicalString(params)}&appSecret=${appSecret}`);
}

/** 构造请求参数（body 为业务对象，序列化后参与签名；旧版接口 body 不参与） */
export function buildMeituanParams(
    appKey: string,
    appSecret: string,
    mode: MeituanSignMode,
    body: Record<string, unknown>,
    timestamp = Math.floor(Date.now() / 1000),
    apiUrl = '',
): Record<string, string> {
    const params: Record<string, string> = {
        appkey: appKey,
        timestamp: String(timestamp),
        version: '1.0',
        body: JSON.stringify(body),
    };
    const signSource = mode === 'legacy' ? { appkey: params.appkey, timestamp: params.timestamp, version: params.version } : params;
    return { ...params, sign: buildMeituanSign(signSource, appSecret, mode, apiUrl) };
}

/** 回调验签：按同一规则重算，签名必须一致 */
export function verifyMeituanCallback(
    payload: Record<string, unknown>,
    appSecret: string,
    mode: MeituanSignMode,
    apiUrl = '',
): boolean {
    const sign = typeof payload.sign === 'string' ? payload.sign : '';
    if (!sign) return false;
    const { sign: _ignored, ...rest } = payload;
    try {
        return buildMeituanSign(rest as Record<string, MeituanScalar>, appSecret, mode, apiUrl) === sign;
    } catch {
        return false;
    }
}
```

- [ ] **Step 4: 跑测试确认通过**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/delivery-gateway-plugin test -- meituan-signature`
Expected: PASS（4 passed），两个固定向量与 Step 1 一致。

- [ ] **Step 5: Commit**

```bash
cd d:\zhao
git add vendure/packages/delivery-gateway-plugin/src/meituan-signature.ts vendure/packages/delivery-gateway-plugin/src/meituan-signature.spec.ts
git commit -m "feat(delivery-gateway): meituan signature (legacy/open modes) with vectors"
```

---

## Task 3: 美团 HTTP 适配器 + Provider

**Files:**
- Create: `d:\zhao\vendure\packages\delivery-gateway-plugin\src\meituan-http.adapter.ts`
- Create: `d:\zhao\vendure\packages\delivery-gateway-plugin\src\meituan-delivery-provider.ts`

- [ ] **Step 1: 实现 `meituan-http.adapter.ts`**

```ts
import { Logger } from '@vendure/core';
import { buildMeituanParams, MeituanSignMode } from './meituan-signature';
import { loggerCtx } from './constants';

export interface MeituanHttpConfig {
    appKey: string;
    appSecret: string;
    signMode: MeituanSignMode;
    baseUrl?: string;
    timeoutMs?: number;
}

const DEFAULT_BASE_URL = 'https://peisongopen.meituan.com';
const DEFAULT_TIMEOUT = 8000;

/** 美团开放平台 HTTP：application/x-www-form-urlencoded，统一错误归一 */
export class MeituanHttpAdapter {
    constructor(private config: MeituanHttpConfig) {}

    private get baseUrl(): string {
        return (this.config.baseUrl ?? DEFAULT_BASE_URL).replace(/\/$/, '');
    }

    async post<T = any>(path: string, body: Record<string, unknown>): Promise<T> {
        const apiUrl = `${this.baseUrl}${path}`;
        const params = buildMeituanParams(
            this.config.appKey,
            this.config.appSecret,
            this.config.signMode,
            body,
            Math.floor(Date.now() / 1000),
            apiUrl,
        );
        const form = new URLSearchParams(params);
        const ctrl = new AbortController();
        const timer = setTimeout(() => ctrl.abort(), this.config.timeoutMs ?? DEFAULT_TIMEOUT);
        let res: Response;
        try {
            res = await fetch(apiUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
                body: form.toString(),
                signal: ctrl.signal,
            });
        } catch (e: any) {
            Logger.warn(`美团请求失败 ${path}: ${e?.message ?? e}`, loggerCtx);
            throw e;
        } finally {
            clearTimeout(timer);
        }
        if (!res.ok) {
            throw new Error(`美团 HTTP ${res.status} ${path}`);
        }
        const json = (await res.json()) as any;
        // 兼容 data.code / code 两种返回包裹
        const code = Number(json?.code ?? json?.data?.code ?? 0);
        if (code !== 0) {
            throw new Error(`美团业务错误 ${code}: ${json?.msg ?? json?.data?.message ?? 'unknown'}`);
        }
        return (json?.data ?? json) as T;
    }
}
```

- [ ] **Step 2: 实现 `meituan-delivery-provider.ts`**

```ts
import { Logger, RequestContext } from '@vendure/core';
import {
    DeliveryCancelResult,
    DeliveryCreateRequest,
    DeliveryCreateResult,
    DeliveryProvider,
    DeliveryQuote,
    DeliveryQuoteRequest,
    DeliveryStatus,
    DeliveryStatusEvent,
} from './delivery-provider';
import { MeituanHttpAdapter } from './meituan-http.adapter';
import { MeituanSignMode, verifyMeituanCallback } from './meituan-signature';

export interface MeituanProviderConfig {
    appKey: string;
    appSecret: string;
    signMode: MeituanSignMode;
    shopId: string;
    baseUrl?: string;
    /** 回调地址（open 模式验签需要与请求同一 URL 口径） */
    callbackUrl?: string;
    /** 缺省配送员电话（美团要求必填时使用） */
    defaultCourierPhone?: string;
}

/** 美团配送状态码 → 统一状态（0/10 待接单、20 已接单、30/40 取货/配送中、50 完成、99 取消） */
export const MEITUAN_STATUS_MAP: Record<number, DeliveryStatus> = {
    0: 'pending',
    10: 'pending',
    20: 'accepted',
    30: 'pickup',
    40: 'pickup',
    50: 'delivered',
    99: 'cancelled',
};

export function mapMeituanStatus(raw: unknown): DeliveryStatus {
    const n = Number(raw);
    return MEITUAN_STATUS_MAP[n] ?? 'exception';
}

export class MeituanDeliveryProvider implements DeliveryProvider {
    readonly code = 'meituan';
    readonly name = '美团配送';
    private http: MeituanHttpAdapter;

    constructor(private config: MeituanProviderConfig) {
        this.http = new MeituanHttpAdapter(config);
    }

    async quote(_ctx: RequestContext, req: DeliveryQuoteRequest): Promise<DeliveryQuote> {
        // 美团询价接口存在版本差异；统一走 create 前的预校验接口，失败时给不可用而非抛错
        try {
            const data: any = await this.http.post('/api/order/queryPrice', {
                shop_id: this.config.shopId,
                receiver_address: req.dropoff.address ?? req.dropoff.name,
                receiver_latitude: req.dropoff.lat,
                receiver_longitude: req.dropoff.lng,
                goods_weight: req.weight ?? 1,
            });
            return {
                fee: Number(data?.price ?? data?.delivery_fee ?? 0),
                feeDetail: JSON.stringify(data ?? {}),
                etaMinutes: Number(data?.estimate_time ?? 30),
                available: true,
            };
        } catch {
            return { fee: 0, feeDetail: '', etaMinutes: 0, available: false };
        }
    }

    async createDelivery(_ctx: RequestContext, req: DeliveryCreateRequest): Promise<DeliveryCreateResult> {
        const data: any = await this.http.post('/api/order/create', {
            shop_id: req.providerShopNo || this.config.shopId,
            delivery_id: `WM${req.orderId}-${Date.now()}`,
            receiver_name: req.dropoff.name,
            receiver_phone: req.dropoff.phone ?? '',
            receiver_address: req.dropoff.address ?? req.dropoff.name,
            receiver_latitude: req.dropoff.lat,
            receiver_longitude: req.dropoff.lng,
            sender_name: req.pickup.name,
            sender_phone: req.pickup.phone ?? '',
            sender_address: req.pickup.address ?? req.pickup.name,
            sender_latitude: req.pickup.lat,
            sender_longitude: req.pickup.lng,
            goods_name: req.items.map(i => i.name).join('、').slice(0, 50) || '外卖餐品',
            goods_count: req.items.reduce((s, i) => s + i.quantity, 0),
            note: req.remark ?? '',
            callback_url: req.callbackUrl ?? this.config.callbackUrl ?? '',
        });
        const thirdPartyNo = String(data?.order_id ?? data?.delivery_no ?? '');
        if (!thirdPartyNo) {
            throw new Error('美团下单返回缺 order_id');
        }
        return {
            deliveryOrderNo: thirdPartyNo,
            thirdPartyNo,
            status: 'pending',
            fee: Number(data?.delivery_fee ?? data?.price ?? 0),
            etaMinutes: Number(data?.estimate_time ?? 30),
        };
    }

    async cancelDelivery(_ctx: RequestContext, deliveryOrderNo: string, reason?: string): Promise<DeliveryCancelResult> {
        try {
            await this.http.post('/api/order/cancel', {
                shop_id: this.config.shopId,
                order_id: deliveryOrderNo,
                cancel_reason: reason ?? '商家取消',
            });
            return { success: true };
        } catch (e: any) {
            return { success: false, reason: e?.message ?? String(e) };
        }
    }

    /** 美团回调字段兼容：order_id / status / courier_name / courier_phone / cancel_reason */
    parseWebhook(payload: unknown): DeliveryStatusEvent {
        const raw = (payload ?? {}) as Record<string, unknown>;
        let body = raw;
        if (typeof raw.body === 'string') {
            try {
                body = JSON.parse(raw.body) as Record<string, unknown>;
            } catch {
                body = raw;
            }
        } else if (raw.body && typeof raw.body === 'object') {
            body = raw.body as Record<string, unknown>;
        }
        const deliveryOrderNo = String(body.order_id ?? body.delivery_no ?? '');
        if (!deliveryOrderNo) {
            throw new Error('美团回调报文缺 order_id');
        }
        return {
            deliveryOrderNo,
            status: mapMeituanStatus(body.status),
            courierName: body.courier_name ? String(body.courier_name) : undefined,
            courierPhone: body.courier_phone ? String(body.courier_phone) : undefined,
            reason: body.cancel_reason ? String(body.cancel_reason) : undefined,
        };
    }

    verifyCallback(payload: unknown): boolean {
        // open 模式签名含请求 URL，未配置 callbackUrl 时无法重算：放行并告警，避免整条链路静默丢回调
        if (this.config.signMode === 'open' && !this.config.callbackUrl) {
            Logger.warn('美团 open 模式未配置 callbackUrl，跳过回调验签', 'DeliveryGateway');
            return true;
        }
        const raw = (payload ?? {}) as Record<string, unknown>;
        return verifyMeituanCallback(raw, this.config.appSecret, this.config.signMode, this.config.callbackUrl ?? '');
    }
}
```

- [ ] **Step 3: 编译确认无类型错误**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/delivery-gateway-plugin build`
Expected: 编译成功（`lib/` 生成，无 TS 报错）。

- [ ] **Step 4: Commit**

```bash
cd d:\zhao
git add vendure/packages/delivery-gateway-plugin/src/meituan-http.adapter.ts vendure/packages/delivery-gateway-plugin/src/meituan-delivery-provider.ts
git commit -m "feat(delivery-gateway): meituan http adapter and provider"
```

---

## Task 4: 美团回调控制器 + 插件注册 + 达达门店编号覆盖

**Files:**
- Create: `d:\zhao\vendure\packages\delivery-gateway-plugin\src\meituan-webhook.controller.ts`
- Modify: `d:\zhao\vendure\packages\delivery-gateway-plugin\src\delivery-gateway.plugin.ts`
- Modify: `d:\zhao\vendure\packages\delivery-gateway-plugin\src\dada-delivery-provider.ts`

- [ ] **Step 1: 实现 `meituan-webhook.controller.ts`**

```ts
import { Body, Controller, HttpCode, NotFoundException, Post, UnauthorizedException } from '@nestjs/common';
import { ChannelService, Logger, RequestContext } from '@vendure/core';
import { DeliveryGatewayService } from './delivery-gateway.service';
import { MeituanDeliveryProvider } from './meituan-delivery-provider';
import { loggerCtx } from './constants';

/** 美团配送回调：POST /delivery-gateway/meituan/webhook（与达达回调保持同一路径风格） */
@Controller('delivery-gateway/meituan/webhook')
export class MeituanWebhookController {
    constructor(
        private readonly deliveryGateway: DeliveryGatewayService,
        private readonly channelService: ChannelService,
    ) {}

    @Post()
    @HttpCode(200)
    async callback(@Body() payload: unknown): Promise<{ status: string }> {
        const provider = this.deliveryGateway.getProvider('meituan') as MeituanDeliveryProvider | undefined;
        if (!provider || typeof provider.verifyCallback !== 'function') {
            throw new NotFoundException('meituan provider 未注册');
        }
        if (!provider.verifyCallback(payload)) {
            Logger.warn('美团回调验签失败，拒绝', loggerCtx);
            throw new UnauthorizedException('签名校验失败');
        }
        const event = provider.parseWebhook(payload);
        if (!event.deliveryOrderNo) {
            Logger.warn(`美团回调缺少 order_id: ${JSON.stringify(payload)}`, loggerCtx);
            return { status: 'ignored' };
        }
        const channel = await this.channelService.getDefaultChannel();
        const ctx = new RequestContext({ apiType: 'admin', channel, isAuthorized: true, authorizedAsOwnerOnly: false });
        await this.deliveryGateway.applyStatusEvent(ctx, event);
        return { status: 'ok' };
    }
}
```

- [ ] **Step 2: 注册到 `delivery-gateway.plugin.ts`**

imports 增加：

```ts
import { MeituanDeliveryProvider } from './meituan-delivery-provider';
import { MeituanWebhookController } from './meituan-webhook.controller';
```

`@VendurePlugin` 的 `controllers` 改为：

```ts
    controllers: [DadaWebhookController, MeituanWebhookController],
```

在 `onApplicationBootstrap()` 的达达注册块之后追加（Provider 注册只在此处，不在 `configuration`）：

```ts
        const mt = (DeliveryGatewayPlugin.options.meituan ?? {}) as Record<string, unknown>;
        if (mt?.appKey && mt?.appSecret && mt?.shopId) {
            this.deliveryGateway.registerProvider(
                new MeituanDeliveryProvider({
                    appKey: String(mt.appKey),
                    appSecret: String(mt.appSecret),
                    signMode: mt.signMode === 'open' ? 'open' : 'legacy',
                    shopId: String(mt.shopId),
                    baseUrl: mt.baseUrl ? String(mt.baseUrl) : undefined,
                    callbackUrl: mt.callbackUrl ? String(mt.callbackUrl) : undefined,
                    defaultCourierPhone: mt.defaultCourierPhone ? String(mt.defaultCourierPhone) : undefined,
                }),
            );
        } else {
            Logger.warn('未配置美团凭据（meituan.appKey/appSecret/shopId），跳过 MeituanDeliveryProvider 注册', loggerCtx);
        }
```

插件 options 为 `Record<string, unknown>`，无需新增 TS 接口；`init(options)` 直接传 `{ meituan: {...} }` 即可。

- [ ] **Step 3: 达达 Provider 支持门店编号覆盖**

`dada-delivery-provider.ts` 的 `createDelivery` 中，把 `shop_no: this.config.shopNo` 改为：

```ts
            shop_no: req.providerShopNo || this.config.shopNo,
```

- [ ] **Step 4: 构建验证**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/delivery-gateway-plugin build`
Expected: 成功。

- [ ] **Step 5: Commit**

```bash
cd d:\zhao
git add vendure/packages/delivery-gateway-plugin/src/meituan-webhook.controller.ts vendure/packages/delivery-gateway-plugin/src/delivery-gateway.plugin.ts vendure/packages/delivery-gateway-plugin/src/dada-delivery-provider.ts
git commit -m "feat(delivery-gateway): meituan webhook + plugin wiring, dada shop override"
```

---

## Task 5: R1–R5 履约矩阵纯函数

**Files:**
- Create: `d:\zhao\vendure\packages\campus-delivery-plugin\src\route-matrix.ts`
- Create: `d:\zhao\vendure\packages\campus-delivery-plugin\src\route-matrix.spec.ts`

- [ ] **Step 1: 写失败测试（5 条路线 × 各路线可选承运）**

```ts
import { describe, expect, it } from 'vitest';
import { normalizeRouteFirstLeg, resolveRoutePlan, resolveDropoff, resolveHandoverPoint, resolvePickup } from './route-matrix';

const handoverPoints = {
    R1: { name: '东门岗亭', address: '东门内 50 米', lat: 30.1, lng: 120.2 },
    R2: { name: '菜鸟驿站', address: '二食堂北侧', lat: 30.2, lng: 120.25 },
};

const base = {
    handoverPoints,
    storeAddress: '一食堂 3 号档口',
    storePhone: '021-0000',
    storeLat: 30.0,
    storeLng: 120.0,
};

const user = { name: '学生', address: '三号楼 502', lat: 30.3, lng: 120.3 };

describe('route-matrix', () => {
    it('R1 默认商户送第一段，第二段恒接力（交接点=校园点）', () => {
        expect(resolveRoutePlan('R1', { ...base })).toEqual({
            route: 'R1', leg1: 'merchant', leg2: 'campus_rider',
            handover: 'to_campus_rider', externalProvider: null, dispatch: 'merchant_pool',
        });
    });

    it('R1 改为自营快递后仍是两段接力', () => {
        const cfg = { ...base, routeFirstLeg: { R1: 'owned' } };
        expect(resolveRoutePlan('R1', cfg)).toMatchObject({
            leg1: 'owned', leg2: 'campus_rider', handover: 'to_campus_rider', externalProvider: null,
        });
        expect(resolveDropoff('R1', resolveRoutePlan('R1', cfg)!, cfg, user)).toMatchObject({ name: '东门岗亭' });
    });

    it('R1 不接受外部快递（配置归一为 null，回默认商户）', () => {
        expect(normalizeRouteFirstLeg('R1', 'external')).toBeNull();
        const cfg = { ...base, routeFirstLeg: { R1: 'external' } };
        expect(resolveRoutePlan('R1', cfg)).toMatchObject({ leg1: 'merchant' });
    });

    it('R2 固定外部快递 + 传信者接力；provider 由派单时传入', () => {
        const plan = resolveRoutePlan('R2', { ...base }, 'dada')!;
        expect(plan).toMatchObject({
            leg1: 'external_courier', leg2: 'campus_rider',
            handover: 'to_campus_rider', externalProvider: 'dada', dispatch: 'external_push',
        });
        expect(resolveDropoff('R2', plan, base, user)).toMatchObject({ name: '菜鸟驿站', lat: 30.2 });
    });

    it('R2 未配置交接点 → dropoff 返回 null（不得用 0,0 派单）', () => {
        const cfg = { ...base, handoverPoints: { R1: handoverPoints.R1 } };
        const plan = resolveRoutePlan('R2', cfg)!;
        expect(resolveHandoverPoint('R2', cfg)).toBeNull();
        expect(resolveDropoff('R2', plan, cfg, user)).toBeNull();
    });

    it('R3 默认传信者直送，不接力', () => {
        expect(resolveRoutePlan('R3', { ...base })).toEqual({
            route: 'R3', leg1: 'campus_rider', leg2: 'none',
            handover: null, externalProvider: null, dispatch: 'hall_grab',
        });
    });

    it('R3 自营快递整段直送', () => {
        const cfg = { ...base, routeFirstLeg: { R3: 'owned' } };
        expect(resolveRoutePlan('R3', cfg)).toMatchObject({
            leg1: 'owned', leg2: 'none', handover: null, externalProvider: null, dispatch: 'hall_grab',
        });
    });

    it('R3 外部快递整段直送（provider 派单时确定）', () => {
        const cfg = { ...base, routeFirstLeg: { R3: 'external' } };
        const plan = resolveRoutePlan('R3', cfg, 'meituan')!;
        expect(plan).toMatchObject({
            leg1: 'external_courier', leg2: 'none',
            handover: 'direct_to_user', externalProvider: 'meituan', dispatch: 'hall_grab',
        });
        expect(resolveDropoff('R3', plan, cfg, user)).toEqual(user);
    });

    it('R4 到店自取、R5 跑腿，均无第二段', () => {
        expect(resolveRoutePlan('R4', base)).toMatchObject({ leg1: 'self_pickup', leg2: 'none', handover: null, dispatch: 'pickup' });
        expect(resolveRoutePlan('R5', base)).toMatchObject({ leg1: 'campus_rider', leg2: 'none', handover: null, dispatch: 'errand' });
    });

    it('R2/R4/R5 不接受承运配置（配了也按固定链路处理）', () => {
        const cfg = { ...base, routeFirstLeg: { R2: 'owned', R4: 'merchant', R5: 'owned' } as Record<string, string> };
        expect(resolveRoutePlan('R2', cfg)).toMatchObject({ leg1: 'external_courier' });
        expect(resolveRoutePlan('R4', cfg)).toMatchObject({ leg1: 'self_pickup' });
        expect(resolveRoutePlan('R5', cfg)).toMatchObject({ leg1: 'campus_rider' });
    });

    it('取货点缺经纬度返回 null；非法值归一为 null；非法路线返回 null', () => {
        expect(resolvePickup('R3', { ...base, storeLat: null, storeLng: null })).toBeNull();
        expect(normalizeRouteFirstLeg('R3', 'merchant')).toBeNull();
        expect(normalizeRouteFirstLeg('R2', 'dada')).toBeNull();
        expect(resolveRoutePlan('R6' as any, base)).toBeNull();
        expect(resolveRoutePlan('R9' as any, base)).toBeNull();
    });
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/campus-delivery-plugin test -- route-matrix`
Expected: FAIL，找不到 `./route-matrix`。

- [ ] **Step 3: 实现 `route-matrix.ts`**

```ts
/**
 * 外卖履约矩阵（唯一事实来源）：R1–R5 × 店铺「按路线第一段承运」配置 → RoutePlan
 *
 * 结构由路线决定，承运由配置决定：
 * - R1 商户/自营快递→校园交接点，传信者接力上楼（接力固定）
 * - R2 外部快递→校园交接点，传信者接力（接力固定，承运固定）
 * - R3 传信者/自营快递/外部快递到档口取餐直送（一段到底）
 * - R4 到店自取
 * - R5 校园跑腿
 *
 * R6 已取消，不在此矩阵内。
 */
export const CAMPUS_ROUTES = ['R1', 'R2', 'R3', 'R4', 'R5'] as const;
export type CampusRoute = (typeof CAMPUS_ROUTES)[number];

export type DeliveryPlan = 'campus_rider' | 'external_courier' | 'owned' | 'merchant' | 'self_pickup';
export type HandoverMode = 'to_campus_rider' | 'direct_to_user';
export type RouteFirstLeg = 'merchant' | 'owned' | 'campus' | 'external';
export type ExternalProviderCode = 'dada' | 'meituan';
/** 派单策略：调用方据此分流到不同处理器 */
export type DispatchStrategy = 'merchant_pool' | 'external_push' | 'hall_grab' | 'pickup' | 'errand';

/** 各路线允许的第一段承运方 */
export const ROUTE_FIRST_LEG_OPTIONS: Record<CampusRoute, readonly string[]> = {
    R1: ['merchant', 'owned'],
    R2: ['external'],        // 固定，不在配置项里出现
    R3: ['campus', 'owned', 'external'],
    R4: ['self_pickup'],     // 固定到店自取
    R5: ['campus'],
};

/** 默认第一段：R1 商户，R3 传信者 */
export const ROUTE_FIRST_LEG_DEFAULTS: Partial<Record<CampusRoute, RouteFirstLeg>> = {
    R1: 'merchant',
    R3: 'campus',
};

export interface HandoverPointConfig {
    name: string;
    address?: string;
    phone?: string;
    lat: number;
    lng: number;
}

export interface RouteConfig {
    /** 按路线配置第一段承运方（只有 R1/R3 生效），未配置用默认值 */
    routeFirstLeg?: Record<string, string> | null;
    /** 校园交接点：R1/R2 各一个 */
    handoverPoints?: Record<string, HandoverPointConfig> | null;
    storeAddress?: string | null;
    storePhone?: string | null;
    storeLat?: number | null;
    storeLng?: number | null;
    merchantAcceptMinutes?: number | null;
}

export interface RoutePlan {
    route: CampusRoute;
    /** 第一段承运 */
    leg1: DeliveryPlan;
    /** 第二段：仅接力路线有 */
    leg2: 'campus_rider' | 'none';
    handover: HandoverMode | null;
    /** 仅 leg1=external_courier 时有值；由运营中心派单时决定 */
    externalProvider: ExternalProviderCode | null;
    dispatch: DispatchStrategy;
}

export interface GeoPointLike {
    name: string;
    address?: string;
    lat: number;
    lng: number;
    phone?: string;
}

/** 校验并归一某条路线的第一段承运方；不合法返回 null */
export function normalizeRouteFirstLeg(route: string, value: string | null | undefined): RouteFirstLeg | null {
    if (!(CAMPUS_ROUTES as readonly string[]).includes(route)) return null;
    const options = ROUTE_FIRST_LEG_OPTIONS[route as CampusRoute];
    const v = String(value ?? '').trim();
    return (options as readonly string[]).includes(v) ? (v as RouteFirstLeg) : null;
}

export function resolveRoutePlan(
    route: string,
    cfg: RouteConfig,
    externalProvider?: ExternalProviderCode | null,
): RoutePlan | null {
    if (!(CAMPUS_ROUTES as readonly string[]).includes(route)) return null;
    const r = route as CampusRoute;
    const configured = normalizeRouteFirstLeg(r, cfg.routeFirstLeg?.[r]);
    const first = configured ?? ROUTE_FIRST_LEG_DEFAULTS[r] ?? null;

    switch (r) {
        case 'R1':
            // 接力固定：第一段商户或自营快递，第二段恒为传信者
            return {
                route: r,
                leg1: first === 'owned' ? 'owned' : 'merchant',
                leg2: 'campus_rider',
                handover: 'to_campus_rider',
                externalProvider: null,
                dispatch: 'merchant_pool',
            };
        case 'R2':
            return {
                route: r,
                leg1: 'external_courier',
                leg2: 'campus_rider',
                handover: 'to_campus_rider',
                externalProvider: externalProvider ?? null,
                dispatch: 'external_push',
            };
        case 'R3': {
            const leg1: DeliveryPlan =
                first === 'owned' ? 'owned' : first === 'external' ? 'external_courier' : 'campus_rider';
            return {
                route: r,
                leg1,
                leg2: 'none',
                handover: leg1 === 'external_courier' ? 'direct_to_user' : null,
                externalProvider: leg1 === 'external_courier' ? (externalProvider ?? null) : null,
                dispatch: 'hall_grab',
            };
        }
        case 'R4':
            return { route: r, leg1: 'self_pickup', leg2: 'none', handover: null, externalProvider: null, dispatch: 'pickup' };
        case 'R5':
            return { route: r, leg1: 'campus_rider', leg2: 'none', handover: null, externalProvider: null, dispatch: 'errand' };
        default:
            return null;
    }
}

/** 取货点：店铺经纬度（档口/门店）；缺坐标返回 null，禁止用 (0,0) 派单 */
export function resolvePickup(_route: CampusRoute, cfg: RouteConfig): GeoPointLike | null {
    if (cfg.storeLat == null || cfg.storeLng == null) return null;
    return {
        name: cfg.storeAddress || '商家门店',
        address: cfg.storeAddress ?? undefined,
        lat: Number(cfg.storeLat),
        lng: Number(cfg.storeLng),
        phone: cfg.storePhone ?? undefined,
    };
}

/** 该路线配置的交接点（未配置返回 null，由调用方报「未配置交接点」） */
export function resolveHandoverPoint(route: CampusRoute, cfg: RouteConfig): GeoPointLike | null {
    const p = cfg.handoverPoints?.[route];
    if (!p || !p.name || p.lat == null || p.lng == null) return null;
    return {
        name: p.name,
        address: p.address ?? undefined,
        phone: p.phone ?? undefined,
        lat: Number(p.lat),
        lng: Number(p.lng),
    };
}

/** 外部快递的收货点：R1/R2 打本路线交接点；R3 直送打用户地址；R4 无配送 */
export function resolveDropoff(
    route: CampusRoute,
    plan: RoutePlan,
    cfg: RouteConfig,
    userPoint: GeoPointLike,
): GeoPointLike | null {
    if (route === 'R1' || route === 'R2') return resolveHandoverPoint(route, cfg);
    if (route === 'R4') return null;
    return userPoint;
}
```

- [ ] **Step 4: 跑测试确认通过**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/campus-delivery-plugin test -- route-matrix`
Expected: PASS（12 passed）。

- [ ] **Step 5: Commit**

```bash
cd d:\zhao
git add vendure/packages/campus-delivery-plugin/src/route-matrix.ts vendure/packages/campus-delivery-plugin/src/route-matrix.spec.ts
git commit -m "feat(campus): R1-R5 delivery matrix as single source of truth"
```

---

## Task 6: 店铺履约配置扩展（实体 / 服务 / 路线白名单）

**Files:**
- Modify: `d:\zhao\vendure\packages\campus-delivery-plugin\src\campus-fulfillment-config.entity.ts`
- Modify: `d:\zhao\vendure\packages\campus-delivery-plugin\src\waimai-store.service.ts`
- Modify: `d:\zhao\vendure\packages\campus-delivery-plugin\src\campus-config.service.ts`
- Modify: `d:\zhao\vendure\packages\campus-delivery-plugin\src\hall-shop.resolver.ts`

- [ ] **Step 1: 实体加列（`routesEnabled` 默认值不变，仍是 R1/R3/R4/R5）**

`CampusFulfillmentConfig` 类末尾追加（2.1 节全部字段）：

```ts
    /** 第一段由谁送（按路线）：R1 = merchant|owned，R3 = campus|owned|external；缺省 R1=merchant、R3=campus */
    @Column({ type: 'simple-json', nullable: true })
    routeFirstLeg: Record<string, string> | null;
    /** 校园交接点：R1/R2 各一个（键为路线号） */
    @Column({ type: 'simple-json', nullable: true })
    handoverPoints: Record<string, { name: string; address?: string; phone?: string; lat: number; lng: number }> | null;
    /** 外部快递各 provider 的门店编号：{ dada?: string, meituan?: string } */
    @Column({ type: 'simple-json', nullable: true })
    providerShopNo: Record<string, string> | null;
    /** R1 商户接单超时（分钟），超时自动转自营快递；0 = 不自动转 */
    @Column({ type: 'int', default: 5 }) merchantAcceptMinutes: number;
    /** 等运营推送外部快递的超时（分钟），超时退回抢单大厅 */
    @Column({ type: 'int', default: 10 }) externalPushTimeoutMinutes: number;
    /** 已推送外部快递但久未接单/取货的超时（分钟），超时取消并退回抢单大厅 */
    @Column({ type: 'int', default: 20 }) externalFallbackMinutes: number;
    @Column({ nullable: true, type: 'float' }) storeLat: number | null;
    @Column({ nullable: true, type: 'float' }) storeLng: number | null;
```

- [ ] **Step 2: `waimai-store.service.ts` 白名单与字段读写**

先补 import（与现有 import 合并，勿重复）：

```ts
import { CampusRoute, normalizeRouteFirstLeg, ROUTE_FIRST_LEG_OPTIONS } from './route-matrix';
```

（1）路线白名单（第 60、152 行）保持 R1–R5 不变：

```ts
const ROUTE_WHITELIST = ['R1', 'R2', 'R3', 'R4', 'R5'];
```

（2）`CampusStoreConfigWithChannel` 接口（第 26-50 行）追加：

```ts
    routeFirstLeg: Array<{ route: string; carrier: string }>;
    handoverPoints: Array<{ route: string; name: string; address: string | null; phone: string | null; lat: number; lng: number }>;
    providerShopNo: Array<{ provider: string; shopNo: string }>;
    merchantAcceptMinutes: number;
    externalPushTimeoutMinutes: number;
    externalFallbackMinutes: number;
    storeLat: number | null;
    storeLng: number | null;
```

（3）`updateStoreConfig` 的 `input` 内联类型（第 128-149 行）在 `printMode` 之前追加：

```ts
            routeFirstLeg?: Array<{ route: string; carrier: string }> | null;
            handoverPoints?: Array<{ route: string; name: string; address?: string | null; phone?: string | null; lat: number; lng: number }> | null;
            providerShopNo?: Array<{ provider: string; shopNo: string }> | null;
            merchantAcceptMinutes?: number | null;
            externalPushTimeoutMinutes?: number | null;
            externalFallbackMinutes?: number | null;
            storeLat?: number | null;
            storeLng?: number | null;
```

（4）校验（插在第 152 行白名单之后），校验结果放进局部变量，等 `cfg` 加载后再赋值：

```ts
        // 只有 R1/R3 可配置第一段承运方
        let routeFirstLeg: Record<string, string> | undefined;
        if (input.routeFirstLeg !== undefined) {
            const normalized: Record<string, string> = {};
            for (const item of input.routeFirstLeg ?? []) {
                const route = String(item.route);
                if (route !== 'R1' && route !== 'R3') {
                    throw new UserInputError(`只有 R1/R3 可配置第一段承运方，非法路线: ${route}`);
                }
                const v = normalizeRouteFirstLeg(route, item.carrier);
                if (!v) {
                    const allowed = ROUTE_FIRST_LEG_OPTIONS[route as CampusRoute].join('/');
                    throw new UserInputError(`路线 ${route} 的第一段仅支持 ${allowed}，收到: ${item.carrier}`);
                }
                normalized[route] = v;
            }
            routeFirstLeg = normalized;
        }

        // 交接点只有 R1/R2 需要
        let handoverPoints: Record<string, { name: string; address?: string; phone?: string; lat: number; lng: number }> | null | undefined;
        if (input.handoverPoints !== undefined) {
            const pts: Record<string, { name: string; address?: string; phone?: string; lat: number; lng: number }> = {};
            for (const p of input.handoverPoints ?? []) {
                if (p.route !== 'R1' && p.route !== 'R2') {
                    throw new UserInputError(`交接点路线不合法: ${p.route}（仅 R1/R2）`);
                }
                if (!p.name || p.lat == null || p.lng == null) {
                    throw new UserInputError(`交接点 ${p.route} 必须填名称、纬度、经度`);
                }
                pts[String(p.route)] = {
                    name: String(p.name),
                    address: p.address ?? undefined,
                    phone: p.phone ?? undefined,
                    lat: Number(p.lat),
                    lng: Number(p.lng),
                };
            }
            handoverPoints = Object.keys(pts).length ? pts : null;
        }

        // 外部快递门店编号：按 provider 存
        let providerShopNo: Record<string, string> | undefined;
        if (input.providerShopNo !== undefined) {
            const map: Record<string, string> = {};
            for (const item of input.providerShopNo ?? []) {
                const provider = String(item.provider);
                if (provider !== 'dada' && provider !== 'meituan') {
                    throw new UserInputError(`外部快递仅支持 dada/meituan，收到: ${provider}`);
                }
                if (item.shopNo) map[provider] = String(item.shopNo);
            }
            providerShopNo = map;
        }
        if (input.merchantAcceptMinutes != null && Number(input.merchantAcceptMinutes) < 0) {
            throw new UserInputError('商户接单超时不能为负数');
        }
```

（5）写入实体（插在 `cfg.printMode = ...` 之前）；这批新字段**未传即保留原值**（避免老后台表单保存时把配置清空）：

```ts
        if (routeFirstLeg !== undefined) cfg.routeFirstLeg = routeFirstLeg as any;
        if (handoverPoints !== undefined) cfg.handoverPoints = handoverPoints as any;
        if (providerShopNo !== undefined) cfg.providerShopNo = providerShopNo as any;
        if (input.merchantAcceptMinutes != null) cfg.merchantAcceptMinutes = Number(input.merchantAcceptMinutes);
        if (input.externalPushTimeoutMinutes != null) cfg.externalPushTimeoutMinutes = Number(input.externalPushTimeoutMinutes);
        if (input.externalFallbackMinutes != null) cfg.externalFallbackMinutes = Number(input.externalFallbackMinutes);
        if (input.storeLat !== undefined) cfg.storeLat = input.storeLat == null ? null : Number(input.storeLat);
        if (input.storeLng !== undefined) cfg.storeLng = input.storeLng == null ? null : Number(input.storeLng);
```

（5b）合并后做**跨字段**校验（写在赋值之后、`save` 之前），不允许保存一个必然履约失败的配置：

```ts
        const routes = new Set(cfg.routesEnabled ?? []);
        if (routes.has('R1') && !cfg.handoverPoints?.R1) {
            throw new UserInputError('R1 已开通，请配置该路线的校园交接点');
        }
        if (routes.has('R2') && !cfg.handoverPoints?.R2) {
            throw new UserInputError('R2 已开通，请配置该路线的校园交接点');
        }
```

（6）`toConfigView`（第 227 行 `return {` 内）追加：

```ts
            routeFirstLeg: Object.entries(cfg?.routeFirstLeg ?? {}).map(([route, carrier]) => ({ route, carrier })),
            handoverPoints: Object.entries(cfg?.handoverPoints ?? {}).map(([route, p]) => ({
                route,
                name: p.name,
                address: p.address ?? null,
                phone: p.phone ?? null,
                lat: p.lat,
                lng: p.lng,
            })),
            providerShopNo: Object.entries(cfg?.providerShopNo ?? {}).map(([provider, shopNo]) => ({ provider, shopNo })),
            merchantAcceptMinutes: cfg?.merchantAcceptMinutes ?? 5,
            externalPushTimeoutMinutes: cfg?.externalPushTimeoutMinutes ?? 10,
            externalFallbackMinutes: cfg?.externalFallbackMinutes ?? 20,
            storeLat: cfg?.storeLat ?? null,
            storeLng: cfg?.storeLng ?? null,
```

（`providerShopNo` 仅 admin 权限可见，按现有 `toConfigView` 直接返回。）

- [ ] **Step 3: `campus-config.service.ts` 的 `setDeliveryTarget` 放行 R2**

默认路线**不变**（`routesEnabled: ['R1','R3','R4','R5']`）；只改 C 端选定路线的类型与白名单（R2 为本次新增的接力路线）：

```ts
// 第 124 行注释 + 第 129 行类型：C 端选定路线
// route/slot 可选（向后兼容 plan2 旧调用形态）；route 为 R1/R2/R3；R2 的到校确认走 r2-mark 链路。
route?: 'R1' | 'R2' | 'R3',

// 第 139 行白名单
if (route && !['R1', 'R2', 'R3'].includes(route)) throw new UserInputError('配送路线不合法');
```

R4（到店自取）不经此链路、R5（跑腿）走 `buildErrandPayload` 另链，均不加入白名单。

- [ ] **Step 4: `hall-shop.resolver.ts` C 端入参类型加 R2**

第 70 行（现状是 `route?: 'R1' | 'R3'`）：

```ts
@Args({ name: 'route', type: () => String, nullable: true }) route?: 'R1' | 'R2' | 'R3',
```

（GraphQL 侧仍是 `String`，仅收紧 TS 类型口径，与 `setDeliveryTarget` 的白名单保持一致；R2 由 service 层放行。）

- [ ] **Step 5: 构建**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/campus-delivery-plugin build`
Expected: 成功。

- [ ] **Step 6: Commit**

```bash
cd d:\zhao
git add vendure/packages/campus-delivery-plugin/src/campus-fulfillment-config.entity.ts vendure/packages/campus-delivery-plugin/src/waimai-store.service.ts vendure/packages/campus-delivery-plugin/src/campus-config.service.ts vendure/packages/campus-delivery-plugin/src/hall-shop.resolver.ts
git commit -m "feat(campus): store route-first-leg config and R2 delivery target"
```

---

## Task 7: 订单履约快照字段

**Files:**
- Modify: `d:\zhao\vendure\packages\campus-delivery-plugin\src\custom-fields.ts`

- [ ] **Step 1: 在 `Order` 的 customFields 中追加**（全部 `nullable: true`，位置紧跟现有 `fulfillmentRoute` 等履约字段）

```ts
            { name: 'deliveryPlan', type: 'string', nullable: true },
            { name: 'handoverMode', type: 'string', nullable: true },
            { name: 'thirdPartyProvider', type: 'string', nullable: true },
            { name: 'thirdPartyDeliveryOrderId', type: 'string', nullable: true },
            { name: 'thirdPartyNo', type: 'string', nullable: true },
            { name: 'thirdPartyState', type: 'string', nullable: true },
            { name: 'thirdPartyFee', type: 'int', nullable: true },
            { name: 'thirdPartyCourierName', type: 'string', nullable: true },
            { name: 'thirdPartyCourierPhone', type: 'string', nullable: true },
            { name: 'handoverPointName', type: 'string', nullable: true },
            { name: 'handoverPointAddress', type: 'string', nullable: true },
            { name: 'handoverPointLat', type: 'float', nullable: true },
            { name: 'handoverPointLng', type: 'float', nullable: true },
            { name: 'thirdPartyDispatchAt', type: 'datetime', nullable: true },
```

**注意：** `handoverAt` 已存在于现有 customFields（`custom-fields.ts` 第 20 行，R2 到校时间），**不要重复添加**；第三方交接完成时复用它。

- [ ] **Step 2: 构建**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/campus-delivery-plugin build`
Expected: 成功。

- [ ] **Step 3: Commit**

```bash
cd d:\zhao
git add vendure/packages/campus-delivery-plugin/src/custom-fields.ts
git commit -m "feat(campus): order custom fields for third-party delivery snapshot"
```

---

## Task 8: 外部快递派单 / 取消 / 回调 / 第一段完成

**Files:**
- Create: `d:\zhao\vendure\packages\campus-delivery-plugin\src\third-party-delivery.service.ts`
- Create: `d:\zhao\vendure\packages\campus-delivery-plugin\src\third-party-delivery.spec.ts`

- [ ] **Step 1: 写失败测试（交接后分流纯逻辑）**

```ts
import { describe, expect, it } from 'vitest';
import { nextHallStateAfterHandover } from './third-party-delivery.service';

describe('third-party delivery', () => {
    it('R1/R2 送达交接点 → 进抢单大厅接力', () => {
        expect(nextHallStateAfterHandover('to_campus_rider')).toEqual({
            hallStatus: 'open', deliveryStatus: null,
        });
    });

    it('R3 外部快递直送 → 直接完成', () => {
        expect(nextHallStateAfterHandover('direct_to_user')).toEqual({
            hallStatus: 'delivered', deliveryStatus: 'delivered',
        });
    });

    it('无交接方式（不认识的快照）→ 不误判完成，回落大厅', () => {
        expect(nextHallStateAfterHandover('')).toEqual({ hallStatus: 'open', deliveryStatus: null });
    });
});
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/campus-delivery-plugin test -- third-party`
Expected: FAIL，模块不存在。

- [ ] **Step 3: 实现服务**

```ts
import { Injectable } from '@nestjs/common';
import { ModuleRef } from '@nestjs/core';
import {
    Channel,
    ID,
    Injector,
    Logger,
    Order,
    RequestContext,
    TransactionalConnection,
    UserInputError,
} from '@vendure/core';
import { CampusBuilding } from './campus-building.entity';
import { CampusFulfillmentConfig } from './campus-fulfillment-config.entity';
import { CampusNotifyService } from './campus-notify.service';
import { HallService } from './hall.service';
import { ExternalProviderCode, GeoPointLike, resolveDropoff, resolvePickup, resolveRoutePlan } from './route-matrix';

const loggerCtx = 'ThirdPartyDelivery';

/** 第一段完成后的本地状态（纯函数，便于单测）：只有「直送」才算完成，其余都进大厅接力 */
export function nextHallStateAfterHandover(handover: string): { hallStatus: string; deliveryStatus: string | null } {
    if (handover === 'direct_to_user') return { hallStatus: 'delivered', deliveryStatus: 'delivered' };
    return { hallStatus: 'open', deliveryStatus: null };
}

interface GatewayLike {
    createDelivery(ctx: RequestContext, input: any): Promise<any>;
    cancelDelivery(ctx: RequestContext, deliveryOrderId: ID, reason?: string): Promise<{ success: boolean; reason?: string }>;
}

@Injectable()
export class ThirdPartyDeliveryService {
    constructor(
        private connection: TransactionalConnection,
        private hall: HallService,
        private notify: CampusNotifyService,
        private moduleRef: ModuleRef,
    ) {}

    /** 懒解析网关（字符串 token，避免 campus → gateway 编译依赖） */
    private get gateway(): GatewayLike {
        return new Injector(this.moduleRef).get('DeliveryGatewayService') as GatewayLike;
    }

    private get cfgRepo() {
        return this.connection.rawConnection.getRepository(CampusFulfillmentConfig);
    }

    private orderRepo(ctx: RequestContext) {
        return this.connection.getRepository(ctx, Order);
    }

    private async ctxForChannel(channelId: ID): Promise<RequestContext> {
        const channel =
            (await this.connection.rawConnection.getRepository(Channel).findOne({
                where: { id: channelId as any },
                relations: ['defaultTaxZone'],
            })) ?? new Channel({ id: channelId });
        return new RequestContext({ apiType: 'admin', channel, isAuthorized: true, authorizedAsOwnerOnly: false });
    }

    /**
     * 推送外部快递（运营中心在派单时选择提供方）。
     * - R2：外部快递从商户取货 → 校园交接点（R2 交接点）
     * - R3：当前策略为 external 时，外部快递整段直送学生
     */
    async dispatchExternal(ctx: RequestContext, orderId: number, provider: ExternalProviderCode) {
        if (provider !== 'dada' && provider !== 'meituan') throw new UserInputError('外部快递仅支持 dada/meituan');
        const order = await this.orderRepo(ctx).findOne({
            where: { id: orderId as any },
            relations: ['channels', 'lines', 'lines.productVariant', 'customer', 'shippingAddress'],
        });
        if (!order) throw new UserInputError('订单不存在');
        const cf = order.customFields as any;
        if (cf.hallStatus === 'cancelled') throw new UserInputError('订单已取消');
        if (cf.thirdPartyNo && cf.thirdPartyState !== 'cancelled') {
            return { ok: true, already: true, thirdPartyNo: cf.thirdPartyNo };
        }

        const channelId = order.channels?.[0]?.id ?? ctx.channelId;
        const cfg = await this.cfgRepo.findOne({ where: { channelId: channelId as any } });
        if (!cfg) throw new UserInputError('店铺未配置履约信息');

        const route = String(cf.fulfillmentRoute ?? '');
        const plan = resolveRoutePlan(route, cfg, provider);
        if (!plan) throw new UserInputError(`路线 ${route} 不支持外部快递`);
        // 在途单以「下单快照」为准，避免中途改配置换运力
        const leg1 = String(cf.deliveryPlan || plan.leg1);
        if (plan.dispatch !== 'external_push' && leg1 !== 'external_courier') {
            throw new UserInputError(`路线 ${route} 当前未启用外部快递`);
        }

        const oCtx = await this.ctxForChannel(channelId);
        const pickup = resolvePickup(plan.route, cfg);
        if (!pickup) throw new UserInputError('店铺取货点经纬度缺失，无法推送外部快递');

        const building = cf.buildingId
            ? await this.connection.rawConnection.getRepository(CampusBuilding).findOne({
                  where: { id: Number(cf.buildingId) as any },
              })
            : null;
        const userPoint: GeoPointLike = {
            name: order.shippingAddress?.fullName ?? '用户',
            address: [building?.name, order.shippingAddress?.streetLine1].filter(Boolean).join(' ') || undefined,
            lat: Number(building?.lat ?? 0),
            lng: Number(building?.lng ?? 0),
            phone: order.shippingAddress?.phoneNumber ?? undefined,
        };
        // 交接点按「本路线」取：下单快照优先，缺失才用店铺当前配置
        const snapPoint =
            cf.handoverPointLat != null && cf.handoverPointLng != null
                ? {
                      name: String(cf.handoverPointName ?? ''),
                      address: cf.handoverPointAddress ?? undefined,
                      lat: Number(cf.handoverPointLat),
                      lng: Number(cf.handoverPointLng),
                  }
                : undefined;
        const effCfg = {
            ...cfg,
            handoverPoints: {
                ...(cfg.handoverPoints ?? {}),
                ...(snapPoint ? { [plan.route]: snapPoint } : {}),
            },
        };
        const dropoff = resolveDropoff(plan.route, plan, effCfg, userPoint);
        if (!dropoff) throw new UserInputError(`路线 ${plan.route} 未配置校园交接点，无法推送外部快递`);
        if (!dropoff.lat || !dropoff.lng) throw new UserInputError('收货点经纬度缺失，无法推送外部快递');

        const delivery = await this.gateway.createDelivery(oCtx, {
            orderId: order.id,
            packageId: String(order.id),
            providerCode: provider,
            providerShopNo: cfg.providerShopNo?.[provider] ?? undefined,
            pickup,
            dropoff,
            items: (order.lines ?? []).map(l => ({ name: l.productVariant?.name ?? '餐品', quantity: l.quantity })),
            remark: cf.note ?? undefined,
        });

        await this.hall.updateOrder(oCtx, orderId, {
            customFields: {
                deliveryPlan: 'external_courier',
                handoverMode: plan.handover ?? '',
                thirdPartyProvider: provider,
                thirdPartyDeliveryOrderId: String(delivery.id),
                thirdPartyNo: delivery.thirdPartyNo ?? delivery.code,
                thirdPartyState: delivery.status,
                thirdPartyFee: delivery.fee ?? null,
                thirdPartyDispatchAt: new Date(),
                handoverPointName: dropoff.name,
                handoverPointAddress: dropoff.address ?? null,
                handoverPointLat: dropoff.lat,
                handoverPointLng: dropoff.lng,
                hallStatus: 'third_party',
                campusCause: 'external_dispatched',
            },
        } as any);

        Logger.info(`订单 ${order.code} 已推送 ${provider}:${delivery.thirdPartyNo}`, loggerCtx);
        return { ok: true, thirdPartyNo: delivery.thirdPartyNo ?? delivery.code, provider };
    }

    /** 取消外部快递配送（商家关单 / 推送失败回落前调用），幂等 */
    async cancel(ctx: RequestContext, orderId: number, reason?: string) {
        const order = await this.orderRepo(ctx).findOne({ where: { id: orderId as any }, relations: ['channels'] });
        if (!order) throw new UserInputError('订单不存在');
        const cf = order.customFields as any;
        if (!cf.thirdPartyDeliveryOrderId) return { ok: true, skipped: true };
        const oCtx = await this.ctxForChannel(order.channels?.[0]?.id ?? ctx.channelId);
        const res = await this.gateway.cancelDelivery(oCtx, Number(cf.thirdPartyDeliveryOrderId), reason);
        if (res.success) {
            await this.hall.updateOrder(oCtx, orderId, {
                customFields: { thirdPartyState: 'cancelled', campusCause: 'third_party_cancelled' },
            } as any);
        }
        return { ok: res.success, reason: res.reason };
    }

    /** 网关回调（由 DeliveryStatusSink 调用） */
    async onDeliveryStatus(
        ctx: RequestContext,
        update: {
            orderId: ID;
            thirdPartyNo: string;
            status: 'pending' | 'accepted' | 'pickup' | 'delivered' | 'cancelled' | 'exception';
            courierName?: string;
            courierPhone?: string;
            reason?: string;
        },
    ): Promise<void> {
        const order = await this.orderRepo(ctx).findOne({
            where: { id: update.orderId as any },
            relations: ['channels', 'customer'],
        });
        if (!order) {
            Logger.warn(`回调订单不存在 #${update.orderId}`, loggerCtx);
            return;
        }
        const channelId = order.channels?.[0]?.id ?? ctx.channelId;
        const oCtx = await this.ctxForChannel(channelId);
        const cf = order.customFields as any;
        const patch: Record<string, unknown> = {
            thirdPartyState: update.status,
            thirdPartyNo: update.thirdPartyNo || cf.thirdPartyNo,
        };
        if (update.courierName) patch.thirdPartyCourierName = update.courierName;
        if (update.courierPhone) patch.thirdPartyCourierPhone = update.courierPhone;

        if (update.status === 'delivered') {
            const next = nextHallStateAfterHandover(String(cf.handoverMode ?? ''));
            patch.handoverAt = new Date();
            if (next.hallStatus === 'open') {
                // R1/R2：送达交接点 → 进大厅接力（统一写 open/hallEnteredAt/campusCause 并提醒骑手）
                await this.hall.updateOrder(oCtx, Number(order.id), {
                    customFields: { ...patch, thirdPartyState: update.status, thirdPartyNo: patch.thirdPartyNo },
                } as any);
                await this.hall.enterHallForHandover(oCtx, Number(order.id), 'external_handover');
                return;
            }
            // R3 外部快递整段直送：直接完成
            patch.hallStatus = 'delivered';
            patch.deliveryStatus = 'delivered';
            patch.deliveredAt = new Date();
        } else if (update.status === 'cancelled' || update.status === 'exception') {
            const route = String(cf.fulfillmentRoute ?? '');
            if (route === 'R2') {
                // R2 回到待推送，由运营中心换一家外部快递
                patch.hallStatus = 'pending_dispatch';
                patch.campusCause = update.status === 'exception' ? 'external_exception' : 'external_cancelled';
            } else {
                // R3 运力失败 → 回抢单大厅，由传信者兜底
                patch.hallStatus = 'open';
                patch.deliveryPlan = 'campus_rider';
                patch.handoverMode = '';
                patch.thirdPartyProvider = '';
                patch.campusCause = 'external_failed_to_hall';
            }
        }

        await this.hall.updateOrder(oCtx, Number(order.id), { customFields: patch } as any);

        if (update.status === 'delivered' && cf.handoverMode === 'direct_to_user') {
            this.notify.user(oCtx, order.id, 'orderDelivered');
        }
    }

    /** 自营快递接单（R1 商户超时转自营 / R3 自营快递池） */
    async acceptOwned(ctx: RequestContext, orderId: number) {
        const order = await this.orderRepo(ctx).findOne({ where: { id: orderId as any } });
        if (!order) throw new UserInputError('订单不存在');
        const cf = order.customFields as any;
        if (!['pending_merchant', 'open', 'owned_pool'].includes(String(cf.hallStatus ?? ''))) {
            throw new UserInputError('订单当前状态不可由自营快递接单');
        }
        await this.hall.updateOrder(ctx, orderId, {
            customFields: {
                deliveryPlan: 'owned',
                hallStatus: 'owned_dispatched',
                assignedAt: new Date(),
                campusCause: 'owned_accepted',
            },
        } as any);
        return { ok: true };
    }

    /** 第一段（商户 / 自营快递）送达校园交接点：R1/R2 进大厅接力，R3 直接完成 */
    async completeFirstLeg(ctx: RequestContext, orderId: number, cause: string) {
        const order = await this.orderRepo(ctx).findOne({ where: { id: orderId as any } });
        if (!order) throw new UserInputError('订单不存在');
        const cf = order.customFields as any;
        const route = String(cf.fulfillmentRoute ?? '');
        if (!['merchant', 'owned'].includes(String(cf.deliveryPlan ?? ''))) {
            throw new UserInputError('当前订单第一段不是商户/自营快递');
        }
        if (route === 'R3') {
            await this.hall.updateOrder(ctx, orderId, {
                customFields: {
                    hallStatus: 'delivered',
                    deliveryStatus: 'delivered',
                    deliveredAt: new Date(),
                    handoverAt: new Date(),
                    campusCause: cause,
                },
            } as any);
            this.notify.user(ctx, order.id, 'orderDelivered');
            return { ok: true, done: true };
        }
        await this.hall.updateOrder(ctx, orderId, {
            customFields: { handoverAt: new Date(), thirdPartyState: '' },
        } as any);
        await this.hall.enterHallForHandover(ctx, orderId, cause);
        return { ok: true, done: false };
    }
}
```

- [ ] **Step 4: 跑测试确认通过**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/campus-delivery-plugin test -- third-party`
Expected: PASS（3 passed）。

- [ ] **Step 5: Commit**

```bash
cd d:\zhao
git add vendure/packages/campus-delivery-plugin/src/third-party-delivery.service.ts vendure/packages/campus-delivery-plugin/src/third-party-delivery.spec.ts
git commit -m "feat(campus): external courier dispatch/callback and first-leg completion"
```

---

## Task 9: 入厅分流与交接接力

**Files:**
- Modify: `d:\zhao\vendure\packages\campus-delivery-plugin\src\hall.service.ts`

- [ ] **Step 1: 重写 `onOrderPlaced`（现文件第 30-83 行整体替换）**

文件头 import 追加：

```ts
import { resolveHandoverPoint, resolveRoutePlan } from './route-matrix';
```

```ts
    async onOrderPlaced(ctx: RequestContext, order: Order) {
        const cf = order.customFields as any;
        const isErrand = cf.orderKind === 'errand';
        const route = String(cf.fulfillmentRoute ?? (isErrand ? 'R5' : ''));
        // 需要派单的只有 R1/R2/R3；R4 到店自取、R5 跑腿走原链路
        if (!isErrand && !['R1', 'R2', 'R3'].includes(route)) return;

        const cfg = await this.connection
            .getRepository(ctx, CampusFulfillmentConfig)
            .findOne({ where: { channelId: ctx.channelId as any } });
        const plan = resolveRoutePlan(route, cfg ?? {});
        // R1/R2 恒接力，必须有校园交接点；缺失则降级为传信者到店取餐直送（不能让订单卡住）
        const needsPoint = route === 'R1' || route === 'R2';
        const point = needsPoint ? resolveHandoverPoint(route as 'R1' | 'R2', cfg ?? {}) : null;
        const degrade = needsPoint && !point;
        // 履约快照：下单时冻结，后续配置变更不影响在途单
        const snapshot = {
            deliveryPlan: degrade ? 'campus_rider' : (plan?.leg1 ?? 'campus_rider'),
            handoverMode: degrade ? '' : (plan?.handover ?? ''),
            thirdPartyProvider: '',
            handoverPointName: point?.name ?? '',
            handoverPointAddress: point?.address ?? '',
            handoverPointLat: point?.lat ?? null,
            handoverPointLng: point?.lng ?? null,
            ...(degrade ? { campusCause: 'no_handover_point' } : {}),
        };
        const locked = await this.slotLock.lock(ctx, order);
        const scheduledAt = cf.scheduledFor ? new Date(cf.scheduledFor).getTime() : NaN;
        const deferred =
            !Number.isNaN(scheduledAt) && scheduledAt - Date.now() > HallService.SCHEDULE_RELEASE_MIN * 60_000;
        const update = (patch: Record<string, unknown>) =>
            this.connection.getRepository(ctx, Order).update(order.id, {
                customFields: {
                    ...snapshot,
                    ...(locked || snapshot.campusCause ? {} : { campusCause: 'slot_full' }),
                    ...patch,
                },
            } as any);

        // R1：商户/自营快递先完成第一段（送到校园交接点），出餐后由商家工作台分流
        if (route === 'R1' && !degrade) {
            if (deferred) {
                await update({ hallStatus: 'scheduled' });
                return;
            }
            await update({ hallStatus: 'pending_merchant' });
            Logger.info(`Order ${order.code} awaiting merchant (R1/${snapshot.deliveryPlan})`, 'CampusHall');
            return;
        }

        // R2：固定外部快递，等运营中心选择提供方推送
        if (route === 'R2' && !degrade) {
            await update({ hallStatus: deferred ? 'scheduled' : 'pending_dispatch' });
            Logger.info(`Order ${order.code} awaiting external push (R2)`, 'CampusHall');
            return;
        }

        // R3：一段到底，按第一段进入对应池
        const leg1 = String(snapshot.deliveryPlan);
        if (deferred) {
            await update({ hallStatus: 'scheduled' });
            return;
        }
        if (leg1 === 'external_courier') {
            await update({ hallStatus: 'pending_dispatch' });
            Logger.info(`Order ${order.code} awaiting external push (R3)`, 'CampusHall');
            return;
        }
        if (leg1 === 'owned') {
            await update({ hallStatus: 'owned_pool' });
            Logger.info(`Order ${order.code} in owned pool (R3)`, 'CampusHall');
            return;
        }
        if (cfg?.merchantConfirmEnabled) {
            await update({ hallStatus: 'pending_merchant' });
            return;
        }
        await update({ hallStatus: 'open', hallEnteredAt: new Date() });
        Logger.info(`Order ${order.code} entered hall (${route}, slotLocked=${locked})`, 'CampusHall');
        this.notifyRiders(ctx, order);
    }
```

`releaseScheduled`（现文件第 86-99 行）改为按路由/快照分流：

> **行为变更（对齐矩阵，需在发布说明中标注）**：R1 此前直接入厅（拾光传信者到店取餐），现按矩阵 R1=商户/自营快递送至校园交接点 改为 `pending_merchant → accepted → merchant_delivering/owned_dispatched → 送达交接点进厅`；R2 为新增路线，下单后先 `pending_dispatch`，等运营推送外部快递。R3 在 campus 模式下保持原行为不变。为避免商户未操作导致卡单，Task 11 Step 3 增加商户接单超时兜底。

```ts
    async releaseScheduled(ctx: RequestContext, order: Order, cfg: CampusFulfillmentConfig | null) {
        const cf = order.customFields as any;
        const route = String(cf.fulfillmentRoute ?? '');
        let next = 'open';
        if (route === 'R1') next = 'pending_merchant';
        else if (route === 'R2' || cf.deliveryPlan === 'external_courier') next = 'pending_dispatch';
        else if (cf.deliveryPlan === 'owned') next = 'owned_pool';
        else if (cfg?.merchantConfirmEnabled) next = 'pending_merchant';

        await this.connection.getRepository(ctx, Order).update(order.id, {
            customFields: next === 'open'
                ? { hallStatus: next, hallEnteredAt: new Date() }
                : { hallStatus: next },
        } as any);
        Logger.info(`Order ${order.code} scheduled → ${next}`, 'CampusHall');
        if (next === 'open') this.notifyRiders(ctx, order);
    }
```

`exitHall`（现文件第 113 行）的状态白名单补新状态，保证取消单能脱厅：

```ts
        const active = ['open', 'pending_merchant', 'accepted', 'scheduled', 'grabbed', 'third_party', 'merchant_delivering', 'owned_pool', 'owned_dispatched', 'pending_dispatch'];
        if (!hs || !active.includes(hs)) return;
```

- [ ] **Step 2: 新增 `enterHallForHandover`（第一段完成 → 拾光传信者接力）**

```ts
    /** 第一段交接完成：订单进校园抢单大厅（R1/R2 接力上楼） */
    async enterHallForHandover(ctx: RequestContext, orderId: number, cause: string): Promise<void> {
        const order = await this.connection.getRepository(ctx, Order).findOne({
            where: { id: orderId as any },
            relations: ['channels'],
        });
        if (!order) {
            Logger.warn(`enterHallForHandover 订单不存在 #${orderId}`, 'CampusHall');
            return;
        }
        await this.updateOrder(ctx, orderId, {
            customFields: {
                hallStatus: 'open',
                hallEnteredAt: new Date(),
                deliveryStatus: 'pending',
                assignedAt: null,
                deliveryStaffId: null,
                campusCause: cause,
            },
        } as any);
        this.notifyRiders(ctx, order);
        Logger.info(`订单 ${order.code} 交接完成进入大厅 (${cause})`, 'CampusHall');
    }
```

import 补 `resolveRoutePlan`：

```ts
import { resolveRoutePlan } from './route-matrix';
```

- [ ] **Step 3: 构建**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/campus-delivery-plugin build`
Expected: 成功。

- [ ] **Step 4: Commit**

```bash
cd d:\zhao
git add vendure/packages/campus-delivery-plugin/src/hall.service.ts
git commit -m "feat(campus): hall routing by delivery matrix and handover entry"
```

---

## Task 10: 商家工作台分流（出餐 / 送交接点 / 自营接单 / 外部推送）

**Files:**
- Modify: `d:\zhao\vendure\packages\campus-delivery-plugin\src\merchant-admin.service.ts`
- Modify: `d:\zhao\vendure\packages\campus-delivery-plugin\src\merchant-admin.resolver.ts`

- [ ] **Step 1: `board()` 接纳新状态并分栏**

`board()` 中 active 过滤（现文件第 82-85 行）改为：

```ts
        const active = orders.filter(o => {
            const s = (o.customFields as any).hallStatus;
            return ['pending_merchant', 'accepted', 'open', 'grabbed', 'third_party', 'merchant_delivering', 'owned_pool', 'owned_dispatched', 'pending_dispatch'].includes(s);
        });
```

`MerchantBoard` 接口追加：

```ts
    thirdParty: MerchantBoardOrder[];      // 外部快递配送中
    merchantDelivering: MerchantBoardOrder[]; // 商户送交接点中
    ownedPool: MerchantBoardOrder[];       // 自营快递待接单
    ownedDispatched: MerchantBoardOrder[]; // 自营快递配送中
    pendingDispatch: MerchantBoardOrder[]; // 等运营推送外部快递（R2 / R3 external）
```

`MerchantBoardOrder` 追加（去掉已废弃的取件码）：

```ts
    hallStatus: string;
    deliveryPlan: string | null;
    thirdPartyProvider: string | null;
    thirdPartyNo: string | null;
    thirdPartyState: string | null;
    thirdPartyCourierName: string | null;
    thirdPartyCourierPhone: string | null;
    handoverMode: string | null;
    handoverPointName: string | null;
    handoverPointAddress: string | null;
```

`toDto` 的 return 对象追加：

```ts
                hallStatus: cf.hallStatus ?? '',
                deliveryPlan: cf.deliveryPlan ?? null,
                thirdPartyProvider: cf.thirdPartyProvider ?? null,
                thirdPartyNo: cf.thirdPartyNo ?? null,
                thirdPartyState: cf.thirdPartyState ?? null,
                thirdPartyCourierName: cf.thirdPartyCourierName ?? null,
                thirdPartyCourierPhone: cf.thirdPartyCourierPhone ?? null,
                handoverMode: cf.handoverMode ?? null,
                handoverPointName: cf.handoverPointName ?? null,
                handoverPointAddress: cf.handoverPointAddress ?? null,
```

分组（接在现 `delivering` 之后，仍用 `active` 下标对齐）：

```ts
        const delivering = dtos.filter((_, i) => cfOf(active[i]).hallStatus === 'grabbed');
        const thirdParty = dtos.filter((_, i) => cfOf(active[i]).hallStatus === 'third_party');
        const merchantDelivering = dtos.filter((_, i) => cfOf(active[i]).hallStatus === 'merchant_delivering');
        const ownedPool = dtos.filter((_, i) => cfOf(active[i]).hallStatus === 'owned_pool');
        const ownedDispatched = dtos.filter((_, i) => cfOf(active[i]).hallStatus === 'owned_dispatched');
        const pendingDispatch = dtos.filter((_, i) => cfOf(active[i]).hallStatus === 'pending_dispatch');
```

返回对象追加 `thirdParty, merchantDelivering, ownedPool, ownedDispatched, pendingDispatch,`（移除 `pickupReady`）。

- [ ] **Step 2: `cookingDone` 按快照分流（现文件第 127-134 行整体替换）**

```ts
    /** 出餐完成：按履约快照分流（R1 商户送点 / R1 自营接单 / R2 等推送 / R3 入池） */
    async cookingDone(ctx: RequestContext, orderId: ID) {
        const order = await this.assertChannelOrder(ctx, orderId, 'accepted');
        const cf = order.customFields as any;
        const cfg = await this.config.getConfig(ctx);
        // 优先用下单快照，配置变更不影响在途单；快照缺失（存量单）才按当前配置解析
        const route = String(cf.fulfillmentRoute ?? '');
        const leg1 = String(cf.deliveryPlan ?? '') || resolveRoutePlan(route, cfg)?.leg1;
        this.notify.user(ctx, order.id as any, 'cookingDone');

        if (route === 'R1') {
            if (leg1 === 'owned') {
                // 商户自送已改为自营快递：出餐即转自营接单
                await this.thirdParty.acceptOwned(ctx, Number(order.id));
                return { ok: true };
            }
            // 商户自送：进入配送中，商户点「已送达交接点」后进厅接力
            await this.hall.updateOrder(ctx, order.id as any, {
                customFields: { hallStatus: 'merchant_delivering', campusCause: 'merchant_delivering' },
            } as any);
            return { ok: true };
        }

        if (route === 'R2' || leg1 === 'external_courier') {
            // 等运营中心选择外部快递推送（不在出餐时自动派单，避免商户替运营做决定）
            await this.hall.updateOrder(ctx, order.id as any, {
                customFields: { hallStatus: 'pending_dispatch', campusCause: 'cooking_done' },
            } as any);
            return { ok: true };
        }

        if (leg1 === 'owned') {
            await this.hall.updateOrder(ctx, order.id as any, {
                customFields: { hallStatus: 'owned_pool', campusCause: 'cooking_done' },
            } as any);
            return { ok: true };
        }

        // 传信者抢单：原逻辑入厅
        await this.hall.updateOrder(ctx, order.id as any, {
            customFields: { hallStatus: 'open', hallEnteredAt: new Date() },
        } as any);
        return { ok: true };
    }
```

构造函数追加：

```ts
        private thirdParty: ThirdPartyDeliveryService,
```

import 补（并入现有 `@vendure/core` 那一行，不要重复 import 同一模块）：

```ts
import { resolveRoutePlan } from './route-matrix';
import { ThirdPartyDeliveryService } from './third-party-delivery.service';
```

**注意：** `campusMerchantCookingDone` 原实现已在出餐时调 `notify.user(..., 'cookingDone')`，保持原样；不要重复发送。

- [ ] **Step 3: 新增工作台操作（`merchant-admin.service.ts`）**

先把 `assertChannelOrder`（现文件第 156-167 行）第三参改为可选，供不需要固定状态校验的新方法复用：

```ts
    private async assertChannelOrder(ctx: RequestContext, orderId: ID, expect?: string) {
        const order = await this.connection.getRepository(ctx, Order).findOne({
            where: { id: orderId as any },
            relations: ['channels'],
        });
        const inChannel = order?.channels?.some(c => String(c.id) === String(ctx.channelId));
        if (!order || !inChannel) throw new UserInputError('订单不存在或不属于当前店铺');
        if (expect && (order.customFields as any).hallStatus !== expect) {
            throw new UserInputError('当前状态不允许该操作');
        }
        return order;
    }
```

再追加：

```ts
    /** 运营中心：推送外部快递（派单时选择 dada / meituan） */
    async dispatchExternal(ctx: RequestContext, orderId: ID, provider: 'dada' | 'meituan') {
        const order = await this.assertChannelOrder(ctx, orderId);
        const cf = (order as any).customFields;
        if (!['pending_dispatch', 'third_party'].includes(String(cf.hallStatus ?? ''))) {
            throw new UserInputError('当前状态不可推送外部快递');
        }
        if (cf.hallStatus === 'third_party' && cf.thirdPartyState && cf.thirdPartyState !== 'cancelled') {
            throw new UserInputError('该订单已有外部快递运单，请先取消再重推');
        }
        return this.thirdParty.dispatchExternal(ctx, Number(orderId), provider);
    }

    /** 取消外部快递推送（换一家重推前调用），幂等 */
    async cancelExternal(ctx: RequestContext, orderId: ID) {
        await this.assertChannelOrder(ctx, orderId);
        return this.thirdParty.cancel(ctx, Number(orderId), '运营取消外部快递');
    }

    /** 自营快递接单（R1 商户超时转自营 / R3 自营池） */
    async acceptOwned(ctx: RequestContext, orderId: ID) {
        await this.assertChannelOrder(ctx, orderId);
        return this.thirdParty.acceptOwned(ctx, Number(orderId));
    }

    /** 商户：已把餐送到校园交接点（R1）→ 进厅接力 */
    async markHandoverArrived(ctx: RequestContext, orderId: ID) {
        const order = await this.assertChannelOrder(ctx, orderId);
        const cf = (order as any).customFields;
        if (cf.hallStatus !== 'merchant_delivering') {
            throw new UserInputError('订单不在商户配送中');
        }
        return this.thirdParty.completeFirstLeg(ctx, Number(orderId), 'merchant_handover');
    }

    /** 自营快递：已送达（R1 交接点 / R3 用户） */
    async markOwnedArrived(ctx: RequestContext, orderId: ID) {
        const order = await this.assertChannelOrder(ctx, orderId);
        const cf = (order as any).customFields;
        if (cf.hallStatus !== 'owned_dispatched') {
            throw new UserInputError('订单不在自营快递配送中');
        }
        return this.thirdParty.completeFirstLeg(ctx, Number(orderId), 'owned_handover');
    }
```

- [ ] **Step 4: Resolver 增加 mutation**

```ts
    @Mutation()
    @Allow(CampusPermissions.CampusMerchant as any)
    async campusDispatchExternal(
        @Ctx() ctx: RequestContext,
        @Args('orderId') orderId: ID,
        @Args('provider') provider: string,
    ) {
        const res: any = await this.service.dispatchExternal(ctx, orderId, provider as 'dada' | 'meituan');
        return {
            provider: res.provider ?? null,
            thirdPartyNo: res.thirdPartyNo ?? null,
            state: 'pending',
        };
    }

    @Mutation()
    @Allow(CampusPermissions.CampusMerchant as any)
    async campusCancelExternal(@Ctx() ctx: RequestContext, @Args('orderId') orderId: ID) {
        return this.service.cancelExternal(ctx, orderId);
    }

    @Mutation()
    @Allow(CampusPermissions.CampusMerchant as any)
    async campusAcceptOwned(@Ctx() ctx: RequestContext, @Args('orderId') orderId: ID) {
        return this.service.acceptOwned(ctx, orderId);
    }

    @Mutation()
    @Allow(CampusPermissions.CampusMerchant as any)
    async campusMarkHandoverArrived(@Ctx() ctx: RequestContext, @Args('orderId') orderId: ID) {
        return this.service.markHandoverArrived(ctx, orderId);
    }

    @Mutation()
    @Allow(CampusPermissions.CampusMerchant as any)
    async campusMarkOwnedArrived(@Ctx() ctx: RequestContext, @Args('orderId') orderId: ID) {
        return this.service.markOwnedArrived(ctx, orderId);
    }
```

**注意：** 权限沿用文件内现有 `CampusPermissions.CampusMerchant`（与 `campusMerchantAcceptOrder` 一致），不要改成 `Permission.UpdateOrder`。

- [ ] **Step 5: 构建**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/campus-delivery-plugin build`
Expected: 成功。

- [ ] **Step 6: Commit**

```bash
cd d:\zhao
git add vendure/packages/campus-delivery-plugin/src/merchant-admin.service.ts vendure/packages/campus-delivery-plugin/src/merchant-admin.resolver.ts
git commit -m "feat(campus): merchant workbench flows for external and owned couriers"
```

---

## Task 11: 派单超时兜底（定时任务）

**Files:**
- Modify: `d:\zhao\vendure\packages\campus-delivery-plugin\src\dispatch-job.service.ts`

- [ ] **Step 1: 扫描范围补新状态**

```ts
            .andWhere(
                "order.customFields.hallStatus IN ('open', 'grabbed', 'pending_merchant', 'accepted', 'scheduled', 'third_party', 'merchant_delivering', 'owned_pool', 'owned_dispatched', 'pending_dispatch')",
            )
```

- [ ] **Step 2: 构造函数注入 `ThirdPartyDeliveryService`**

```ts
        private thirdParty: ThirdPartyDeliveryService,
```

- [ ] **Step 3: R1 商户接单超时 → 转自营快递**

商户接单池的单若商户迟迟不接，按 `merchantAcceptMinutes`（默认 5）自动转自营快递接单，而不是直接甩给拾光传信者（矩阵要求第一段由商户或自营快递完成）：

```ts
            // R1 商户接单超时 → 自动转自营快递（不依赖 merchantConfirmEnabled）
            const acceptStale = orders.filter(o => {
                const cf = o.customFields as any;
                return cf.hallStatus === 'pending_merchant'
                    && cf.deliveryPlan === 'merchant'
                    && now - new Date(o.createdAt).getTime() > (cfg.merchantAcceptMinutes ?? 5) * 60_000;
            });
            for (const o of acceptStale) {
                try {
                    await this.thirdParty.acceptOwned(ctx, Number(o.id));
                    Logger.warn(`Order ${o.code} merchant accept timeout, assigned to owned courier`, 'CampusDispatch');
                    (o.customFields as any).hallStatus = 'owned_dispatched';
                } catch (e: any) {
                    Logger.warn(`订单 ${o.code} 转自营失败: ${e?.message ?? e}`, 'CampusDispatch');
                }
            }
```

- [ ] **Step 4: R1 商户已接单但久未送达交接点 → 回落校园大厅（兜底防卡单）**

```ts
            // 商户自送久未送达交接点 → 退化为传信者到档口取餐（最后兜底）
            const deliveringStale = orders.filter(o => {
                const cf = o.customFields as any;
                return cf.hallStatus === 'merchant_delivering'
                    && now - new Date(cf.handoverAt ?? o.updatedAt ?? o.createdAt).getTime() > (cfg.merchantAutoOpenMinutes ?? 15) * 60_000;
            });
            for (const o of deliveringStale) {
                await this.hall.updateOrder(ctx, Number(o.id), {
                    customFields: {
                        deliveryPlan: 'campus_rider',
                        handoverMode: '',
                        campusCause: 'merchant_timeout_fallback',
                    },
                } as any);
                await this.hall.enterHallForHandover(ctx, Number(o.id), 'merchant_timeout_fallback');
                Logger.warn(`Order ${o.code} merchant delivering timeout, fallback to campus hall`, 'CampusDispatch');
                (o.customFields as any).hallStatus = 'open';
            }
```

（`merchantAcceptMinutes` / `merchantAutoOpenMinutes`：前者随 Task 6 实体新增，后者复用既有店铺配置字段；`handoverAt` 此时为空，`updatedAt` 兜底。）

- [ ] **Step 5: 外部快递未推送 / 已推送未接单 的超时回落**

```ts
            // 等运营推送超时（R2 固定、R3 选外部）→ 退回抢单大厅由传信者兜底
            const pushStale = orders.filter(o => {
                const cf = o.customFields as any;
                return cf.hallStatus === 'pending_dispatch'
                    && now - new Date(o.updatedAt ?? o.createdAt).getTime() > (cfg.externalPushTimeoutMinutes ?? 10) * 60_000;
            });
            for (const o of pushStale) {
                await this.hall.updateOrder(ctx, Number(o.id), {
                    customFields: {
                        deliveryPlan: 'campus_rider',
                        handoverMode: '',
                        thirdPartyProvider: '',
                        campusCause: 'external_push_timeout',
                    },
                } as any);
                await this.hall.enterHallForHandover(ctx, Number(o.id), 'external_push_timeout');
                Logger.warn(`Order ${o.code} external push timeout, fallback to hall`, 'CampusDispatch');
                (o.customFields as any).hallStatus = 'open';
            }

            // 已推送但外部快递长时间不接单/不取货 → 取消并退回抢单大厅
            const tpStale = orders.filter(o => {
                const cf = o.customFields as any;
                if (cf.hallStatus !== 'third_party' || !cf.thirdPartyDispatchAt) return false;
                return now - new Date(cf.thirdPartyDispatchAt).getTime() > (cfg.externalFallbackMinutes ?? 20) * 60_000;
            });
            for (const o of tpStale) {
                try {
                    await this.thirdParty.cancel(ctx, Number(o.id), '外部快递超时回落');
                } catch (e: any) {
                    Logger.warn(`订单 ${o.code} 取消外部快递失败: ${e?.message ?? e}`, 'CampusDispatch');
                }
                await this.hall.updateOrder(ctx, Number(o.id), {
                    customFields: {
                        deliveryPlan: 'campus_rider',
                        handoverMode: '',
                        thirdPartyProvider: '',
                        thirdPartyState: 'exception',
                        campusCause: 'external_timeout_fallback',
                    },
                } as any);
                await this.hall.enterHallForHandover(ctx, Number(o.id), 'external_timeout_fallback');
                Logger.warn(`Order ${o.code} external courier timeout, fallback to hall`, 'CampusDispatch');
                (o.customFields as any).hallStatus = 'open';
            }
```

（插在 `if (cfg)` 内、原有 T2 强派之前；`externalPushTimeoutMinutes` / `externalFallbackMinutes` 两个配置项按 Task 6 Step 1 的 `providerShopNo` 同款方式补进实体，默认 10 / 20。）

- [ ] **Step 6: 构建**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/campus-delivery-plugin build`
Expected: 成功。

- [ ] **Step 7: Commit**

```bash
cd d:\zhao
git add vendure/packages/campus-delivery-plugin/src/dispatch-job.service.ts
git commit -m "feat(campus): timeouts transfer R1 to owned courier and fall back external legs to hall"
```

---

## Task 12: 插件注册 + Admin/Shop GraphQL

**Files:**
- Modify: `d:\zhao\vendure\packages\campus-delivery-plugin\src\campus-delivery.plugin.ts`

- [ ] **Step 1: 注册服务与回调**

`providers` 增加 `ThirdPartyDeliveryService`，并注册字符串 token（网关 `init()` 也会按这个 token 兜底解析，双保险）：

```ts
        ThirdPartyDeliveryService,
        { provide: 'DeliveryStatusSink', useExisting: ThirdPartyDeliveryService },
```

`onApplicationBootstrap()` 末尾（现文件第 790 行 `this.injector.get(DispatchJobService).start();` 之后）追加同步注册块：

```ts
        try {
            const gateway = new Injector(this.moduleRef).get('DeliveryGatewayService') as any;
            if (gateway?.registerStatusSink) {
                gateway.registerStatusSink({
                    onDeliveryStatus: (ctx: RequestContext, update: any) =>
                        this.thirdParty.onDeliveryStatus(ctx, update),
                });
                Logger.info('DeliveryStatusSink 已注册到 DeliveryGatewayService', 'CampusDelivery');
            }
        } catch (e: any) {
            Logger.warn(`注册 DeliveryStatusSink 失败（未装 delivery-gateway-plugin？）: ${e?.message ?? e}`, 'CampusDelivery');
        }
```

构造函数（现文件第 732-740 行）追加 `private thirdParty: ThirdPartyDeliveryService,`（`moduleRef` 已存在，直接复用；`onApplicationBootstrap` 返回 `void`，此块不要加 `await`）。

- [ ] **Step 2: 补齐既有 admin schema（店铺配置 + 商家看板）**

`CampusStoreConfigWithChannel` 与 `CampusStoreConfigInput`（plugin 第 285-332 行，实测）同时追加：

```graphql
        routeFirstLeg: [CampusRouteFirstLeg!]
        handoverPoints: [CampusHandoverPoint!]
        providerShopNo: [CampusProviderShopNo!]
        merchantAcceptMinutes: Int
        externalPushTimeoutMinutes: Int
        externalFallbackMinutes: Int
        storeLat: Float
        storeLng: Float
```

输出对象与入参类型（放在同一 schema 文件顶部类型区）：

```graphql
    type CampusRouteFirstLeg {
        route: String!      # R1 / R3
        carrier: String!    # R1: merchant|owned；R3: campus|owned|external
    }

    input CampusRouteFirstLegInput {
        route: String!
        carrier: String!
    }

    type CampusHandoverPoint {
        route: String!      # R1=校园交接点，R2=校园交接点
        name: String!
        address: String
        phone: String
        lat: Float!
        lng: Float!
    }

    input CampusHandoverPointInput {
        route: String!
        name: String!
        address: String
        phone: String
        lat: Float!
        lng: Float!
    }

    type CampusProviderShopNo {
        provider: String!   # dada / meituan
        shopNo: String!
    }

    input CampusProviderShopNoInput {
        provider: String!
        shopNo: String!
    }
```

`CampusStoreConfigInput` 里对应写 `routeFirstLeg: [CampusRouteFirstLegInput!]`、`handoverPoints: [CampusHandoverPointInput!]`、`providerShopNo: [CampusProviderShopNoInput!]`（其余同上）。

（实体对象 → 数组的转换已在 Task 6 Step 2 的 `waimai-store.service.ts#toConfigView` 完成，此处只补 schema，勿重复实现。）

`MerchantBoardOrder` 追加：

```graphql
        hallStatus: String
        deliveryPlan: String
        thirdPartyProvider: String
        thirdPartyNo: String
        thirdPartyState: String
        thirdPartyCourierName: String
        thirdPartyCourierPhone: String
        handoverMode: String
        handoverPointName: String
        handoverPointAddress: String
```

`CampusMerchantBoard` 追加：

```graphql
        thirdParty: [MerchantBoardOrder!]!
        merchantDelivering: [MerchantBoardOrder!]!
        ownedPool: [MerchantBoardOrder!]!
        ownedDispatched: [MerchantBoardOrder!]!
        pendingDispatch: [MerchantBoardOrder!]!
```

- [ ] **Step 3: Admin schema 追加外部快递类型与 mutation**

```graphql
    type CampusExternalDelivery {
        provider: String
        thirdPartyNo: String
        state: String
    }

    type CampusDeliveryActionResult {
        ok: Boolean!
        reason: String
    }
```

`extend type Mutation` 追加：

```graphql
        campusDispatchExternal(orderId: ID!, provider: String!): CampusExternalDelivery!
        campusCancelExternal(orderId: ID!): CampusDeliveryActionResult!
        campusAcceptOwned(orderId: ID!): CampusDeliveryActionResult!
        campusMarkHandoverArrived(orderId: ID!): CampusDeliveryActionResult!
        campusMarkOwnedArrived(orderId: ID!): CampusDeliveryActionResult!
```

`campusDispatchExternal` 的 resolver 映射已在 Task 10 Step 4 完成，此处只声明类型，勿在 schema 步骤重复写 resolver。

- [ ] **Step 4: Shop schema 追加 C 端字段（挂在 Order 上，随订单查询一次取回）**

```graphql
    type CampusOrderDelivery {
        deliveryPlan: String
        handoverMode: String
        provider: String
        thirdPartyNo: String
        state: String
        courierName: String
        courierPhone: String
        handoverPointName: String
        handoverPointAddress: String
        handoverAt: DateTime
    }

    extend type Order {
        campusOrderDelivery: CampusOrderDelivery
    }
```

Resolver 实现（`HallShopResolver`，字段解析器；`orderByCode`/`myOrders` 已做归属校验，父对象即已授权订单，无需再查库）：import 补 `Parent, ResolveField`：

```ts
import { Args, Int, Mutation, Parent, Query, ResolveField, Resolver } from '@nestjs/graphql';
```

```ts
    @ResolveField('campusOrderDelivery')
    async campusOrderDelivery(@Ctx() ctx: RequestContext, @Parent() order: Order) {
        if (!order) return null;
        const cf = order.customFields as any;
        return {
            deliveryPlan: cf.deliveryPlan ?? null,
            handoverMode: cf.handoverMode ?? null,
            provider: cf.thirdPartyProvider ?? null,
            thirdPartyNo: cf.thirdPartyNo ?? null,
            state: cf.thirdPartyState ?? null,
            courierName: cf.thirdPartyCourierName ?? null,
            courierPhone: cf.thirdPartyCourierPhone ?? null,
            handoverPointName: cf.handoverPointName ?? null,
            handoverPointAddress: cf.handoverPointAddress ?? null,
            handoverAt: cf.handoverAt ?? null,
        };
    }
```


- [ ] **Step 5: 构建**

Run: `cd d:\zhao\vendure; pnpm --filter @vendure/campus-delivery-plugin build`
Expected: 成功。

- [ ] **Step 6: Commit**

```bash
cd d:\zhao
git add vendure/packages/campus-delivery-plugin/src/campus-delivery.plugin.ts
git commit -m "feat(campus): register third-party service, sink and GraphQL APIs"
```

---

## Task 13: 管理端（店铺配置 + 商家工作台）

**Files:**
- Modify: `d:\zhao\vshop\web-admin\src\apis\campus.ts`
- Modify: `d:\zhao\vshop\web-admin\src\pages\campus\config.vue`
- Modify: `d:\zhao\vshop\web-admin\src\pages\campus\merchant.vue`

- [ ] **Step 1: API 层**

`CampusStoreConfig` / `Input` / `FIELDS` 追加 2.1 同名字段（`routeFirstLeg` / `handoverPoints` / `providerShopNo` / `merchantAcceptMinutes` / `externalPushTimeoutMinutes` / `externalFallbackMinutes` / `storeLat` / `storeLng`）；`FRAGMENT` 同步。

新增 mutation 调用（沿用文件内 `getAdminClient().request` 写法）：

```ts
export interface CampusExternalDelivery {
  provider: string | null;
  thirdPartyNo: string | null;
  state: string | null;
}

export interface CampusDeliveryActionResult {
  ok: boolean;
  reason: string | null;
}

/** 运营中心推送外部快递：provider 为 dada / meituan */
export async function campusDispatchExternal(orderId: string, provider: 'dada' | 'meituan'): Promise<CampusExternalDelivery> {
  const res = await getAdminClient().request<{ campusDispatchExternal: CampusExternalDelivery }>(
    `mutation ($orderId: ID!, $provider: String!) {
      campusDispatchExternal(orderId: $orderId, provider: $provider) { provider thirdPartyNo state }
    }`,
    { orderId, provider },
  );
  return res.campusDispatchExternal;
}

export async function campusCancelExternal(orderId: string): Promise<boolean> {
  const res = await getAdminClient().request<{ campusCancelExternal: CampusDeliveryActionResult }>(
    `mutation ($orderId: ID!) { campusCancelExternal(orderId: $orderId) { ok reason } }`,
    { orderId },
  );
  return res.campusCancelExternal.ok;
}

export async function campusAcceptOwned(orderId: string): Promise<boolean> {
  const res = await getAdminClient().request<{ campusAcceptOwned: CampusDeliveryActionResult }>(
    `mutation ($orderId: ID!) { campusAcceptOwned(orderId: $orderId) { ok reason } }`,
    { orderId },
  );
  return res.campusAcceptOwned.ok;
}

export async function campusMarkHandoverArrived(orderId: string): Promise<boolean> {
  const res = await getAdminClient().request<{ campusMarkHandoverArrived: CampusDeliveryActionResult }>(
    `mutation ($orderId: ID!) { campusMarkHandoverArrived(orderId: $orderId) { ok reason } }`,
    { orderId },
  );
  return res.campusMarkHandoverArrived.ok;
}

export async function campusMarkOwnedArrived(orderId: string): Promise<boolean> {
  const res = await getAdminClient().request<{ campusMarkOwnedArrived: CampusDeliveryActionResult }>(
    `mutation ($orderId: ID!) { campusMarkOwnedArrived(orderId: $orderId) { ok reason } }`,
    { orderId },
  );
  return res.campusMarkOwnedArrived.ok;
}
```

- [ ] **Step 2: `config.vue` 新增「配送方式」区块（按路线一行，链路 + 第一段承运）**

设计要点：一条路线一行，先给商户看**这条路线怎么走、要不要接力**，再给「第一段由谁送」的选择。只有 R1（商户/自营快递）与 R3（拾光传信者/自营快递/外部快递）有选择器；R2 固定外部快递，只填校园交接点；R4/R5 只读展示。**不出现美团/达达选择器**。

常量：

```ts
type RouteMeta = {
  code: string;
  labelKey: string;
  chainKey: string;
  relay: boolean;
  /** 是否出现「第一段由谁送」选择器 */
  configurable: boolean;
  options: Array<{ value: string; labelKey: string }>;
};
const MERCHANT_OPT = { value: 'merchant', labelKey: 'campusConfig.carrierMerchant' };
const OWNED_OPT = { value: 'owned', labelKey: 'campusConfig.carrierOwned' };
const CAMPUS_OPT = { value: 'campus', labelKey: 'campusConfig.carrierCampus' };
const EXTERNAL_OPT = { value: 'external', labelKey: 'campusConfig.carrierExternal' };
const ROUTE_META: RouteMeta[] = [
  { code: 'R1', labelKey: 'campusConfig.r1', chainKey: 'campusConfig.chainR1', relay: true,
    configurable: true, options: [MERCHANT_OPT, OWNED_OPT] },
  { code: 'R2', labelKey: 'campusConfig.r2', chainKey: 'campusConfig.chainR2', relay: true,
    configurable: false, options: [] },
  { code: 'R3', labelKey: 'campusConfig.r3', chainKey: 'campusConfig.chainR3', relay: false,
    configurable: true, options: [CAMPUS_OPT, OWNED_OPT, EXTERNAL_OPT] },
  { code: 'R4', labelKey: 'campusConfig.r4', chainKey: 'campusConfig.chainR4', relay: false,
    configurable: false, options: [] },
  { code: 'R5', labelKey: 'campusConfig.r5', chainKey: 'campusConfig.chainR5', relay: false,
    configurable: false, options: [] },
];
/** 有「第一段由谁送」选择器的路线 */
const CARRIER_ROUTES = ['R1', 'R3'];
/** 需要配校园交接点的路线（R1/R2 恒接力） */
const POINT_ROUTES = ['R1', 'R2'];
```

（原文件顶部 `ROUTES` 常量保留给「开通哪些路线」的多选，仍是 R1–R5。）

`CardForm` 追加：

```ts
  /** R1/R2/R3 一行一表单：R1/R3 用 carrier，R1/R2 用交接点字段 */
  routeForms: Array<{ code: string; carrier: string; name: string; phone: string; address: string; lat: string; lng: string }>;
  providerShopNoDada: string;
  providerShopNoMeituan: string;
  merchantAcceptMinutes: string;
  externalPushTimeoutMinutes: string;
  externalFallbackMinutes: string;
  storeLat: string;
  storeLng: string;
```

`toForm` 追加（交接点按路线各存一个：R1、R2 各自独立）：

```ts
  routeForms: ['R1', 'R2', 'R3'].map(code => {
    const carrier = (c.routeFirstLeg ?? []).find(x => x.route === code)?.carrier
      ?? ({ R1: 'merchant', R2: 'external', R3: 'campus' } as Record<string, string>)[code];
    const p = (c.handoverPoints ?? []).find(x => x.route === code);
    return {
      code,
      carrier,
      name: p?.name ?? '',
      phone: p?.phone ?? '',
      address: p?.address ?? '',
      lat: p?.lat != null ? String(p.lat) : '',
      lng: p?.lng != null ? String(p.lng) : '',
    };
  }),
  providerShopNoDada: (c.providerShopNo ?? []).find(x => x.provider === 'dada')?.shopNo ?? '',
  providerShopNoMeituan: (c.providerShopNo ?? []).find(x => x.provider === 'meituan')?.shopNo ?? '',
  merchantAcceptMinutes: String(c.merchantAcceptMinutes ?? 5),
  externalPushTimeoutMinutes: String(c.externalPushTimeoutMinutes ?? 10),
  externalFallbackMinutes: String(c.externalFallbackMinutes ?? 20),
  storeLat: c.storeLat != null ? String(c.storeLat) : '',
  storeLng: c.storeLng != null ? String(c.storeLng) : '',
```

`save()` 入参追加（空交接点不发，后端有跨字段校验兜底）：

```ts
    routeFirstLeg: f.routeForms
      .filter(rf => CARRIER_ROUTES.includes(rf.code))
      .map(rf => ({ route: rf.code, carrier: rf.carrier })),
    handoverPoints: f.routeForms
      .filter(rf => POINT_ROUTES.includes(rf.code) && rf.name && rf.lat !== '' && rf.lng !== '')
      .map(rf => ({
        route: rf.code,
        name: rf.name,
        phone: rf.phone || null,
        address: rf.address || null,
        lat: Number(rf.lat),
        lng: Number(rf.lng),
      })),
    providerShopNo: [
      { provider: 'dada', shopNo: f.providerShopNoDada },
      { provider: 'meituan', shopNo: f.providerShopNoMeituan },
    ].filter(x => !!x.shopNo),
    merchantAcceptMinutes: Number(f.merchantAcceptMinutes || 5),
    externalPushTimeoutMinutes: Number(f.externalPushTimeoutMinutes || 10),
    externalFallbackMinutes: Number(f.externalFallbackMinutes || 20),
    storeLat: f.storeLat === '' ? null : Number(f.storeLat),
    storeLng: f.storeLng === '' ? null : Number(f.storeLng),
```

模板区块（插在「打印设置」之前，只渲染已开通的路线）：

```html
<view class="sec-t">{{ $t('campusConfig.deliverySection') }}</view>
<view class="notify-tip">{{ $t('campusConfig.deliveryTip') }}</view>

<view v-for="meta in ROUTE_META.filter(m => card.form.routesEnabled.includes(m.code))" :key="meta.code" class="route-cfg">
  <view class="route-cfg-hd">
    <text class="route-cfg-name">{{ $t(meta.labelKey) }}</text>
    <text class="route-cfg-relay">{{ $t(meta.relay ? 'campusConfig.relayYes' : 'campusConfig.relayNo') }}</text>
  </view>
  <text class="route-cfg-chain">{{ $t(meta.chainKey) }}</text>

  <template v-if="meta.configurable">
    <view class="label">{{ $t('campusConfig.firstLeg') }}</view>
    <view class="chips">
      <view v-for="o in meta.options" :key="o.value" class="chip"
        :class="{ on: routeFormOf(card, meta.code).carrier === o.value }"
        @click="routeFormOf(card, meta.code).carrier = o.value">{{ $t(o.labelKey) }}</view>
    </view>
  </template>

  <!-- 校园交接点：R1、R2 各一个，恒接力 -->
  <template v-if="POINT_ROUTES.includes(meta.code)">
    <view class="label">{{ $t('campusConfig.handoverPoint') }}</view>
    <input class="ipt" v-model="routeFormOf(card, meta.code).name" :placeholder="$t('campusConfig.handoverPointName')" />
    <input class="ipt" v-model="routeFormOf(card, meta.code).phone" :placeholder="$t('campusConfig.handoverPointPhone')" />
    <input class="ipt" v-model="routeFormOf(card, meta.code).address" :placeholder="$t('campusConfig.handoverPointAddress')" />
    <view class="row">
      <input class="ipt half" v-model="routeFormOf(card, meta.code).lat" :placeholder="$t('campusConfig.lat')" />
      <input class="ipt half" v-model="routeFormOf(card, meta.code).lng" :placeholder="$t('campusConfig.lng')" />
    </view>
  </template>
</view>

<view class="sec-t">{{ $t('campusConfig.platformSection') }}</view>
<view class="notify-tip">{{ $t('campusConfig.platformTip') }}</view>
<view class="row">
  <input class="ipt half" v-model="card.form.storeLat" :placeholder="$t('campusConfig.storeLat')" />
  <input class="ipt half" v-model="card.form.storeLng" :placeholder="$t('campusConfig.storeLng')" />
</view>
<input class="ipt" v-model="card.form.providerShopNoDada" :placeholder="$t('campusConfig.shopNoDada')" />
<input class="ipt" v-model="card.form.providerShopNoMeituan" :placeholder="$t('campusConfig.shopNoMeituan')" />
<input class="ipt" v-model="card.form.merchantAcceptMinutes" :placeholder="$t('campusConfig.merchantAcceptMinutes')" />
<input class="ipt" v-model="card.form.externalPushTimeoutMinutes" :placeholder="$t('campusConfig.externalPushTimeout')" />
<input class="ipt" v-model="card.form.externalFallbackMinutes" :placeholder="$t('campusConfig.externalFallback')" />
```

一个小 helper（模板只读，不写业务逻辑）：

```ts
function routeFormOf(card: Card, code: string) {
  return card.form.routeForms.find(rf => rf.code === code)!;
}
```

样式追加（沿用页面现有 `$wa-*` 变量）：

```scss
.route-cfg { border: 1.5px solid $wa-rule; border-radius: $wa-radius; padding: 20rpx 24rpx; margin-bottom: 16rpx; }
.route-cfg-hd { display: flex; align-items: center; justify-content: space-between; }
.route-cfg-name { font-size: 28rpx; color: $wa-ink; font-weight: 600; }
.route-cfg-relay { font-size: 22rpx; color: $wa-muted; }
.route-cfg-chain { display: block; font-size: 24rpx; color: $wa-muted; padding: 8rpx 0 16rpx; }
.chips { display: flex; gap: 16rpx; flex-wrap: wrap; }
.chip { padding: 12rpx 24rpx; font-size: 24rpx; color: $wa-muted; border: 1.5px solid $wa-rule; border-radius: $wa-radius; }
.chip.on { color: $wa-accent; border-color: $wa-accent; font-weight: 600; }
.label { font-size: 24rpx; color: $wa-ink; padding: 16rpx 0 8rpx; }
.ipt { font-size: 26rpx; padding: 14rpx 0; border-bottom: 1rpx solid $wa-rule; }
.row { display: flex; gap: 16rpx; }
.half { flex: 1; }
```

- [ ] **Step 3: `merchant.vue` 新分栏与按钮**

`TABS` 追加：

```ts
  { key: 'pendingDispatch', labelKey: 'campusMerchant.tabPendingDispatch' },
  { key: 'thirdParty', labelKey: 'campusMerchant.tabThirdParty' },
  { key: 'ownedPool', labelKey: 'campusMerchant.tabOwnedPool' },
  { key: 'ownedDispatched', labelKey: 'campusMerchant.tabOwnedDispatched' },
  { key: 'merchantDelivering', labelKey: 'campusMerchant.tabMerchantDelivering' },
```

`listOf` 追加：

```ts
  pendingDispatch: () => board.value?.pendingDispatch ?? [],
  thirdParty: () => board.value?.thirdParty ?? [],
  ownedPool: () => board.value?.ownedPool ?? [],
  ownedDispatched: () => board.value?.ownedDispatched ?? [],
  merchantDelivering: () => board.value?.merchantDelivering ?? [],
```

订单卡操作区追加（在现有 `accept` / `cookingDone` 按钮之后）：

```html
<!-- 运营中心：选择外部快递推送（R2 固定、R3 选 external） -->
<button v-if="o.hallStatus === 'pending_dispatch'" class="btn" @click="dispatchExt(o, 'dada')">
  {{ $t('campusMerchant.pushDada') }}
</button>
<button v-if="o.hallStatus === 'pending_dispatch'" class="btn ghost" @click="dispatchExt(o, 'meituan')">
  {{ $t('campusMerchant.pushMeituan') }}
</button>
<button v-if="o.hallStatus === 'third_party'" class="btn ghost" @click="cancelTp(o)">
  {{ $t('campusMerchant.cancelExternal') }}
</button>
<!-- 自营快递接单（R1 商户超时转自营 / R3 自营池） -->
<button v-if="o.hallStatus === 'owned_pool'" class="btn" @click="acceptOwned(o)">
  {{ $t('campusMerchant.acceptOwned') }}
</button>
<!-- 自营快递送达：R1 到交接点进厅，R3 直接完成 -->
<button v-if="o.hallStatus === 'owned_dispatched'" class="btn" @click="ownedArrived(o)">
  {{ $t('campusMerchant.markOwnedArrived') }}
</button>
<!-- 商户自送（R1）：送达校园交接点 → 进厅接力 -->
<button v-if="o.hallStatus === 'merchant_delivering'" class="btn" @click="handoverArrived(o)">
  {{ $t('campusMerchant.markHandoverArrived') }}
</button>
```

展示卡片追加：

```html
<view v-if="o.thirdPartyNo" class="tp-line">
  {{ providerLabel(o.thirdPartyProvider) }} · {{ o.thirdPartyNo }} · {{ o.thirdPartyState }}
</view>
<view v-if="o.thirdPartyCourierName" class="tp-line">
  {{ o.thirdPartyCourierName }} {{ o.thirdPartyCourierPhone }}
</view>
<view v-if="o.handoverPointName" class="tp-line">{{ o.handoverPointName }} {{ o.handoverPointAddress }}</view>
```

脚本方法：

```ts
/** 外部快递 provider 只在这里（运营派单时）出现，不在店铺配置里选 */
function providerLabel(p: string | null | undefined) {
  return p === 'dada' ? '达达' : p === 'meituan' ? '美团' : '—';
}
async function dispatchExt(o: any, provider: 'dada' | 'meituan') {
  await campusDispatchExternal(String(o.id), provider);
  await refresh();
}
async function cancelTp(o: any) {
  await campusCancelExternal(String(o.id));
  await refresh();
}
async function acceptOwned(o: any) {
  await campusAcceptOwned(String(o.id));
  await refresh();
}
async function ownedArrived(o: any) {
  await campusMarkOwnedArrived(String(o.id));
  await refresh();
}
async function handoverArrived(o: any) {
  await campusMarkHandoverArrived(String(o.id));
  await refresh();
}
```

并在 `merchant.vue` 的 import 中补这 5 个 API 函数。

`MerchantBoardOrder` 类型补 `hallStatus`、`deliveryPlan`、`thirdParty*`、`handover*`。

- [ ] **Step 4: 构建**

Run: `cd d:\zhao\vshop; pnpm --filter web-admin build`
Expected: 成功（若 filter 名不同，直接在该目录 `pnpm build`）。

- [ ] **Step 5: Commit**

```bash
cd d:\zhao
git add vshop/web-admin/src/apis/campus.ts vshop/web-admin/src/pages/campus/config.vue vshop/web-admin/src/pages/campus/merchant.vue
git commit -m "feat(admin): delivery carrier config and workbench actions"
```

---

## Task 14: C 端（waimai）路线文案与配送卡

**Files:**
- Modify: `d:\zhao\waimai\src\utils\store-display.ts`
- Modify: `d:\zhao\waimai\src\utils\timeline.ts`
- Modify: `d:\zhao\waimai\src\pkg-order\pages\order-detail.vue`
- Modify: `d:\zhao\waimai\src\pkg-rider\pages\rider-home.vue`
- Modify: `d:\zhao\waimai\src\pkg-rider\pages\rider-delivering.vue`
- Modify: `d:\zhao\waimai\src\api\fragments.ts`

> `src/utils/errand.ts` 的 `filterCampusRoutes` 现状已是只放行 R1/R2/R3，无需改动；`checkout.vue` 的 `routeChoice` 现状也只有 `'R3' | 'R1' | 'R2'`，本次不动。R6 已取消，**不要新增任何 R6 相关入口或文案**。

- [ ] **Step 1: 路线文案与拾光传信者端接力标记**

`src/utils/store-display.ts` 第 16-23 行改为（术语统一为「商户 / 自营快递 / 外部快递 / 拾光传信者」）：

```ts
const ROUTE_LABELS: Record<string, string> = {
    R1: '商户/自营快递 + 拾光达接力',
    R2: '外部快递 + 拾光达接力',
    R3: '传信者/自营/外部快递直送',
    R4: '到店自取',
    R5: '校内跑腿',
};
const ROUTE_PRIORITY = ['R1', 'R3', 'R2', 'R4', 'R5'];
```

R1、R2 恒为两段（第一段不同、第二段都是拾光传信者），拾光传信者端两条路线都按「接力单」展示：

```ts
// waimai/src/pkg-rider/pages/rider-home.vue 第 26 行
{{ ['R1', 'R2'].includes(t.customFields?.fulfillmentRoute ?? '') ? $t('riderHome.routeR1') : $t('riderHome.routeDirect') }}

// waimai/src/pkg-rider/pages/rider-delivering.vue 第 27、58 行
{{ ['R1', 'R2'].includes(o.customFields?.fulfillmentRoute ?? '') ? $t('riderDelivering.relay') : $t('riderDelivering.direct') }}
```

`riderHome.routeR1` 文案改为「接力单（到校园交接点取货）」/ "Relay order (pickup at the campus handover point)"；`riderDelivering.relay` 改为「接力 · 校园交接点取货」/ "Relay · pickup at campus handover point"（R1 的交接点由商户/自营快递送达，R2 由外部快递送达，拾光传信者端无需区分）。

`src/utils/order-badge.ts` 保持不变（R1/R3 按 `deliveryStatus` 显示徽标）；R2 的进度由 `leg1Status` 卡片表达，不纳入徽标。

`src/utils/timeline.ts` 整体替换 `buildTimeline`（新增第 5 个参数 `opts`，按订单快照 `deliveryPlan` 分支；`deliveryStatus` 仍只表达第二段拾光传信者）：

```ts
export interface TimelineOpts {
    /** 订单快照：merchant | owned | external_courier | campus_rider | self_pickup */
    deliveryPlan?: string | null;
    /** 外部快递进度（delivery-gateway 的 state）：pending/accepted/pickup/delivered */
    thirdPartyState?: string | null;
    /** 第一段送达交接点时间（商户/自营/外部快递），用于点亮「已到交接点」 */
    handoverAt?: string | null;
}

/** 外部快递进度：pending 1 / accepted 2 / pickup 3 / delivered 4 */
function thirdPartyProgress(state: string | null | undefined): number {
    switch ((state ?? '').toLowerCase()) {
        case 'pending': return 1;
        case 'accepted': return 2;
        case 'pickup': return 3;
        case 'delivered': return 4;
        default: return 0;
    }
}

export function buildTimeline(
    route: string | null,
    hallStatus: string | null,
    deliveryStatus: string | null,
    leg1Status?: string | null,
    opts?: TimelineOpts,
): TimelineNode[] {
    const p = deliveryProgress(deliveryStatus);
    const tp = thirdPartyProgress(opts?.thirdPartyState);
    const hs = (hallStatus ?? '').toLowerCase();
    const plan = opts?.deliveryPlan ?? '';

    if (hs === 'scheduled') {
        return [
            { key: 'scheduled', label: '预约单 · 到点前30分钟自动进入调度', done: false },
            { key: 'merchant_accept', label: '商家接单', done: false },
            ...buildTimeline(route, null, null, leg1Status, opts).slice(1).filter(n => n.key !== 'merchant_accept'),
        ];
    }

    // R1 / R2：恒两段。第一段商户/自营快递（R1）或外部快递（R2），第二段传信者
    if (route === 'R1' || route === 'R2') {
        // 第一段完成：外部快递 delivered / 有 handoverAt / 已进大厅（open=等传信者）
        const handed = tp >= 4 || !!opts?.handoverAt || ['open', 'grabbed', 'delivered'].includes(hs);
        const externalFirstLeg = route === 'R2' || plan === 'external_courier';
        const ownedFirstLeg = route === 'R1' && plan === 'owned';
        return [
            { key: 'merchant_accept', label: '商家接单', done: true },
            {
                key: 'leg1_dispatch',
                label: externalFirstLeg ? '外部快递接单' : ownedFirstLeg ? '自营快递接单' : '商户接单配送',
                done: externalFirstLeg ? tp >= 2 : true,
            },
            {
                key: 'leg1_arrive',
                label: externalFirstLeg ? '外部快递已送达交接点' : ownedFirstLeg ? '自营快递已送达交接点' : '商户已送达交接点',
                done: handed,
            },
            { key: 'handover', label: '传信者接力取货（拍照确认）', done: hs === 'grabbed' || p >= 2 || hs === 'delivered' },
            { key: 'upstairs', label: '第二程 · 配送上楼', done: p >= 2 || hs === 'delivered' },
            { key: 'delivered', label: '已送达', done: p >= 3 || hs === 'delivered' },
        ];
    }

    // R3：一段到底，按第一段承运方切换节点
    if (route === 'R3') {
        if (plan === 'external_courier') {
            return [
                { key: 'merchant_accept', label: '商家接单', done: true },
                { key: 'external_accept', label: '外部快递接单', done: tp >= 2 },
                { key: 'external_pickup', label: '外部快递已取餐', done: tp >= 3 },
                { key: 'delivered', label: '已送达', done: tp >= 4 || hs === 'delivered' },
            ];
        }
        if (plan === 'owned') {
            return [
                { key: 'merchant_accept', label: '商家接单', done: true },
                { key: 'owned_accept', label: '自营快递接单', done: ['owned_dispatched', 'delivered'].includes(hs) || p >= 1 },
                { key: 'delivering', label: '自营快递配送中', done: p >= 2 || hs === 'delivered' },
                { key: 'delivered', label: '已送达', done: p >= 3 || hs === 'delivered' },
            ];
        }
    }

    // R3 默认（传信者）/ R4 / R5：单段
    return [
        { key: 'merchant_accept', label: '商家接单', done: true },
        { key: 'pickup', label: '传信者取餐', done: p >= 2 },
        { key: 'delivering', label: '配送中', done: p >= 3 || hs === 'delivered' },
        { key: 'delivered', label: '已送达', done: p >= 3 || hs === 'delivered' },
    ];
}
```

> `leg1Status` 保留入参签名（R2 快递段历史数据仍可能读它），新逻辑不再依赖；不要删除参数以免调用点全改。

`order-detail.vue` 第 114 行拾光传信者卡接力标记改为 R1/R2 都显示（R2 的拾光传信者卡当前被 `!['R2','R4'].includes(campusRoute)` 隐藏，只影响 R1，保持条件即可）：

```html
<text v-if="campusRoute === 'R1'">{{ $t('orderDetail.relayRider') }}</text>
```

- [ ] **Step 2: 订单详情查询补字段**

`src/api/fragments.ts` 的 `ORDER_FRAGMENT`（`fragment OrderDetail on Order`）内追加字段（**不要**新增根查询，`campusOrderDelivery` 是 Order 的字段）：

```graphql
    campusOrderDelivery {
      deliveryPlan
      handoverMode
      provider
      thirdPartyNo
      state
      courierName
      courierPhone
      handoverPointName
      handoverPointAddress
      handoverAt
    }
```

`order-detail.vue` 第 370 行的时间线调用改为把订单快照透传进去：

```ts
const timeline = computed(() => buildTimeline(
  campusRoute.value,
  order.value?.customFields?.hallStatus ?? null,
  order.value?.customFields?.deliveryStatus ?? null,
  order.value?.customFields?.leg1Status ?? null,
  {
    deliveryPlan: order.value?.campusOrderDelivery?.deliveryPlan ?? null,
    thirdPartyState: order.value?.campusOrderDelivery?.state ?? null,
    handoverAt: order.value?.campusOrderDelivery?.handoverAt ?? null,
  },
));
```

- [ ] **Step 3: 订单详情配送卡**

在现有拾光传信者卡之后追加（沿用页面 `section` 样式；R4 的取件码仍走既有 `myPickupCode` 卡片，与本卡无关）：

```html
<view v-if="order.campusOrderDelivery" class="section delivery-card">
  <text class="section__title">{{ $t('orderDetail.deliveryTitle') }}</text>
  <view class="kv">
    <text class="k">{{ $t('orderDetail.deliveryProvider') }}</text>
    <text class="v">{{ providerText }}</text>
  </view>
  <view v-if="order.campusOrderDelivery.thirdPartyNo" class="kv">
    <text class="k">{{ $t('orderDetail.deliveryNo') }}</text>
    <text class="v">{{ order.campusOrderDelivery.thirdPartyNo }}</text>
  </view>
  <view v-if="order.campusOrderDelivery.courierName" class="kv">
    <text class="k">{{ $t('orderDetail.deliveryCourier') }}</text>
    <text class="v">{{ order.campusOrderDelivery.courierName }}</text>
  </view>
  <view v-if="order.campusOrderDelivery.courierPhone" class="kv" @tap="callCourier(order.campusOrderDelivery.courierPhone)">
    <text class="k">{{ $t('orderDetail.deliveryPhone') }}</text>
    <text class="v link">{{ order.campusOrderDelivery.courierPhone }}</text>
  </view>
  <view v-if="order.campusOrderDelivery.handoverPointName" class="kv">
    <text class="k">{{ $t('orderDetail.handoverPoint') }}</text>
    <text class="v">{{ order.campusOrderDelivery.handoverPointName }} {{ order.campusOrderDelivery.handoverPointAddress }}</text>
  </view>
</view>
```

脚本：

```ts
const providerText = computed(() => {
  const d = order.value?.campusOrderDelivery;
  if (!d) return '';
  if (d.deliveryPlan === 'external_courier') {
    return d.provider === 'meituan' ? locale.t('orderDetail.providerMeituan') : locale.t('orderDetail.providerDada');
  }
  if (d.deliveryPlan === 'owned') return locale.t('orderDetail.providerOwned');
  if (d.deliveryPlan === 'merchant') return locale.t('orderDetail.providerMerchant');
  if (d.deliveryPlan === 'campus_rider') return locale.t('orderDetail.providerCampus');
  return '';
});

function callCourier(phone: string) {
  uni.makePhoneCall({ phoneNumber: phone });
}
```

配送进度由 Step 1 的 `buildTimeline` 按 `deliveryPlan` 展示：`external_courier` 显示「外部快递接单/已取餐/已送达」（R2 在交接点前，R3 直送学生）；`owned` 显示「自营快递接单/配送中/已送达」；`merchant` 显示「商户接单配送/已送达交接点」+ 拾光传信者接力；`campus_rider` 显示「拾光传信者取餐/配送中/已送达」。

- [ ] **Step 4: 构建**

Run: `cd d:\zhao\waimai; pnpm build:h5`（或 `pnpm dev:h5` 手动验证）
Expected: 编译成功，无 TS/模板报错。

- [ ] **Step 5: Commit**

```bash
cd d:\zhao
git add waimai/src/utils/store-display.ts waimai/src/utils/timeline.ts waimai/src/pkg-order/pages/order-detail.vue waimai/src/pkg-rider/pages/rider-home.vue waimai/src/pkg-rider/pages/rider-delivering.vue waimai/src/api/fragments.ts
git commit -m "feat(waimai): route labels, delivery timeline and external courier card"
```

---

## Task 15: 多语言、数据库与联调验收

**Files:**
- Modify: `d:\zhao\vshop\web-admin\src\locale\zh-Hans.json`
- Modify: `d:\zhao\vshop\web-admin\src\locale\en.json`
- Modify: `d:\zhao\waimai\src\locale\zh-Hans.json`
- Modify: `d:\zhao\waimai\src\locale\en.json`

- [ ] **Step 1: `campusConfig` 词条（zh-Hans / en 同步）**

覆盖 `r1`–`r5` 与 `r1Desc`–`r5Desc` 为新术语（商户 / 自营快递 / 外部快递 / 拾光传信者），并新增配置页用到的 key。**不要保留任何 `r6` / `r3Drop` / `thirdPartyShopNo` / `autoDispatch` / `fallback*` 词条。**

zh-Hans：

```json
"r1": "商户/自营快递 + 拾光达接力",
"r2": "外部快递 + 拾光达接力",
"r3": "传信者/自营/外部快递直送",
"r4": "到店自取",
"r5": "跑腿代取",
"r1Desc": "商户或自营快递送到校园交接点，拾光达传信者接力送达",
"r2Desc": "外部快递（美团/达达）送到校园交接点，拾光达传信者接力送达",
"r3Desc": "传信者、自营快递或外部快递一段直送学生",
"r4Desc": "凭取件码到店自取",
"r5Desc": "拾光达传信者按下单需求跑腿代办",
"deliverySection": "配送方式（按路线）",
"deliveryTip": "接力由路线决定：R1、R2 固定两段，R3、R4、R5 一段到底。仅 R1、R3 可选「第一段由谁送」；选自营快递或外部快递时由运营中心派单。",
"relayYes": "需二次接力",
"relayNo": "无需接力",
"firstLeg": "第一段由谁送",
"chainR1": "商户/自营快递 → 校园交接点 → 传信者 → 学生",
"chainR2": "外部快递 → 校园交接点 → 传信者 → 学生",
"chainR3": "传信者/自营快递/外部快递 → 学生（一段到底）",
"chainR4": "学生到店自取",
"chainR5": "传信者跑腿 → 学生",
"carrierMerchant": "商户",
"carrierOwned": "自营快递",
"carrierCampus": "传信者",
"carrierExternal": "外部快递（美团/达达）",
"platformSection": "运营中心与门店信息",
"platformTip": "外部快递用美团还是达达由运营中心派单时选择；此处只填门店编号，外部快递按编号到店取货。",
"handoverPoint": "校园交接点",
"handoverPointName": "交接点名称",
"handoverPointPhone": "交接点电话",
"handoverPointAddress": "交接点地址",
"lat": "纬度",
"lng": "经度",
"shopNoDada": "达达门店编号（可选）",
"shopNoMeituan": "美团门店编号（可选）",
"merchantAcceptMinutes": "商户接单超时（分钟，超时转自营）",
"externalPushTimeout": "外部快递推送超时（分钟，超时回落大厅）",
"externalFallback": "外部快递接单超时（分钟，超时取消回落）",
"storeLat": "门店纬度（外部快递取货点）",
"storeLng": "门店经度（外部快递取货点）"
```

`en.json` 同 key 英文值：

```json
"r1": "Merchant/owned courier + rider relay",
"r2": "External courier + rider relay",
"r3": "Rider/owned courier direct",
"r4": "Store pickup",
"r5": "Errand",
"r1Desc": "Merchant or owned courier delivers to the campus handover point, then a campus rider relays to the student",
"r2Desc": "External courier (Meituan/Dada) delivers to the campus handover point, then a campus rider relays to the student",
"r3Desc": "Campus rider, owned courier or external courier delivers directly to the student",
"r4Desc": "Pick up at the store with your pickup code",
"r5Desc": "Campus rider runs the errand as requested",
"deliverySection": "Delivery (by route)",
"deliveryTip": "Relay is decided by the route: R1/R2 always two legs, R3/R4/R5 one leg. Only R1/R3 let you pick the first leg; owned/external couriers are dispatched by the operations center.",
"relayYes": "Relay required",
"relayNo": "No relay",
"firstLeg": "First leg carrier",
"chainR1": "Merchant/owned courier → campus handover point → rider → student",
"chainR2": "External courier → campus handover point → rider → student",
"chainR3": "Rider/owned courier/external courier → student (one leg)",
"chainR4": "Student picks up at store",
"chainR5": "Rider errand → student",
"carrierMerchant": "Merchant",
"carrierOwned": "Owned courier",
"carrierCampus": "Campus rider",
"carrierExternal": "External courier (Meituan/Dada)",
"platformSection": "Operations center & store info",
"platformTip": "Meituan or Dada is chosen by the operations center at dispatch time; only the store ID is configured here.",
"handoverPoint": "Campus handover point",
"handoverPointName": "Handover point name",
"handoverPointPhone": "Handover point phone",
"handoverPointAddress": "Handover point address",
"lat": "Latitude",
"lng": "Longitude",
"shopNoDada": "Dada store ID (optional)",
"shopNoMeituan": "Meituan store ID (optional)",
"merchantAcceptMinutes": "Merchant accept timeout (min, then owned courier)",
"externalPushTimeout": "External push timeout (min, then back to hall)",
"externalFallback": "External accept timeout (min, cancel and fall back)",
"storeLat": "Store latitude (external courier pickup)",
"storeLng": "Store longitude (external courier pickup)"
```

- [ ] **Step 2: `campusMerchant` 词条（zh-Hans / en 同步）**

```json
"tabPendingDispatch": "待推送外部快递",
"tabThirdParty": "外部快递配送中",
"tabOwnedPool": "待自营接单",
"tabOwnedDispatched": "自营配送中",
"tabMerchantDelivering": "商户配送中",
"pushDada": "推送达达",
"pushMeituan": "推送美团",
"cancelExternal": "取消外部快递",
"acceptOwned": "自营接单",
"markOwnedArrived": "自营已送达",
"markHandoverArrived": "商户已送达交接点"
```

en.json：`Pending external dispatch` / `External courier delivering` / `Awaiting owned courier` / `Owned courier delivering` / `Merchant delivering` / `Push to Dada` / `Push to Meituan` / `Cancel external courier` / `Accept as owned courier` / `Owned courier arrived` / `Merchant arrived at handover point`。

**删除**旧 key：`tabPickupReady`、`dispatchThirdParty`、`cancelThirdParty`、`markSelfDelivered`、`redeemPickup`、`inputPickupCode`、`pickupCode`（R6 自提点模式已取消）。

- [ ] **Step 3: waimai `orderDetail` / 拾光传信者端词条（zh-Hans / en 同步）**

`orderDetail`：

```json
"deliveryTitle": "配送信息",
"deliveryProvider": "配送方式",
"deliveryNo": "外部快递运单号",
"deliveryCourier": "配送骑手",
"deliveryPhone": "骑手电话",
"handoverPoint": "校园交接点",
"providerDada": "外部快递（达达）",
"providerMeituan": "外部快递（美团）",
"providerOwned": "自营快递",
"providerMerchant": "商户配送",
"providerCampus": "传信者配送"
```

en.json：`Delivery info` / `Delivery method` / `External courier order no.` / `Courier` / `Courier phone` / `Campus handover point` / `External courier (Dada)` / `External courier (Meituan)` / `Owned courier` / `Merchant delivery` / `Campus rider delivery`。

同文件改已有 key（不新增 R6 词条）：

```json
"riderHome": { "routeR1": "接力单（到校园交接点取货）" },
"riderDelivering": { "relay": "接力 · 校园交接点取货" }
```

en.json：`Relay order (pickup at the campus handover point)` / `Relay · pickup at campus handover point`。

`checkout.routeR1` / `routeR2` / `routeR3` 文案改为新术语（只改文案，key 不变）：R1「商户或自营快递送至校园交接点，拾光传信者接力送到手（R1）」、R2「外部快递送至校园交接点，拾光传信者接力送到手（R2）」、R3「拾光传信者/自营快递一段直送（R3）」。

- [ ] **Step 4: 数据库**

dev（`dev-config.ts` 已 `synchronize: true`）：重启即自动加列，无需手工 SQL。

生产（`synchronize: false`）需执行：

```sql
ALTER TABLE campus_fulfillment_config
  -- simple-json → text；内容形如 {"R1":"merchant","R3":"campus"}
  ADD COLUMN IF NOT EXISTS "routeFirstLeg" text,
  -- simple-json → text；内容形如 {"R1":{"name":"东门岗亭","lat":30.1,"lng":120.2},"R2":{...}}
  ADD COLUMN IF NOT EXISTS "handoverPoints" text,
  -- simple-json → text；内容形如 {"dada":"123456","meituan":"654321"}
  ADD COLUMN IF NOT EXISTS "providerShopNo" text,
  ADD COLUMN IF NOT EXISTS "merchantAcceptMinutes" integer NOT NULL DEFAULT 5,
  ADD COLUMN IF NOT EXISTS "externalPushTimeoutMinutes" integer NOT NULL DEFAULT 10,
  ADD COLUMN IF NOT EXISTS "externalFallbackMinutes" integer NOT NULL DEFAULT 20,
  ADD COLUMN IF NOT EXISTS "storeLat" double precision,
  ADD COLUMN IF NOT EXISTS "storeLng" double precision;
```

> 不使用店铺级 `deliveryCarrier` / `thirdPartyRoutes` / 全局 `handoverMode` / `r3Drop` 列：路线结构由路线编号决定，第一段承运存 `routeFirstLeg`，交接点按路线存 `handoverPoints`，外部快递 provider 由运营中心派单时选择（不落店铺配置）。存量 `routesEnabled` 保持不变。

订单 customFields 由 Vendure 迁移表 `custom_field` 自动管理；生产需执行 Vendure migration 后重启。

- [ ] **Step 5: 端到端验证清单（逐条打勾）**

1. 配置页：R1 第一段选「商户」并填 **R1 校园交接点**；R3 第一段选「自营快递」；保存后刷新仍在；R2/R4/R5 行只有链路、没有第一段选择器；运营中心区块只有门店编号与三个超时，**没有美团/达达选择器**。
2. R1 商户接单：下单后 `hallStatus=pending_merchant` → 商户接单 → 出餐进 `merchant_delivering` → 点「商户已送达交接点」→ `hallStatus=open`，快照 `handoverPointName` 为 R1 点，C 端时间线点亮「商户已送达交接点」。
3. R1 商户超时转自营：把 `merchantAcceptMinutes` 设为 1 并不操作 → 调度 job 一轮后 `hallStatus=owned_pool`；点「自营接单」→ `owned_dispatched`；点「自营已送达」→ `open`。
4. R2 推送外部快递：下单后 `hallStatus=pending_dispatch` → 运营中心选「推送达达」→ `thirdPartyNo` 非空、`hallStatus=third_party`；达达 mock 回调 `accepted`→`pickup`→`delivered` → `hallStatus=open`，`campusCause=third_party_handover`，交接点为 **R2** 点，C 端显示外部快递运单号与骑手电话。
5. R2 缺交接点：① 开通 R2 但不填交接点 → 保存失败并提示；② 直接从库里清空 `handoverPoints.R2`（模拟脏数据）→ 下单降级 `deliveryPlan=campus_rider`、`campusCause=no_handover_point`，不出现 (0,0) 派单。
6. R3 外部快递直送：运营中心选「推送美团」→ `hallStatus=third_party`；美团 `delivered` 后订单直接 `delivered`（无接力），C 端时间线只有「外部快递接单/已取餐/已送达」。
7. R3 自营：第一段选「自营快递」→ 出餐后 `owned_pool` →「自营接单」→ `owned_dispatched` →「自营已送达」→ `delivered`。
8. R3 拾光传信者（默认）：出餐直接进 `open`（与现状一致）→ 抢单 → 配送 → 送达。
9. 外部推送超时：`externalPushTimeoutMinutes=1` 时 `pending_dispatch` 不推送 → 回落 `open`；`externalFallbackMinutes=1` 时推送达达但不接单 → 调度 job 取消该单并回落 `open`，`deliveryPlan=campus_rider`。
10. R4/R5 行为不变（R4 到店自取沿用既有取件码，R5 跑腿），且 R2/R4/R5 不接受承运配置；R1 也不接受 `external` 第一段（只允许 `merchant|owned`）。
11. 手机视口 390×844、dpr=2 截图：C 端 R1/R2/R3 三种配送卡与时间线、商家工作台新分栏、店铺配置配送区块（R1/R2 各有交接点、R3 第一段为自营），补入操作手册。

- [ ] **Step 6: Commit**

```bash
cd d:\zhao
git add vshop/web-admin/src/locale/zh-Hans.json vshop/web-admin/src/locale/en.json waimai/src/locale/zh-Hans.json waimai/src/locale/en.json
git commit -m "feat(i18n): external/owned courier route strings and delivery card (zh/en)"
```

---

## 联调风险与校验点（必须按此确认，禁止臆造）

1. **美团签名模式**：`signMode` 默认 `legacy`；若联调返回 `签名错误`，改 `meituan.signMode='open'` 并填写 `baseUrl`，两套规则都已在 `meituan-signature.ts` 单测覆盖。真实规则以商户后台「开发者信息」页为准。
2. **美团接口路径**：`/api/order/create`、`/api/order/cancel`、`/api/order/queryPrice` 为常用路径，若商户账号文档不同，只改 `meituan-delivery-provider.ts` 内常量，不影响其他层。
3. **达达回调只带 `client_id`**：网关已按 `thirdPartyNo` 兜底定位（`applyStatusEvent` 第 114-119 行），不要把 `code` 改成平台单号。
4. **派单幂等**：`dispatch` 以 `thirdPartyNo && state !== cancelled` 判重；平台超时回落时先 `cancel` 再改快照，避免重复单。
5. **权限**：店铺配置类 mutation 用 `CampusPermissions.CampusConfig`（与 `campus-config-admin.resolver.ts` 现状一致）；商家工作台 5 个新 mutation（推送达达/推送美团/取消外部快递/自营接单/自营送达/商户送达交接点）用 `CampusPermissions.CampusMerchant`。C 端 `campusOrderDelivery` 是 `Order` 的字段解析器，归属校验沿用 `orderByCode`/`myOrders` 既有逻辑，无需新增查询与校验。
6. **路线启用范围**：`routesEnabled` 保持 R1–R5 白名单，**R6 不实现、不出现**。R1/R2 开通即必须配对应交接点，否则保存失败；存量店铺若已开通 R1/R2 但库里没有 `handoverPoints`，保存时会被要求补齐（下单侧则按 `no_handover_point` 降级到 `campus_rider`，不会派 (0,0) 单）。


---

## 2026-12-20 追加口径：信用分与骑手资格（与上文不冲突，以此为准）

- **信用分只影响「接新单」**：抢单、批量接单、接自营单、预约接力、上线（`campusRiderOnline(true)`）要求「审核通过 + 信用分≥60 + 合规未阻断」；低于 60 时接口返回明确文案（含当前分与阈值），不再是无原因 ForbiddenError。
- **在途履约不受信用分影响**：我的任务、多单路线规划、导航（单段/全程）、联系顾客、取货、送达、转单、异常上报、拒单回厅、钱包（查询/提现）、大厅与自营池/接力看板（只读）只校验审核态（`requireApprovedRider`）。
- **后台可人工调分**：`campusAdjustRiderCredit(customerId, delta, reason)`，`delta∈[-100,100]` 且非零，理由必填，写 `rider_credit_log`（reason 前缀 `manual:`），与店铺审核同口径的渠道隔离（平台超管不受限）。
- **骑手端导航/拨号跨端统一**：`waimai/src/pkg-rider/nav-phone.ts` 产出「首选 + 逐级降级」计划并执行——微信小程序 `wx.openLocation`、App/支付宝/抖音小程序 `uni.openLocation`、H5 微信内腾讯 URI（无 Key 落高德）、手机浏览器高德/百度、桌面复制地址；拨号按端提供 拨打 / 短信 / 复制，连续 3 次拨打未接通引导上报「联系不上顾客」。
- **发布治理**：C 端与后台部署均保留线上旧 `assets` 7 天，waimai 额外写 `version.json`，页面 `onShow` 比对后提示刷新，避免部署后旧页面动态 import 旧 chunk 报错。