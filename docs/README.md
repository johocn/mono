# 工作区文档总览（mono）

> 根目录：`d:\zhao`（git 仓库 `mono`）
> 用途：把跨项目文档集中管理，同时让每个项目有独立、可检索的文档目录。
> 最后整理：2026-11-29

## 1. 目录分层

```
d:\zhao\docs\
├── README.md                  # 本文件：工作区文档总览
├── documentation-checklist.md # ★ 文档结构与维护检查清单
├── projects\                  # ★ 按项目组织的开发文档
│   ├── vendure\               # 电商项目：vendure 后端 + vshop C 端 + web-admin
│   └── strapi\                # Strapi 内容平台 / SSO 项目
├── manual\                    # 操作手册（按业务/角色，偏使用说明）
├── domains\                   # 领域专题
├── specs\                     # 设计规格
├── plans\                     # 实施计划
├── changelog\                 # ★ 历史落地记录（按月归档，新内容写专题页，仅历史事实追加）
├── superpowers\               # 过程性计划/研究记录
└── *.md                       # 历史专题文档（跨项目或单项目深挖）
```

**分工原则**

| 类型 | 放哪里 | 例子 |
|---|---|---|
| 项目开发入门、架构、规范 | `docs/projects/<项目>/` | 启动流程、插件规范、检查清单 |
| 操作手册、培训材料 | `docs/manual/` | 后台操作、骑手/商家手册 |
| 方案与设计 | `docs/specs/`、`docs/plans/` | 功能设计、迁移方案 |
| 历史落地记录 | `docs/changelog/` | 按月归档的已上线事项（[索引](./changelog/README.md)） |
| 历史专题 | `docs/*.md` | 安全加固、支付迁移、对账口径 |

## 2. 已建立文档的项目

| 项目 | 代码目录 | 文档入口 | 说明 |
|---|---|---|---|
| Vendure 电商 | `vendure`、`vshop`、`vshop/web-admin` | [projects/vendure/README.md](./projects/vendure/README.md) | 多租户电商：Vendure 后端 + C 端 + 运营后台 |
| Strapi 内容平台 | `strapi`、`strapi-course`、`strapi-backend`、`strapi-wealth` | [projects/strapi/README.md](./projects/strapi/README.md) | Strapi 5.47 插件化后端（22 个 `zhao-*` 插件）+ C 端 + 运营/SSO 后台 |

### 2.1 两个项目的边界

- **Vendure 电商**：`docs/projects/vendure/` 下的 9 篇文档，覆盖 `vendure` / `vshop` / `vshop/web-admin`。
- **Strapi 内容平台**：`docs/projects/strapi/` 下的 9 篇文档，覆盖 `strapi` / `strapi-course` / `strapi-backend`；更深的插件分册见 `strapi/docs/code-wiki/`。
- 两套系统互不替代：电商的租户、订单、支付看 Vendure；内容、课程、积分、SSO、官网看 Strapi。

## 3. 仓库根入口约定

每个主要代码仓库根目录放一个 `PROJECT_GUIDE.md`，只做三件事：

1. 指向 `docs/projects/<项目>/README.md`；
2. 列出本仓库最常用的 3-5 条命令；
3. 提醒本仓库内不要重复维护整套文档。

现有入口：

- `vendure/PROJECT_GUIDE.md`
- `vshop/PROJECT_GUIDE.md`
- `strapi/PROJECT_GUIDE.md`
- `strapi-course/PROJECT_GUIDE.md`
- `strapi-backend/PROJECT_GUIDE.md`

**不要**把完整文档复制进仓库：`vendure/docs/` 是 Vendure 官方文档包 `@vendure/docs`（MDX + manifest），占用会污染上游结构；`vshop/docs/` 已有运营手册与截图，定位不同。

## 4. 其他目录（暂未建项目文档）

工作区还有大量在研/实验/备份目录，例如：

- 业务相关：`nshop`、`usemall`、`waimai`、`onebridge-web`、`vcash`、`ldb-admin`、`tcm-workbench`、`contract-sign`、`guangmingzang-*`
- 游戏/互动：`game-server`、`xgame`、`monopoly`、`doudizhu`、`tetris`、`xiuxian`、`laya-brawler`、`tour-game`
- 临时/备份：`_admin_assets_bak_*`、`_h5*`、`_backup`、`_deploytmp`、`_tmp*`、`snapshot`、`reports`、`screenshots`、`logs`

需要长期维护时，按同样方式新建 `docs/projects/<name>/README.md`，并在上表登记。

## 5. 维护规则

1. 一个项目只有一个文档入口（`projects/<name>/README.md`），其他文章从入口链出去。
2. 跨项目内容（服务器、域名、通用发布流程）放 `docs/` 根或 `docs/manual/`，不要塞进某个项目目录。
3. 文档随代码变更同步：插件顺序、环境变量、构建/发布命令、目录结构变化时必须更新。
4. 文档中引用代码用仓库相对路径；引用其他项目文档用相对链接，避免绝对路径。
5. 过程性内容（一次性排查记录、临时方案）放 `docs/superpowers/` 或 `docs/plans/`，不要混入项目入口。
6. 新增、移动或重命名文档前，先过一遍 [文档结构与开发规范检查清单](./documentation-checklist.md)。
