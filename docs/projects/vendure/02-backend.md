# 02 后端：结构、装配与基础设施

对应仓库：`d:\zhao\vendure`

## 1. 目录地图

```
vendure/
├── packages/
│   ├── dev-server/          ★ 启动装配层（唯一入口）
│   │   ├── index.ts             启动：runMigrations → bootstrap
│   │   ├── index-worker.ts      worker 进程入口
│   │   ├── dev-config.ts        VendureConfig（约 890 行，所有插件在此注册）
│   │   ├── prod-start.js        生产启动脚本（加载 .env → require('./dist/index')）
│   │   ├── migration.ts         迁移 CLI（generate / run / revert）
│   │   ├── migrations/          全局迁移文件（时间戳-名称.ts）
│   │   ├── graphql-depth-limit.ts
│   │   ├── login-rate-limit.ts
│   │   └── tsconfig.prod.json   生产编译配置
│   ├── core/ common/            Vendure 官方核心（尽量不改）
│   ├── admin-ui/ dashboard/     官方管理界面
│   ├── email-plugin/ asset-server-plugin/ 等官方插件
│   └── *-plugin/                自研业务插件（见 03 文档）
├── build-prod.ps1           生产构建脚本（本地构建，产物提交/上传）
├── pnpm-workspace.yaml
└── package.json             lerna 脚本 + packageManager: pnpm@11.9.0
```

## 2. 启动流程

`packages/dev-server/index.ts`：

```ts
runMigrations(devConfig)
  .then(() => bootstrap(devConfig, { nestApplicationOptions: { rawBody: true } }))
  .then(app => {
    if (process.env.RUN_JOB_QUEUE === '1') return app.get(JobQueueService).start();
  });
```

两个关键点：

1. **先跑迁移再启动**。即使 `DB_SYNC=0`，启动时也会执行 `migrations` 目录中未应用的迁移。
2. `rawBody: true` 是微信支付 V3 回调验签的硬要求（必须基于原始报文字节，不能 JSON 反序列化后再拼接）。

`prod-start.js`：

- 设置 `NODE_ENV=production`、`IS_PROD=true`，强制关闭所有 `DEV_BYPASS_*`
- 先读进程 cwd 的 `.env`，再读仓库根 `.env`（pm2 cwd 是 `packages/dev-server`）
- 校验 `COOKIE_SECRET`，缺失直接退出
- `require('./dist/index')`，即生产运行的是编译产物，不依赖 ts-node

本地开发脚本（`packages/dev-server/package.json`）：

| 命令 | 作用 |
|---|---|
| `npm run dev` | 同时起 server + worker（`concurrently`） |
| `npm run dev:server` | 只起 server（ts-node） |
| `npm run dev:worker` | 只起 worker |
| `npm run populate` | 灌官方示例数据 |
| `npm run populate:china` | 灌中国本地化数据 |
| `npm run e2e:marketplace` / `e2e:tenant-inventory` | 端到端脚本 |

## 3. VendureConfig 关键配置（dev-config.ts）

| 配置 | 值 / 位置 | 说明 |
|---|---|---|
| `apiOptions.port` | `API_PORT` 或 Vendure 默认 | 生产 3020，本地 3000 |
| `apiOptions.shopApiPath` / `adminApiPath` | `/shop-api` / `/admin-api` | 官方常量 |
| `trustProxy` | `1` | Nginx 之后取真实 IP（登录限速依赖） |
| `adminApiPlayground` / `shopApiPlayground` | 生产关闭 | 避免暴露 schema |
| `adminApiValidationRules` / `shopApiValidationRules` | 深度限制规则 | `GRAPHQL_MAX_DEPTH`，默认 12 |
| `middleware` | assets CORS、admin-api GET 兜底、登录限速、CSRF | 见下文 |
| `authOptions.tokenMethod` | `['bearer','cookie','api-key']` | 三种登录态都支持 |
| Cookie 名 | `vshop_sid` / `vadmin_sid` | Shop 与 Admin 分离，互不覆盖 |
| `authOptions.cookieOptions.secret` | `COOKIE_SECRET` | 缺失或 <32 字符直接抛错 |
| `customPermissions` | `TenantSettingsManage`、`TenantPromotionManage` | 渠道级租户配置/营销权限 |
| `dbConnectionOptions` | `getDbConfig()` | 见第 5 节 |
| `schedulerOptions.runTasksInWorkerOnly` | `false` | 生产单进程，必须让定时任务在主进程跑 |
| `logger` | 生产 `Info`，开发 `Verbose` | `DefaultLogger` |

### 3.1 自定义中间件（都在 `apiOptions.middleware`）

1. `/assets`：补 `Access-Control-Allow-Origin: *`。
2. `/admin-api`：GET 且无 `query` 参数时返回 200 + GraphQL 错误信封，避免浏览器控制台 400 刷屏。
3. `/shop-api` 与 `/admin-api`：`loginRateLimit`（IP + 账号，5 次失败 / 15 分钟）。
4. `/shop-api` 与 `/admin-api`：`csrfCookieGuard`（写方法校验 Origin/Referer/Sec-Fetch-Site；无头调用放行）。

CSRF 白名单来源：`CSRF_ALLOWED_ORIGINS`，未设置时用代码内置默认（`https://e.joho.cn`、`https://www.youshop.cn`、`https://www.yourbao.cn`、`localhost:5280/3000`、`127.0.0.1:3100`、`g.joho.cn` 等）。

## 4. 插件注册：顺序就是语义

`dev-config.ts` 的 `plugins` 数组（约 555–842 行）是全系统装配清单。按职责分组：

| 组 | 插件（按注册顺序） |
|---|---|
| 基础/调试 | ReadonlySettingsTestPlugin、HardenPlugin（生产）、dev 演示插件（非生产）、GraphiqlPlugin（非生产） |
| Vendure 官方 | AssetServerPlugin、DefaultSearchPlugin、DefaultJobQueuePlugin、DefaultSchedulerPlugin、EmailPlugin、TelemetryPlugin（可选）、AdminUiPlugin、DashboardPlugin |
| 多租户底座 | CjkPlugin、ShopPlugin、ShopTemplatePlugin、DiyPlugin、PickupPlugin |
| 认证 | PhoneAuthPlugin、WechatAuthPlugin（条件）、DouyinAuthPlugin（条件） |
| 支付/订单 | AlipayPlugin（条件）、WechatpayPlugin、OrderTimeoutPlugin、InvoicePlugin、InvoicePdfPlugin、RechargeCardPlugin、BillPayPlugin、PaymentSchedulePlugin、InstallmentPlugin |
| 营销/会员 | GroupBuyPlugin、FlashSalePlugin、DistributionPlugin、MemberLevelPlugin、CheckinPlugin、LotteryPlugin、PointsMallPlugin、CouponPlugin、VoucherPlugin、PreSalePlugin、SubscriptionPlugin |
| 交易/售后 | AfterSalesPlugin、SalesPlugin、VcashPosPlugin、VcashOfflinePlugin |
| 履约/配送 | DeliveryPlugin、CampusDeliveryPlugin、CampusJianghuPlugin、LogisticsPlugin、DeliveryGatewayPlugin、MarketplacePlugin |
| 商品/内容 | ReviewPlugin、FavoritePlugin、ProductSurveyPlugin、ShoppingCirclePlugin、FeedbackPlugin、LiveStreamingPlugin、MeiliSearchPlugin |
| 商家/运营 | MerchantPlugin、OperationsPlugin、CustomerServicePlugin、InventoryPlugin、MessagePlugin、NotificationPlugin、OnebridgePlugin |
| 其他 | EcoPlugin、TcmClinicPlugin、RedisStockPlugin、LogisticsApiPlugin、OssPlugin、WechatSubscribeMessagePlugin、WechatShoppingAssistantPlugin（条件） |
| 末尾覆盖 | RelaxArrangingPaymentGuardPlugin、DisableSellerSplitPlugin |

**不能随意调整顺序的几组**（代码注释已写明原因）：

- `LogisticsPlugin` 必须在 `MarketplacePlugin` 之后：两者都设置 `stockLocationStrategy`，后注册者生效。
- `DeliveryGatewayPlugin` 必须在 `LogisticsPlugin` 之后。
- `RelaxArrangingPaymentGuardPlugin` 在 Marketplace/Logistics 之后、`DisableSellerSplitPlugin` 之前。
- `DisableSellerSplitPlugin` 必须最后：把 `orderSellerStrategy` 恢复为 `DefaultOrderSellerStrategy`，根治 Marketplace 把租户订单拆成“幽灵配送子单”。
- `DiyPlugin` 必须位于设置 `orderItemPriceCalculationStrategy` 的配置之后（它包装原策略）。

新增插件时，先判断它属于哪一组、是否覆盖全局策略，再决定插入位置。

## 5. 数据库与迁移

`getDbConfig()`（`dev-config.ts` 末尾）：

| `DB` | 类型 | 同步策略 |
|---|---|---|
| 未设置 / `mysql` / `mariadb` | `mariadb` | `synchronize: true`，固定 `127.0.0.1:3306 / vendure-dev / vendure / password` |
| `postgres` | `postgres` | `synchronize: process.env.DB_SYNC !== '0'`，连接参数来自 `DB_HOST/DB_PORT/DB_USERNAME/DB_PASSWORD/DB_NAME/DB_SCHEMA` |
| `sqlite` | `better-sqlite3` | `synchronize: true`，`packages/dev-server/vendure.sqlite` |
| `sqljs` | `sqljs` | `synchronize: true`，内存 + 文件持久化 |

`dbConnectionOptions` 里 `migrations: [path.join(devServerDir, 'migrations/*.ts')]`，所以全局迁移放在 `packages/dev-server/migrations/`；插件自己的迁移（例如 campus、onebridge）以 `providers` 形式注册，随插件加载。

迁移命令（在 `packages/dev-server` 下）：

```powershell
# 生成（基于当前实体与数据库差异）
node -r ts-node/register -r dotenv/config -r tsconfig-paths/register migration.ts generate add_xxx

# 手动执行（正常启动会自动执行）
node -r ts-node/register -r dotenv/config -r tsconfig-paths/register migration.ts run

# 回滚最后一个
node -r ts-node/register -r dotenv/config -r tsconfig-paths/register migration.ts revert
```

**生产切 `DB_SYNC=0` 的原因**：线上 PostgreSQL 长期自动同步后，`order` 表累积了 1400+ 个已删列，接近 PostgreSQL 1600 列上限，再同步会直接启动失败。切到 `DB_SYNC=0` 后，表结构必须靠迁移维护。

## 6. 鉴权与权限

- 登录态：`Authorization: Bearer <token>`（前端主要用法）或 HttpOnly Cookie（`vshop_sid` / `vadmin_sid`）。
- 渠道身份：请求头 `vendure-token`，与登录态相互独立。
- 权限装饰器：`@Allow(Permission.Public)`、`@Allow(Permission.Authenticated)`、`@Allow('CampusConfig')` 等。
- 自定义权限通过 `config.authOptions.customPermissions` 注册：
  - `TenantSettingsManage` / `TenantPromotionManage`（cjk）
  - `CampusConfig`、`CampusAuditRider`、`CampusViewDispatch`、`CampusDispatch`、`CampusMerchant`、`CampusCodReceipt`、`CampusCodReceiptVoid`（campus）
  - 跨境相关权限在 `onebridge-plugin/src/permissions.ts`
- 认证插件：手机号（`phone-auth-plugin`）、微信（`wechat-auth-plugin`）、抖音（`douyin-auth-plugin`）、SSO（`cjk-plugin/src/auth/sso-authentication-strategy.ts`）。

**安全约定**：admin resolver 不写 `@Allow` 时 Vendure 的 `PermissionGuard` 会放行空权限列表，等于匿名可访问。新增 admin 接口必须显式声明权限（历史漏洞见 `docs/vendure-hardening-plan.md`）。

## 7. GraphQL 扩展方式

Vendure 3 的插件用 `@VendurePlugin` 声明 API 扩展。以 `onebridge-plugin/src/plugin.ts` 为例：

```ts
@VendurePlugin({
    imports: [PluginCommonModule],
    entities: [Rfq, RfqQuote, /* ... */],
    providers: [CreateOnebridgeTablesMigration, /* services, subscribers */],
    controllers: [OnebridgePaymentController],
    shopApiExtensions: {
        schema: () => gql(onebridgeShopTypeDefs),
        resolvers: [OnebridgeShopResolver, /* field resolvers */],
    },
    adminApiExtensions: {
        schema: () => gql(onebridgeAdminTypeDefs),
        resolvers: [OnebridgeAdminResolver],
    },
    configuration: config => { /* customFields / permissions / handlers */ },
    dashboard: '../dashboard/index.tsx',
    compatibility: '^3.0.0',
})
export class OnebridgePlugin {
    static init(options?: OnebridgePluginOptions) { /* ... */ }
}
```

要点：

- `entities` 必须列出插件新增实体，TypeORM 才会建表。
- `providers` 里注册 service、subscriber、迁移类。
- `configuration` 钩子用于合并 `customFields`、权限、支付 handler、订单流程。
- `init()` 静态方法用于接收插件选项（`PluginCommonOptions` 自定义）。
- 业务 schema 通常单独放 `src/api/*.graphql` 或 template string，resolver 用 `@Resolver()` + `@Query/@Mutation`。

## 8. 异步任务

- **JobQueue**：`DefaultJobQueuePlugin`，队列落数据库。`index.ts` 只有在 `RUN_JOB_QUEUE=1` 时才启动队列消费者；生产由 `prod-start.js` 启动单进程，需确认该环境变量已设置。
- **Scheduler**：`DefaultSchedulerPlugin`，`runTasksInWorkerOnly: false`（生产单进程，定时任务必须在主进程执行）。内置任务：`cleanSessionsTask`、`cleanOrphanedSettingsStoreTask`。
- 插件内的 `*.job.ts`（campus 大量使用）通过 `@ScheduledTask` 或 JobQueue 注册。

## 9. 测试

| 范围 | 命令 | 说明 |
|---|---|---|
| 单个插件 | `cd packages/<plugin>; npm run test` | 多数插件用 `vitest --config vitest.config.mts --run` |
| 全仓 | `npm run test`（根目录） | `lerna run test --stream --no-bail` |
| e2e | `npm run e2e`（根目录） | `lerna run e2e` |
| dev-server 业务 e2e | `npm run e2e:marketplace` 等 | 见 dev-server scripts |

campus 插件的测试文件与源码同目录（`*.spec.ts`），覆盖调度、售后、限流、迁移一致性等；新增规则时优先补对应 `*.spec.ts`。

## 10. 构建

生产构建用 `d:\zhao\vendure\build-prod.ps1`：

1. 构建官方包：`common`、`core`、`admin-ui-plugin`、`asset-server-plugin`、`email-plugin`
2. 逐包构建业务插件（脚本内 `$bizPkgs` 列表，含 cjk / campus-delivery / onebridge）
3. `packages/dev-server` 执行 `tsc -p tsconfig.prod.json` → `dist/`
4. 在 dev-server 下执行 `vite build` 构建 Dashboard，注入 `VITE_ADMIN_API_HOST=auto`、`VITE_ADMIN_API_PORT=auto`、`IS_PROD=true`

脚本注释写明策略：**本地构建，产物提交/上传，服务器不构建**。新增插件若不在 `$bizPkgs` 列表中，需要手动加进去，否则生产缺 `lib/`。
