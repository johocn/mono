# 订单跟踪页地图与真机 E2E 测试方案

> 版本：v1.1（2026-12-09）
> 适用项目：`waimai`（uni-app + Vue3）
> 关联页面：`src/pkg-order/pages/rider-tracking.vue`
> 关联能力：统一履约投影 `orderFulfillment`、SSE `/fulfillment/stream`

## 1. 目标与范围

验证外卖订单跟踪页在以下维度的正确性：

1. 地图渲染：骑手/楼栋 marker、虚线路径、轨迹折线、无坐标占位、跟随/缩放。
2. 实时链路：SSE 推送、断线重连、会话失效、终态关闭；非 H5 端 10s 轮询降级。
3. 交互：抽屉折叠、催单、联系门店、返回。
4. 真机差异：微信/支付宝小程序、iOS/Android App/Safari 的手势、权限、前后台与弱网表现。

不在本方案内：地图瓦片质量本身、腾讯地图 SDK 升级回归、真机性能压测。

## 2. 分层策略与现状

| 层级 | 范围 | 技术 | 状态 |
|---|---|---|---|
| L1 确定性 UI/地图 | 地图显隐、marker/polyline、跟随/折叠/催单、终态 | Playwright + Mock 服务 | 已完成 |
| L2 真实 SSE 链路 | 分帧推送、断线重连、401 停止、done 关闭 | Playwright + Mock 分帧（真实后端联调待补） | 部分完成 |
| L3 小程序与真机 | 微信/支付宝小程序、iOS/Android、弱网、权限、拨号 | `miniprogram-automator` + 手工矩阵 | 骨架已建，待执行 |

已落地文件：

- `waimai/e2e/playwright.config.ts`
- `waimai/e2e/mock-server.mjs`
- `waimai/e2e/pages/tracking.page.ts`
- `waimai/e2e/fixtures/tracking.ts`
- `waimai/e2e/specs/map-render.spec.ts`
- `waimai/e2e/specs/map-interact.spec.ts`
- `waimai/e2e/specs/sse-interaction.spec.ts`
- `waimai/e2e/specs/map-visual.spec.ts`
- `waimai/mp-e2e/run.mjs`（小程序冒烟骨架）

## 3. 环境与测试数据

| 项 | 约定 |
|---|---|
| H5 地址 | 默认 `http://localhost:5181/waimai/`；真实环境通过 `E2E_BASE_URL` 指定 |
| 页面入口 | `#/pkg-order/pages/rider-tracking?code=<场景>` |
| 登录态 | 注入 `auth_token` / `auth_userId` / `vendure_session_token`，并设置 `window.__E2E__` |
| Mock 场景 | `dual` / `dest` / `none` / `delivered` / `moving` / `reconnect` / `expired` / `done` / `urge` / `polling` |
| 地图 Key | `E2E_MAP_KEY`，仅截图回归需要；逻辑断言不依赖瓦片 |
| 真实后端 | 独立测试渠道 + 顾客 A / 骑手 R / 他人 B，禁止使用生产真实用户订单 |
| 时间控制 | `promisedAt` 造数控制超时；必要时用 Playwright `page.clock` |

骑手移动模拟：骑手账号调用 `campusRiderReportLocation` 推送坐标；状态推进使用 `campusStartTask` / `campusDeliverTask` 等既有 mutation，不新增测试后门。

## 4. 断言与可观测性

| 手段 | 用途 | 说明 |
|---|---|---|
| DOM 断言 | 地图/占位卡是否渲染 | `.rt__map`、`.rt__placeholder` |
| `__trackState()` | marker/polyline/中心/缩放/轨迹数 | 仅 `dev + window.__E2E__` 暴露，生产不生效 |
| 截图基线 | 地图视觉回归 | 390×844、DPR=1，mask 更新时间，阈值 0.5% |
| 网络断言 | SSE 建连/不重连 | 统计 `/fulfillment/stream` 请求数；禁止 `networkidle` |

## 5. 场景清单

### 5.1 已自动化（H5，14 个用例）

| 编号 | 场景 | 关键断言 |
|---|---|---|
| E2E-MAP-01 | 双坐标 | marker=2、虚线=1、scale=16 |
| E2E-MAP-02 | 仅楼栋 | marker=1、无虚线 |
| E2E-MAP-03 | 无坐标 | 占位卡显示、地图不渲染 |
| E2E-MAP-04 | 已送达 | 终态文案、首帧不发 SSE |
| E2E-MAP-05 | 时间线/ETA | 7 节点、当前节点高亮、ETA 与距离 |
| E2E-INT-01 | 抽屉折叠 | 折叠后时间线/催单隐藏 |
| E2E-INT-02 | 关闭跟随 | 视野锁定，骑手仍更新 |
| E2E-INT-03 | 催单 | 确认后按钮变“已催单” |
| E2E-SSE-01 | 单连接 | 非终态仅 1 条 SSE |
| E2E-SSE-02 | 实时更新 | 轨迹/ETA/marker 持续变化 |
| E2E-SSE-03 | 断线重连 | 连接数 ≥2，数据恢复 |
| E2E-SSE-04 | 401 | 显示更新失败，不再重连 |
| E2E-SSE-05 | done | 连接关闭且不重连 |

### 5.2 待补（L2 真实链路）

| 编号 | 场景 | 说明 |
|---|---|---|
| E2E-L2-01 | 真实骑手位置 | 真实后端 + 测试渠道，上报坐标后 ≤3s 更新 |
| E2E-L2-02 | 状态推进 | assigned → in_progress → delivered 全链路 |
| E2E-L2-03 | Nginx 不缓冲 | 事件到达延迟 <1s，响应头校验 |
| E2E-L2-04 | 越权 | 他人订单 403，无位置数据 |

### 5.3 小程序冒烟（Phase 3）

| 编号 | 场景 | 说明 |
|---|---|---|
| MP-01 | 页面可达 | `reLaunch` 后 `.rt__sheet` 出现 |
| MP-02 | 地图组件 | `map` 节点存在；无坐标时占位卡 |
| MP-03 | 轮询降级 | 10s 后 ETA 变化（`polling` 场景） |
| MP-04 | 模拟器截图 | 产出截图归档 |

## 6. 真机交互矩阵

| 端 | 设备/版本 | 交互重点 |
|---|---|---|
| 微信小程序 | Android 12–14、iOS 16/17，微信 8.x | 地图手势、定位权限、轮询、后台恢复、拨号 |
| 支付宝小程序 | Android/iOS 主流机型，支付宝 10.x | map 组件兼容、布局、轮询 |
| iOS Safari | iPhone 13/14/15 | SSE、安全区、双指缩放、前后台 |
| Android WebView/App | 主流厂商 | 地图渲染、返回键、后台恢复、拨号 |
| 鸿蒙 NEXT | 视覆盖需求 | 地图 SDK 与 WebView 差异 |

真机必测清单：

1. 双指缩放；拖动地图后自动退出跟随，锁定视野不被轮询拽回。
2. 抽屉收起/展开、催单弹窗、返回；无历史时跳订单详情。
3. 联系门店拉起系统拨号，号码与订单渠道一致。
4. 切后台 1 分钟再回前台：连接恢复、仅 1 条新连接、数据立即刷新。
5. Wi‑Fi ↔ 4G 切换、飞行模式 30s：断线重连 ≤5s。
6. 拒绝定位权限：地图与订单流程不崩溃。
7. 弱网/低电量：首帧 ≤5s，期间保留旧数据。

## 7. 执行方式

### H5

```bash
cd waimai
npm run e2e                       # 全部 H5 用例
npm run e2e -- map-render         # 地图渲染
npm run e2e -- map-interact       # 交互
npm run e2e -- sse-interaction    # SSE
E2E_MAP_KEY=xxx E2E_SCREENSHOT=1 npm run e2e   # 截图基线
E2E_BASE_URL=https://<env>/waimai/ npm run e2e # 指向真实环境
```

### 小程序

```bash
cd waimai
npm run e2e:mp        # 需微信开发者工具 CLI；先构建 mp-weixin
```

环境变量：

| 变量 | 默认 | 说明 |
|---|---|---|
| `WECHAT_CLI` | 自动探测 | 微信开发者工具 CLI 路径 |
| `MP_PROJECT` | `dist/build/mp-weixin` | 小程序构建产物目录 |
| `MP_AUTO_PORT` | `9420` | 自动化端口 |
| `E2E_MOCK_PORT` | `5199` | Mock 服务端口 |
| `MP_SKIP_BUILD` | 空 | 设置后跳过构建 |

## 8. CI 与执行策略

| 任务 | 触发 | 环境 |
|---|---|---|
| Vitest（228 用例） | 每次提交 | Linux，秒级 |
| Playwright L1/L2 | PR / 合并前 | Linux + xvfb，放行腾讯地图域名 |
| 截图回归 | 每日/发版前 | 固定浏览器与视口 |
| 小程序冒烟 | 发版前 | Windows/macOS 自托管 Runner |
| 真机矩阵 | 发版前 | 手工清单 + 截图/录屏归档 |

地图与 SSE 对时序敏感，Playwright 保持单 worker；失败重试 1 次，保留 trace 与截图。

## 9. 通过标准

- P0 地图/SSE 用例 100% 通过，P1 ≥95%。
- 位置上报到 UI 更新 P95 ≤3s；断线恢复 ≤5s。
- 截图差异 <0.5%（mask 动态区域），无 console error、无重复 EventStream。
- 真机清单无阻塞项：地图白屏、手势失效、后台不恢复、越权数据泄露。

## 10. 风险与规避

| 风险 | 规避 |
|---|---|
| 腾讯地图 Key 配额/瓦片不稳定 | 逻辑断言走 `__trackState`；截图任务独立 |
| SSE 被代理缓冲 | 校验 `X-Accel-Buffering: no` 与 `proxy_buffering off` |
| Mock 与真实后端漂移 | 定期用测试渠道跑 L2 同场景 |
| 时序抖动导致 flaky | 单 worker、显式轮询断言、禁止 `networkidle` |
| 登录态过期 | 复用 `storageState`，失效后重新登录 |
| 真机差异 | 固定设备矩阵，截图归档对比 |

## 11. 后续计划

1. 用真实测试渠道补 L2 用例。
2. 完成 `mp-e2e` 在微信开发者工具与真机上的执行，补支付宝脚本。
3. 生成首版地图截图基线并接入发版检查。
4. 输出真机执行记录模板。
