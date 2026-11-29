# Strapi 内容平台文档入口

> 所属工作区：[docs 文档总览](../../README.md) · 项目目录：`d:\zhao\docs\projects\strapi`
> 权威资料：`docs/project-architecture.md`（最后更新 2026-08-09）

## 1. 项目组成

| 目录 | 角色 |
|---|---|
| `d:\zhao\strapi` | 主后端：Strapi v5.45 + 16 个 `zhao-*` 插件 |
| `d:\zhao\strapi-course` | C 端前端：UniApp H5 + 微信小程序（看视频答题赢积分） |
| `d:\zhao\strapi-backend` | SSO 后台前端：UniApp H5 管理后台 |
| `d:\zhao\strapi-wealth` | 理财/基金相关前端或服务 |

## 2. 核心事实（摘自架构文档）

| 项 | 值 |
|---|---|
| Strapi 版本 | v5.45.0 |
| Node.js | 20 |
| 数据库 | PostgreSQL（`127.0.0.1:5432`，db=`strapi`），支持 mysql/sqlite 切换 |
| Redis | Bull 队列（`127.0.0.1:6379`） |
| 端口 | `1337` |
| 架构模式 | 业务全部通过 `plugins/` 实现，`src/api/` 为空 |
| 插件注册 | `config/plugins.ts`（Linux 相对路径）/ `config/plugins-windows.ts`（Windows 绝对路径） |
| 迁移 | `zhao-common` 提供 `migration-runner` 服务 |

主要插件：`zhao-auth`、`zhao-channel`、`zhao-common`、`zhao-course`、`zhao-deal`、`zhao-logistics`、`zhao-oss`、`zhao-point`、`zhao-quiz`、`zhao-sso`、`zhao-studio`、`zhao-tag`、`zhao-third`、`zhao-track`、`zhao-wealth`、`zhao-website`。

关键中间件：

- `site-resolver`：从 Host 解析站点，注入 `ctx.state.siteDocumentId`
- `tenant-context-resolver`：注入租户上下文
- `is-authenticated` / `has-permission` / `has-channel-access`：鉴权与权限

## 3. 文档索引

| 内容 | 位置 |
|---|---|
| 完整架构地图（目录、16 插件、部署） | [project-architecture.md](../../project-architecture.md) |
| 操作手册 | [manual/](../../manual/) |
| 设计规格 | [specs/](../../specs/) |
| 实施计划 | [plans/](../../plans/) |
| SSO / 财富相关设计 | [sso-wealth-design.md](../../sso-wealth-design.md)、[wealth-redesign-design.md](../../wealth-redesign-design.md) |
| 微信开发指南 | [wechat-dev-guide.md](../../wechat-dev-guide.md) |

## 4. 常用命令（以 `d:\zhao\strapi` 为准）

```powershell
cd d:\zhao\strapi
npm install
npm run develop      # 本地开发，默认 1337
npm run build        # 管理面板构建
npm run start        # 生产启动
```

> 具体脚本以 `strapi/package.json` 为准；服务器内存不足时采用本地构建后上传，不在服务器构建。

## 5. 注意

- 本目录只是 Strapi 项目的文档入口，不复制 `project-architecture.md` 正文，避免两份内容漂移。
- Vendure 电商项目与 Strapi 内容平台是两套独立系统，排障时先确认域名/接口归属，不要混用文档。
- 新增 Strapi 相关设计文档优先放 `docs/specs/` 或 `docs/plans/`，并在本页补索引。
