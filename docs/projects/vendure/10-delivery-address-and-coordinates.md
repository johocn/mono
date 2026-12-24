# 10 下单地址 / 坐标标点 / 骑手导航 / 联系顾客

> 最后核对时间：2026-12-20（含上午「校外直送标点 + 导航/联系顾客兜底」上线后的实况核对）
> 代码基线：后端 `d:\zhao\vendure`，C 端 `d:\zhao\waimai`（站点 `https://www.lindabang.cn/waimai/`）
> 用途：再遇到「地址不对 / 没图片式空白 / 骑手导不到楼下 / 导航报未配置地图 Key / 顾客没留手机号」直接看这篇。

## 1. 两种配送形态（先判断是哪一种）

| 形态 | 判定 | 配送方式 | 坐标来源 |
|---|---|---|---|
| 校内（两段接力） | 地址挂了学校（`isSchoolAddress`），下单传 `zoneId/buildingId` | R1 两段：商家→接力点→宿舍楼 | 楼栋 `campusBuildings.lat/lng` |
| 校外（单段直送） | 地址只有省市区+详细地址（不传 zone/building），`route=R3` | 一段直送 | 顾客下单时**手动标点**（`customFields.lat/lng`，gcj02） |

到店自取（R4）不在此链路：`campusSetDeliveryTarget` 拒绝 R4，R4 由支付闸门 `r4-tag.service.ts` 打标。

## 2. 落单接口与订单字段

Shop 端唯一入口：`packages/campus-delivery-plugin/src/hall-shop.resolver.ts`

```graphql
campusSetDeliveryTarget(
  zoneId: ID, buildingId: ID, route: String, slotId: Int,
  detail: String, lat: Float, lng: Float
): Order!
```

- 游客会话直接拒绝（`外卖下单需先注册并登录`，依据 `ctx.activeUserId`）。
- 写入逻辑在 `campus-config.service.ts` 的 `setDeliveryTarget`：

| 入参 | 订单 customField | 说明 |
|---|---|---|
| `detail` | `deliveryDetail` | 校外标准地址文本，骑手端无楼栋也能看到送达点 |
| `lat/lng` | `lat` / `lng` | 顾客标注坐标；**传 null = 撤销标注**；非法/越界直接报错 |
| `zoneId/buildingId` | `buildingId`、`campusZone` | 校内用；校外都不传 |
| `route` | `fulfillmentRoute` | `R1/R2/R3/R5` |
| `slotId` | `deliverySlotId`、`deliverySlotText`、`scheduledFor` | 预约单锚点=时段开始时间；切回「尽快送」需清空残留 |

订单表实际列名：`customFieldsLat`、`customFieldsLng`、`customFieldsDeliverydetail`、`customFieldsContactname`、`customFieldsContactphone`（改字段注意 `DB_SYNC=0` 必须走迁移）。

结算页联系人：`setOrderCustomFields({ contactName, contactPhone })` 在 `ArrangingPayment` 前写入，供骑手端/后台直接读取。

## 3. 下单页交互（结算页 campus 面板）

文件：`waimai/src/pkg-order/pages/checkout.vue`

1. 有地址簿：显示「联系人/电话/详细地址」，可切换；无地址簿：内联表单（联系人、手机、省市区、详细地址、选学校）——**地址簿为空也必须能下单**。
2. 选了学校才出现「校区/楼栋」，并走 R1 两段；不选学校 = 校外单段直送，只显示配送说明。
3. 校外地址才显示「标注送达坐标」：未标注时黄色提示「骑手只能送到门口/无法送到楼下」，**不阻断下单**，提交前二次确认。
4. **换地址必须清空已标点**（否则会把骑手导到上一个地址）。
5. 楼栋缺坐标时提示「会回退默认交接点」，不允许静默降级。
6. 标点面板打开即以「收货地址 → 店铺坐标 → 定位」为中心（见第 4 节），不再固定在写死的默认城市。
7. **定位自动填写（少一次手写）**：地址簿为空时的内联表单有「定位自动填写地址」（`autoFillInlineAddress`），一次带出省市区 + 详细地址 + 学校/校区/楼栋；已有地址簿地址时不覆盖，改地址走地址簿/地址编辑页。
8. **标点即带出地址**：`LocationPicker` 点「确定」时会逆地理，把 `address` 一起 emit；结算页在内联表单场景下用它补省市区/详细地址/学校校区，顾客只补门牌号 —— 「先标点 → 自动出地址」与「先写地址 → 再标点」两条路都通。

## 4. 坐标标点组件（H5 地图）

文件：`waimai/src/components/LocationPicker.vue`

- H5 用 uni-app `map` 组件，底图 key 由 `main.ts` 注入 `__uniConfig.qqMapKey`（来自 `VITE_QQMAP_KEY`）；缺 key 时地图白屏 ⇒ 线上报「未配置地图 Key」的根因在这里。
- **初始中心优先级**（`utils/geo.ts::pickMarkCenter`，纯函数有单测）：上次标注 → 收货地址正向解析（`forwardGeocode`，地址取 `formatAddressText`，含 `customFields.district`）→ 配送目标店铺坐标（`waimaiStoreList` 的 `storeLat/storeLng`，来自 `campus_fulfillment_config`）→ 当前定位 → 默认中心。
- **地图要等中心算完再挂载**：H5 的 `map` 只在初始化时吃中心点，先挂默认中心再改 props 会停在默认城市；解析期间显示「正在定位送达位置…」，解析完再渲染并把准星放中心。
- **取点方式**：拖动地图让准星对准送达点（`regionchange` → `getCenterLocation`，H5 不支持时回落到事件中心点）或直接点击地图；确定时取当前准星/已选点。
- **没有任何可信中心时不冒充已选**：地址解析、店铺坐标、定位全失败时，面板只给默认地图底图并提示「没能识别收货地址和定位，请手动拖动地图选择送达点」，未手动选点即点「确定」会拦截（避免把默认城市坐标写进订单，把骑手导到外城市）。
- **重新定位工具条**：收货地址 / 我的位置 / 店铺位置三个胶囊，随时把中心切回去（`moveToLocation`，不支持时靠 `latitude/longitude` 响应式）。
- 输出 gcj02 坐标，直接进 `campusSetDeliveryTarget(lat,lng)`。
- **确认时逆地理**：`confirm()` 调 `reverseGeocode` 把地址一并回传（`picked` 事件带 `address`），结算页据此自动填地址/学校校区；逆地理失败只丢这个附加信息，不影响坐标。

## 4.1 定位 → 表单自动填充（地址新增/修改）

文件：`waimai/src/pkg-user/pages/address-edit.vue`、`waimai/src/utils/address-autofill.ts`

1. 地址编辑页顶部「定位自动填写」：`getCurrentPosition(true)` → `reverseGeocode` → 省市区 + 详细地址（`geoToAddressFields`，只补未填项，不覆盖已写门牌）。详细地址优先用逆地理返回的**住宅类 POI**（小区/楼栋，请求带 `get_poi=1`），没有才用街道门牌 —— 直接取 `street` 会把小区地址填成路名（如「政兴路」）。
2. 随后自动选**学校 → 校区 → 楼栋**（纯函数 `pickSchool / pickZone / pickBuilding`）：文本命中优先（详细地址写着「吉林大学」「2号楼」等），否则省市区唯一命中（同区多所学校不猜，交回顾客手选）。
3. 学校/校区/楼栋的数据源与手选完全一致（`fetchSchools/fetchZones/fetchBuildings`），选中后仍可用原来的 picker 修改 —— 既有校区/楼栋交互不变。
4. 所有判定都是"唯一命中才自动选"，宁可不选也不选错；单测 `tests/address-autofill.spec.ts` 覆盖省市区命中、文本命中、同区多校、单校区/单楼栋兜底。
5. **H5 自动定位的两条通路**（`getCurrentPosition`）：微信内先走 JS-SDK `wx.getLocation({type:'gcj02'})`（`utils/wechat.ts::getWxLocation`，`jsApiList` 已含 `getLocation`，签名走 zhao-sso `jssdk-signature`，JS-SDK 超过 5s 未返回即视为不可用）；非微信/签名不可用时退 `uni.getLocation`（浏览器定位，超时 12s，权限被拒才返回 null）。微信浏览器的 `navigator.geolocation` 常被策略拒绝，JS-SDK 才是主通路。**低精度结果不再丢弃**：uni-h5 在浏览器定位失败时会静默退回 IP 定位（精度几公里），直接判失败会让自动定位整体不可用；现在照常回填，并在 `accuracy > 1500m` 时提示「精度较低，请核对或用地图选点」，把纠正权交给顾客。
6. **手动定位（地图选点）兜底**：自动定位失败/被拒时，地址编辑页有「地图选点」、结算页内联表单有「地图选点填地址」，都用 `LocationPicker` 拖地图选点 → `reverseGeocode` → 回填省市区 + 详细地址 + 学校/校区/楼栋（`applyGeo(addr,{overwriteDetail:true})` 覆盖地址，门牌仍可编辑）。结算页内联表单的 `onMarked` 同样按「顾客主动换点」覆盖详细地址，避免自动定位留下的路名残留。即"自动定位优先，拿不到就手动定位"，两条路输出同一份表单数据。
7. **新增地址自动流程**：地址编辑页在 `addressId` 为空（新增）时进页即自动 `locateFill(false)`，成功直接带出省市区/详细地址/学校校区；定位或逆地理没有数据时自动 `openMapPick()` 打开地图选点，不需要顾客再找按钮。结算页自动定位失败、逆地理失败的弹窗也直接提供「地图选点」出口。

## 5. 骑手端导航与联系顾客

文件：`packages/campus-delivery-plugin/src/rider-ops.service.ts`（`riderNav`）、`rider-task.service.ts`（`customerContact`）、`privacy-number.service.ts`（`resolve`）、`waimai/src/modules/nav/`（`platform.ts` / `plan.ts` / `locate.ts` / `exec.ts` / `report.ts` / `route.ts`）

### 5.1 页面与状态

页面：`waimai/src/pkg-rider/pages/rider-delivering.vue`（骑手「配送中/我的任务」）。

- 任务状态：`deliveryStatus = assigned`（待取货） / `in_progress`（已取货、配送中）。
- 路线段位：`R1/R2` 两段接力——第一段 `leg=1` 店铺取货点 → 校园交接点；第二段 `leg=2` 交接点取货 → 收货楼栋；`R3/R5` 一段直达 店铺 → 收货楼栋/顾客标点。
- 收货坐标优先级：楼栋 `building.lat/lng` → 顾客下单标点 `customFields.lat/lng`；都缺时先 `withGeocodedTarget` 用 `buildingDetail/buildingName` 反查腾讯 geocoder（单点导航与全程导航都做）；仍拿不到才降级「复制收货地址」，不得报「未配置地图 Key」。

### 5.2 单点导航（「导航去取货」/「导航去送达」）

入口 `openNav(o)`：`campusRiderNav(orderId)` → 按「路线 + 段位 + 是否已取货」算当前目标。

| 场景 | 未取货 `assigned`（按钮：导航去取货） | 已取货 `in_progress`（按钮：导航去送达） |
|---|---|---|
| R1/R2 第一段 | 骑手位置 → 店铺取货点 | 骑手位置 → 交接点 |
| R1/R2 第二段 | 骑手位置 → 交接点（取货） | 骑手位置 → 收货楼栋 / 顾客标点 |
| R3/R5 直达 | 骑手位置 → 店铺取货点 | 骑手位置 → 收货楼栋 / 顾客标点 |

- 接力单缺交接点坐标直接提示「缺交接点坐标」，不导航。
- 起点 = 骑手当前位置（见 5.4）；设备定位失败时用近似锚点：**接力第二段交接点优先，第一段/直达店铺优先**（`resolveNavAnchor`），不再一律导回店铺。
- 执行：H5 微信内优先腾讯 URI（`type=ride`，带 `from/fromcoord`），手机浏览器高德 URI（带 `from`），桌面复制地址；小程序 `wx.openLocation`/`uni.openLocation`；首选失败逐级降级。

### 5.3 全程导航（单卡「🗺️ 全程导航」）

入口 `openFullNav(o)`：`resolveFullNavPoints` + `planFullNav`，起点同上，终点与途经点：

| 场景 | 终点 | 途经点 |
|---|---|---|
| R1/R2 第一段，未取货 | 交接点 | 店铺（先取货再到交接点） |
| R1/R2 第一段，已取货 | 交接点 | 无 |
| R1/R2 第二段，未取货 | 收货楼栋 / 顾客标点 | 交接点（先取货再送楼栋） |
| R1/R2 第二段，已取货 | 收货楼栋 / 顾客标点 | 无 |
| R3/R5 直达，未取货 | 收货楼栋 / 顾客标点 | 店铺（先取货再送达） |
| R3/R5 直达，已取货 | 收货楼栋 / 顾客标点 | 无 |

- H5 微信内腾讯 URI 统一 `type=ride`（骑行，不再误用 `type=drive` 驾车）+ 起点 + 途经点 + 终点；无 Key 落高德 URI（带 `via`/`from`）；小程序/App 只能先导当前终点，途经点保留在复制文案；桌面复制「从：… / 先到：… / 终点…」。
- 多单路线是另一套入口：「导航到当前站」按后端 `campusRiderRoutePlan` 先取后送排序；「全程路线」用 `campusRiderRouteTrack` 画折线。停靠点设备定位失败时，近似起点优先上一站；第一站按需取该站订单的 `riderNav` 锚点（仅定位失败才请求）。

### 5.4 起点定位与多端适配

- `planNav` 的 `origin` 必填（取不到传 `null`），由 `locateRider()` 产出，单级超时 + 总预算：
  1. 本机缓存 `nav_origin_v1`（2 分钟；H5 用 `localStorage`，小程序/App 用 uni storage）
  2. **H5（含微信内 H5）统一复用 `utils/geo.ts::getCurrentPosition`**（与结算页/地址编辑「自动定位」同一套方案）：微信 JS-SDK `wx.getLocation(gcj02)`（5s 竞速）→ 浏览器 `navigator.geolocation` → uni-h5 `getLocation` 的腾讯 IP 粗定位兜底（精度差但微信 H5 可用）；`getCurrentPosition` 内置进行中请求共享（首页/结算/骑手预热并发只定位一次）。H5 导航入口预算放宽到 `timeoutMs 12000 / budgetMs 13000`（`primeLocation` 12000/14000，定位上报 12000/13000）。
  3. 非 H5 小程序/App：`uni.getLocation(gcj02)`（拒绝时 `promptLocationSetting` 给设置引导）
  4. 后端最后上报 `riderLat/riderLng`
  5. 近似锚点（`resolveNavAnchor`，`approximate=true` 并 toast 提示核对）
- **平台能力必须走 `modules/nav/platform.ts`**：

| 能力 | H5 / 微信内 H5 | 微信小程序 | 其他小程序（支付宝/抖音/百度） | App |
|---|---|---|---|---|
| 存储 | `localStorage` | `uni.getStorageSync/setStorageSync` | 同左 | 同左 |
| 定位 | `getCurrentPosition`（JS-SDK → geolocation → 腾讯 IP 兜底） | `uni.getLocation` | `uni.getLocation` | `uni.getLocation` |
| 拨号 | `tel:` | `uni.makePhoneCall` | `uni.makePhoneCall` | `uni.makePhoneCall` |
| 短信 | `sms:` | 不支持（仅复制/拨号） | 不支持 | `uni.sendSms` |
| 复制 | `navigator.clipboard` → `execCommand('copy')` | `uni.setClipboardData` | `uni.setClipboardData` | `uni.setClipboardData` |
| 地图导航 | 腾讯 URI（微信内）→ 高德 URI → 复制 | `wx.openLocation` | `uni.openLocation` | `plus.runtime.openURL` / `uni.openLocation` |

> 2026-12-22 生产踩坑：uni-app H5 的 `window.uni` 只有 `navigateTo/reLaunch/redirectTo/switchTab` 四个方法，`makePhoneCall/setClipboardData/getLocation/getStorageSync` 全为 `undefined`。旧代码用 `globalThis.uni` 探测这些 API，导致 H5 上拨号/复制报「获取联系方式失败」、定位缓存永不写入、uni 定位兜底空转。现统一在 `platform.ts` 按 `isH5Runtime()` 分流，非 H5 才用 uni-app 运行时（带 `typeof` 守卫，Node 单测安全）。
>
> 2026-12-22 二次踩坑：微信内 H5 的 `navigator.geolocation` 常被拒，导航旧链路只有 JS-SDK + 浏览器 geolocation，导致骑手起点始终为空（导航去取货/全程导航没有当前位置）；首页左上角也没有按定位自动选楼栋。现 H5 定位复用结算页 `getCurrentPosition`（uni-h5 会降级腾讯 IP 粗定位），首页/骑手导航共享 `geo_position_v1` 缓存。

### 5.6 外卖首页左上角「就近楼栋」

- 首页 `pages/home/index.vue` 的 `delivery_target`（校区 + 楼栋）支持自动就近：`load()` 后调用 `autoPickNearestTarget()`，复用 `getCurrentPosition()` + `findNearestByPosition(pos, allBuildings)` 跨分区取最近有坐标楼栋，写入 `delivery_target`（`auto=true`、`channelToken`）并刷新店铺/距离；定位失败保持原目标不阻断首页。
- 渠道解析 `resolveCampusChannelToken()`：本地目标 `channelToken` → `lastStoreToken()`（`waimai_last_store_token`）→ 当前 `tenantStore.token` → 首个营业店铺 `channelToken`（必须 `isShopChannelToken`）。
- 用户手动在首页弹层选楼栋时 `delivery_target.manual=true`，后续首页不再按定位覆盖；旧版/自动保存的目标没有 `manual` 标记，会按定位重新就近选择。结算页 `saveNearestTarget` 写入 `auto=true` + `channelToken`。
- **重新定位与授权引导（2026-12-23）**：首页楼栋弹层顶部提供「重新定位（按当前位置选最近楼栋）」，点击调用 `getCurrentPositionDetailed(true)` 强制刷新定位，成功则覆盖当前目标（含手动选择）并按最近楼栋重拉店铺/距离。失败时 `geo.ts` 返回 `reason`（`denied` / `timeout` / `unavailable`）：
  - `denied`（微信 JS-SDK 拒绝、`uni.getLocation` 报权限拒绝或浏览器 `navigator.permissions` 为 denied）：弹「定位权限被拒绝」，主按钮「手动选择」打开楼栋弹层，另一按钮「去授权」；小程序/App 调 `uni.openSetting` 授权后自动重新定位，H5 展示分端开启步骤（微信：设置 → 微信 → 位置；浏览器：地址栏锁/站点图标 → 位置 → 允许），可再点「重新定位」或转手动选择。
  - 非拒绝（超时/不可用）：弹「定位失败」，提供「手动选择」或「重新定位」重试。
  - 弹窗前先关闭楼栋弹层（`target-mask` z-index 1000 高于 `uni.showModal` 999，否则弹窗按钮被遮罩挡住点击）。
  - **首页自动定位失败根因（2026-12-23 二次修复）**：uni-app 首页 `onShow` 会早于 `load()` 完成触发，`autoPickNearestTarget` 在店铺列表（含 `channelToken`）未就绪时调用 `resolveCampusChannelToken()` 得到空串，随后用空 token 查默认渠道的 `campusZones/campusBuildings`，查到默认渠道测试校区/楼栋（或空数据），导致首页左上角定位错误/失败；而结算页新增地址在页面内先 `fetchStoreList()` 再定位，所以定位有效。修复：`storesReady` 标志 + `autoPickNearestTarget` 未就绪直接返回（由 `load()` 完成后再触发）；`ensureCampusChannelToken()` 在 token 为空时先补拉店铺列表；`applyNearestTarget` / `openTargetSheet` / `pickTargetZone` 禁止空 token 回退默认渠道。

### 5.5 联系顾客

入口 `contactCustomer(o)` → `campusRiderCustomerContact(orderId)`（用订单渠道 token）。

- 权限：`requireApprovedRider`（仅审核态）+ 订单 `deliveryStaffId === rider.id`；支持跨渠道查单。
- 取号优先级：订单 `customFields.contactPhone` → 顾客账号 `customer.phoneNumber` → 收货地址 `shippingAddress.phone`；都没有则 `display=null`，前端提示「顾客未留手机号，请通过在线客服联系」。
- 号码保护：`privacy.resolve` 按**订单所属渠道**解析（不是 `ctx.channelId`）；未开启保护返回真实号；开启返回 `{ protected, display, callable, provider, expiresAt, note }`，脱敏时 `callable=null` 只能复制。
- 前端：无号码提示；桌面只展示并复制；H5 手机/微信弹「拨打/发短信/复制」；脱敏不可拨时弹窗展示脱敏号；连续 3 次拨打提示可上报「联系不上顾客」并打开异常面板；复制/拨号结果以 `executeCallAction` 返回值为准，失败提示「获取联系方式失败」，不得假成功。
- 骑手守卫口径：`requireApprovedRider`（审核态，用于在途任务/导航/联系顾客/取货送达/转单/钱包）与 `assertApprovedRider`（审核态+信用分≥60+合规，仅抢单/接单/上线）。扣分不得导致已接订单无法送达。

## 6. 排障路径（按现象）

| 现象 | 先查 |
|---|---|
| 下单后订单没坐标 | `customFieldsLat/Lng` 是否为空；是否只传了 `detail`；是否被「换地址」清空 |
| 骑手导航提示未配置地图 Key | H5 `VITE_QQMAP_KEY` / `__uniConfig.qqMapKey`；骑手端是否走了「无坐标降级复制地址」 |
| 联系顾客报「未留手机号」 | `shippingAddress.phoneNumber` → `customFieldsContactphone` 是否为空；隐私号是否创建失败 |
| 骑手导到上一个地址 | 顾客是否换过地址但未清空标点 |
| 预约单没按时入厅 | `scheduledFor` 是否有值；调度 job 到点前 30min 放量 |
| 校内单导航到默认交接点 | 楼栋 `lat/lng` 是否缺失（缺则回退交接点，属预期但需提示） |

```sql
-- 抽查地址/坐标落单情况
select id, code, state,
       "customFieldsFulfillmentroute" as route,
       "customFieldsLat" as lat, "customFieldsLng" as lng,
       "customFieldsDeliverydetail" as detail,
       "customFieldsContactname" as cname, "customFieldsContactphone" as cphone
from "order" order by id desc limit 20;
```

## 7. 文件索引

- 结算页：`waimai/src/pkg-order/pages/checkout.vue`、`waimai/src/components/LocationPicker.vue`
- 订单详情/地址改址：`waimai/src/pkg-order/pages/order-detail.vue`、`campus-delivery-plugin/src/address-change.service.ts`
- 后端落单：`campus-delivery-plugin/src/hall-shop.resolver.ts`、`campus-config.service.ts`（`setDeliveryTarget`）、`custom-fields.ts`
- 骑手端：`campus-delivery-plugin/src/rider-ops.service.ts`、`rider.service.ts`、`waimai/src/modules/nav/`
- 相关坑位：[07-conventions-and-pitfalls.md](./07-conventions-and-pitfalls.md) §9 第 12-13 条

## 8. 改动自检

- [ ] 新增地址字段/坐标字段时：迁移幂等 + 生产 `DB_SYNC=0` 先补列
- [ ] 换地址链路有「清空标点/清空旧楼栋」逻辑
- [ ] 选点面板的中心来源优先级（地址→店铺→定位→默认）改动时同步 `pickMarkCenter` 单测
- [ ] 自动填学校/校区/楼栋的判定改动时同步 `address-autofill` 单测（只自动选「唯一命中」）
- [ ] 缺坐标、缺 key、缺手机号三处都有**降级文案**，不抛原始错误
- [ ] 骑手端新增能力只走 `src/modules/nav/` 适配层（页面不直接调用平台定位/导航 API）
- [ ] 线上验证：一笔校外单（有标点）+ 一笔校内单（楼栋坐标）+ 一笔无标点单跑通
