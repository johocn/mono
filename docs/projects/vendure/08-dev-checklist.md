# 08 开发规范检查清单

> 用途：开发前自检、提测前自检、Code Review 对照。
> 标记说明：`[阻断]` = 不满足不能合并/上线；`[建议]` = 应尽量满足。
> 所有路径与命令均来自当前仓库，配套细节见 [02-backend](./02-backend.md)、[04-frontend](./04-frontend.md)、[07-conventions-and-pitfalls](./07-conventions-and-pitfalls.md)。

## 0. 三条铁律

- [ ] `[阻断]` 业务代码写在 `packages/*-plugin`，不写进 `packages/dev-server`（它只做装配）。
- [ ] `[阻断]` 任何 schema 变更（实体/字段/表）都有对应迁移，且兼容 `DB_SYNC=0` 的生产环境。
- [ ] `[阻断]` 新增 admin resolver 必须显式声明 `@Allow` 权限，不允许“忘了写”。

---

## A. 通用开工前

- [ ] 确认改动归属：后端 `d:\zhao\vendure` / C 端 `d:\zhao\vshop` / 后台 `d:\zhao\vshop\web-admin`，三者不要混改。
- [ ] 确认当前分支与远端状态（后端 `release/m3-onebridge`，前端 `master`），先 `git status` 看清已有改动。
- [ ] 检索是否已有同类实现：`packages/*-plugin`、`src/api/queries|mutations`、`web-admin/src/apis`。
- [ ] 涉及历史决策时先查 `d:\zhao\docs\` 专题文档（安全加固、token 迁移、代买单等）。
- [ ] `[阻断]` 未经明确要求不 commit / push；不把构建产物、临时脚本、密钥带进提交。

---

## B. 后端：新增或修改 GraphQL 接口

- [ ] `[阻断]` admin 接口写 `@Allow(...)`；公开接口才用 `@Allow(Permission.Public)`。
- [ ] `[阻断]` shop 接口按需限制：需要登录用 `Permission.Authenticated`，匿名可读才用 `Public`。
- [ ] resolver 只做参数校验与编排，业务逻辑放在 service。
- [ ] 返回类型在 schema 中显式声明，避免 `any` 泄漏到前端。
- [ ] 分页参数有上限（如 `pageSize` 不超过 100），防止全表拉取。
- [ ] 查询字段与前端 `src/api/queries/*.ts` / `web-admin/src/apis/*.ts` 同步更新。
- [ ] `[建议]` 新增查询考虑 GraphQL 深度与复杂度（生产复杂度上限 9500，深度默认 12）。

---

## C. 后端：实体、字段、迁移（最高风险区）

- [ ] `[阻断]` 新增实体已在插件 `@VendurePlugin({ entities: [...] })` 注册。
- [ ] `[阻断]` 新增 `customFields` 已确认列名：`customFields` + 字段名首字母大写、其余小写（如 `deliveryFee → customFieldsDeliveryfee`）。
- [ ] `[阻断]` 迁移幂等：使用 `ADD COLUMN IF NOT EXISTS` 或先查 `information_schema` / `hasColumn`。
- [ ] `[阻断]` 迁移同时兼容 PostgreSQL 与本地 MariaDB（必要时按 `queryRunner.connection.options.type` 分支）。
- [ ] `[阻断]` 迁移位置正确：全局放 `packages/dev-server/migrations/`，插件私有放插件 `src/migrations/` 并在 `providers` 注册。
- [ ] `[阻断]` 生产 `DB_SYNC=0` 场景下，列必须在服务启动前存在；不要依赖 `OnApplicationBootstrap` 补列。
- [ ] 迁移 `down()` 可回滚，且不会误删业务数据。
- [ ] 结构化 JSON 字段用 `type: 'text'`（Vendure 3.6.4 无 `json` 类型），读取统一走解析函数。
- [ ] `[建议]` 新增/修改后跑一次相关包的迁移覆盖测试（如 campus 的 `migrations-coverage.spec.ts`）。

生成/执行迁移（在 `packages/dev-server`）：

```powershell
node -r ts-node/register -r dotenv/config -r tsconfig-paths/register migration.ts generate add_xxx
node -r ts-node/register -r dotenv/config -r tsconfig-paths/register migration.ts run
```

---

## D. 后端：鉴权与安全

- [ ] `[阻断]` 不把 `vendure-token`（渠道 token）当登录 token 使用。
- [ ] `[阻断]` 生产 `COOKIE_SECRET` 由环境变量注入且 ≥32 字符。
- [ ] `[阻断]` 新站点/新域名上线时，把 origin 加入 `CSRF_ALLOWED_ORIGINS`，否则写请求 403 `CSRF_BLOCKED`。
- [ ] `[阻断]` 第三方密钥只走环境变量，不写进代码/文档/提交。
- [ ] 会话失效判定同时覆盖 HTTP 401 与 GraphQL `errors[].extensions.code`（`UNAUTHORIZED` / `FORBIDDEN`）。
- [ ] 新增自定义权限已在 `config.authOptions.customPermissions` 注册，并在后台菜单/页面同步使用。
- [ ] `[建议]` 新增写接口考虑幂等（支付回调、退款、补偿场景必须幂等）。

---

## E. 后端：多租户

- [ ] `[阻断]` 业务逻辑以 `ctx.channel` 为准，不信任前端传入的 `channelId`。
- [ ] `[阻断]` 跨表查询订单时按渠道过滤（`order_channels_channel`），避免租户间数据串读。
- [ ] `[阻断]` 公开查询不批量返回其他渠道的 token（参考 `shopChannels`：仅当前渠道返回 token）。
- [ ] 明确空 `vendure-token` 的行为：会落到默认渠道；依赖渠道的接口要显式校验。
- [ ] 平台主域（聚合首页）与独立租户域名的逻辑分支都要覆盖。
- [ ] `[建议]` 涉及域名解析的新缓存加清晰的失效策略。

---

## F. 后端：订单、支付与售后

- [ ] `[阻断]` 不删除 `bootstrap(devConfig, { nestApplicationOptions: { rawBody: true } })`，否则微信支付 V3 回调验签失败。
- [ ] `[阻断]` 支付回调、退款重试、超时补偿必须幂等，可重复执行。
- [ ] 修改订单流程前确认插件顺序：`RelaxArrangingPaymentGuardPlugin` 在 Marketplace/Logistics 之后、`DisableSellerSplitPlugin` 之前，后者必须最后。
- [ ] C 端可支付状态包含 `AddingItems` 的约定不要单方面改后端（`payment.vue` 会自行 transition）。
- [ ] 售后配置的送达门槛（`deliveryStatus=delivered`）与业务预期一致。
- [ ] 新增支付方式同步维护 `WECHATPAY_CALLBACK_METHOD_MAP` / 回调 URL。
- [ ] `[建议]` 金额统一用“分”存储与传输，展示层再转元。

---

## G. 后端：定时任务、异步与多实例

- [ ] `[阻断]` 新增 `*.job.ts` 必须幂等，并加 advisory lock / job lock（参考 campus）。
- [ ] `[阻断]` 多实例部署时 `CAMPUS_DEDUPE_DRIVER` 必须为 `db` 或 `redis`，并同步 `CAMPUS_INSTANCE_COUNT`。
- [ ] 确认生产单进程假设：`schedulerOptions.runTasksInWorkerOnly = false`；若改集群需重新评估重复执行。
- [ ] JobQueue 场景确认 `RUN_JOB_QUEUE=1`。
- [ ] 长任务设置超时与重试上限，失败有告警（notification / feishu）。
- [ ] `[建议]` 任务日志带任务名与关键业务 ID，便于排查。

---

## H. 后端：插件注册与构建

- [ ] `[阻断]` 新插件已加入 `dev-config.ts` 的 `plugins`，位置符合覆盖关系（订单流程/库存策略/价格策略/权限）。
- [ ] `[阻断]` 新插件已加入 `build-prod.ps1` 的 `$bizPkgs`，否则生产缺 `lib/`。
- [ ] `[阻断]` 插件包 `package.json` 的 `main` / `types` / `build` / `test` 脚本齐全。
- [ ] 插件入口 `index.ts` 正确导出 `plugin`、`types`、需要被外部引用的实体/服务。
- [ ] `[建议]` 新插件补 `vitest.config.mts` 与至少一个 `*.spec.ts`。
- [ ] 构建前确认没有旧 `dist` 干扰；Dashboard 构建前清理 `packages/dev-server/dist`。

验证命令：

```powershell
cd d:\zhao\vendure\packages\<plugin>
npm run test
npm run build
```

---

## I. C 端前端（vshop）

- [ ] `[阻断]` 页面首屏请求在租户 token 就绪后发起（租户闸门），避免读到默认渠道。
- [ ] `[阻断]` 接口调用走 `src/api/queries|mutations` 封装，不在页面直接拼 GraphQL。
- [ ] `[阻断]` 发布 lindabang 使用 `npm run build:h5:lindabang`，并确认 `verify:h5:lindabang` 通过。
- [ ] `[阻断]` 新增模板同时改 H5 动态组件映射（`src/templates/layouts.ts`）与小程序 `v-if` 链（`pages/home/index.vue`）。
- [ ] 跨端代码用 `#ifdef H5` / `#ifndef H5` 条件编译，不直接访问 `window` / `document`。
- [ ] 支付/下单请求使用 `PAYMENT_REQUEST_TIMEOUT_MS`，其他请求不要无限等待。
- [ ] 金额展示走 `src/utils/format.ts` / `shopDisplay.ts`，不在页面手写 `/100`。
- [ ] 新增页面已在 `src/pages.json` 注册（主包或对应分包）。
- [ ] `[建议]` 金额、优惠、装修合并等逻辑抽成纯函数并补 `*.test.ts`。
- [ ] `[建议]` 提交前跑 `npm run check:secrets`。

验证命令：

```powershell
cd d:\zhao\vshop
npm run test
npm run build:h5:lindabang
```

---

## J. 运营后台（web-admin）

- [ ] `[阻断]` 新增页面已在 `src/pages.json` 注册。
- [ ] `[阻断]` 新增菜单入口已加到 `src/constants/menus.ts`（Drawer 与工作台共用）。
- [ ] `[阻断]` 菜单 `perm` 与页面 `usePermGuard(...)` 使用的权限点在后端已注册。
- [ ] `[阻断]` 接口封装在 `src/apis/<域>.ts`，页面不直接建 `GraphQLClient`。
- [ ] 请求走 `src/apis/client.ts`，自动带 `Authorization` 与 `vendure-token`，不要手写 header。
- [ ] 选店/渠道上下文从 `stores/tenantStore.ts` 取，不缓存到组件局部。
- [ ] 部署路径变更时同步 `src/manifest.json` 的 `h5.router.base` 与 Nginx。
- [ ] `[建议]` 关键操作（删除、审核、退款、改价）有二次确认与失败提示。

验证命令：

```powershell
cd d:\zhao\vshop\web-admin
npm run build:h5
```

---

## K. 测试要求

- [ ] `[阻断]` 后端改动至少跑对应插件测试；涉及订单/支付/迁移的必须补测试。
- [ ] `[阻断]` 前端改动涉及通用逻辑（金额、优惠、装修合并）必须补/更新单测。
- [ ] 后端单测文件命名 `*.spec.ts`（插件内），C 端 `*.test.ts`（`src/utils`）。
- [ ] 测试不依赖生产数据、不写真实外部服务；外部调用要可 mock。
- [ ] `[建议]` 修复 bug 时先补一个能复现的测试，再改实现。

---

## L. 发布前检查

### L.1 后端

- [ ] `.\build-prod.ps1` 成功，`packages/dev-server/dist` 已更新。
- [ ] 新增插件已包含在 `$bizPkgs`。
- [ ] 迁移已在目标库预演（或确认幂等可安全执行）。
- [ ] `COOKIE_SECRET`、`CSRF_ALLOWED_ORIGINS`、支付回调地址、`ONE_BRIDGE_CHANNEL_TOKEN` 等环境变量已配置。
- [ ] `pm2 restart vendure` 后检查启动日志无报错。
- [ ] `curl` 验证 `/shop-api` 与 `/admin-api` 可用。
- [ ] 抽查一个定时任务/Job 是否执行。

### L.2 C 端

- [ ] 构建命令与目标站点匹配（lindabang ≠ e.joho.cn）。
- [ ] `verify:h5:lindabang` 通过，产物中无旧域名。
- [ ] 首页、店铺页、商品详情、下单、支付、订单列表逐个走通。
- [ ] 多租户切换/独立域名访问正常。

### L.3 后台

- [ ] `npm run build:h5` 成功，产物部署到 `/guanli/`。
- [ ] 登录、选店、权限菜单、核心业务页（订单/售后/装修/校园）可用。
- [ ] 刷新内页不 404（hash 路由 + base 正确）。

---

## M. Code Review 快速对照

- [ ] 改动是否超出需求范围（顺手重构、无关注释、无关格式化）。
- [ ] 是否有未使用的变量/导出/文件（确定无用就删除，不留兼容壳）。
- [ ] 错误处理是否只在系统边界（用户输入、外部 API），内部不过度防御。
- [ ] 是否有硬编码租户、渠道 ID、域名、密钥。
- [ ] 是否有 `console.log` 留在生产路径。
- [ ] SQL/查询是否有全表扫描或无上限分页。
- [ ] 新增公开接口是否可能泄露其他租户数据。
- [ ] 迁移是否幂等、可回滚。
- [ ] 文档/注释是否与代码一致（尤其插件顺序与环境变量）。

---

## N. 常见“看似通过、实则有坑”

| 现象 | 真实原因 |
|---|---|
| 本地一切正常，生产启动崩 | `DB_SYNC=0` 下新字段列不存在；本地自动同步掩盖了问题 |
| 所有租户看到同一批商品 | 请求头缺 `vendure-token`，Vendure 静默使用默认渠道 |
| 支付回调偶尔验签失败 | body 被中间件/代理改写，`rawBody` 失效 |
| 一单变两单 | Marketplace 拆 Seller 子单；`DisableSellerSplitPlugin` 不在最后 |
| 定时任务生产不跑 | 单进程需 `runTasksInWorkerOnly=false`；JobQueue 需 `RUN_JOB_QUEUE=1` |
| 后台刷新 404 | H5 base 不是 `/guanli/` 或 Nginx 未回退 index.html |
| C 端接口全挂 | 用错构建模式，产物指向旧站域名 |
| 匿名能访问后台接口 | admin resolver 漏写 `@Allow` |
| 并发请求连环跳登录 | 未做失效去重（`handlingUnauthenticated`） |
| 多实例限流/去重失效 | `CAMPUS_DEDUPE_DRIVER=memory` |

---

## O. 一页命令速查

```powershell
# 后端
cd d:\zhao\vendure
pnpm install
pnpm --filter @vendure/dev-server dev
.\build-prod.ps1

# 后端单包
cd d:\zhao\vendure\packages\<plugin>
npm run test
npm run build

# C 端
cd d:\zhao\vshop
npm run dev:h5
npm run test
npm run build:h5:lindabang

# 后台
cd d:\zhao\vshop\web-admin
npm run dev:h5
npm run build:h5
```
