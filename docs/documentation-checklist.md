# 文档结构与开发规范检查清单

> 适用：`d:\zhao` 工作区（mono 仓库）及其下的 `vendure`、`vshop`、`strapi` 等独立仓库。
> 配套入口：[docs 文档总览](./README.md) · [Vendure 项目文档](./projects/vendure/README.md) · [Strapi 项目文档](./projects/strapi/README.md)
> 用法：新增/修改/迁移文档时逐项对照；`[阻断]` 不满足不要提交。

## 0. 三个基本原则

- [ ] `[阻断]` **单一事实源**：同一内容只维护一份，其他位置用链接指向，不复制正文。
- [ ] `[阻断]` **按项目隔离**：Vendure 电商与 Strapi 内容平台互不混写，跨项目内容才放 `docs/` 根。
- [ ] `[阻断]` **文档跟随代码**：命令、路径、插件顺序、环境变量变化时同步更新文档。

---

## 1. 先判断文档类型，再决定位置

| 文档类型 | 放置位置 | 示例 |
|---|---|---|
| 项目开发入门/架构/规范/检查清单 | `docs/projects/<项目>/` | `projects/vendure/02-backend.md` |
| 操作手册、培训材料 | `docs/manual/` | 后台操作、骑手/商家手册 |
| 功能设计、技术方案 | `docs/specs/` | 支付方案、数据模型设计 |
| 实施计划、排期拆解 | `docs/plans/` | 迭代计划、迁移步骤 |
| 过程性研究/一次性排查 | `docs/superpowers/` | 调研记录、临时实验 |
| 已上线的历史落地记录 | `docs/changelog/`（按月，索引 `changelog/README.md`） | 某日上线/事故/排障结论（新内容仍写专题页） |
| 跨项目通用内容 | `docs/` 根 | 工作区总览、通用发布流程 |
| 历史专题深挖 | `docs/*.md` | 安全加固、对账口径 |

检查：

- [ ] 能明确归入上表某一类，而不是“随手放 docs 根”。
- [ ] 不属于某个项目的临时记录，没有污染 `docs/projects/`。
- [ ] 跨项目内容没有塞进单个项目目录。

---

## 2. 项目文档目录规范

标准结构：

```
docs/projects/<project>/
├── README.md            # 唯一入口：项目边界、启动方式、文档索引
├── 01-architecture.md   # 编号文档：按阅读顺序
├── 02-backend.md
└── ...
```

检查：

- [ ] `[阻断]` 项目目录必须有 `README.md`，且是所有其他文档的总入口。
- [ ] 编号文档按“先总览、后分层、最后规范/清单”的顺序编排。
- [ ] 目录层级不超过 2 层；更深的内容合并或拆成独立专题。
- [ ] `README.md` 包含四块：项目组成、代码目录、启动/构建、文档索引。
- [ ] 新增文档已在 `README.md` 的索引表中登记。
- [ ] 项目边界写清楚（例如 Vendure 电商 vs Strapi 内容平台）。

---

## 3. 命名规范

- [ ] 入口统一 `README.md`（大写）。
- [ ] 普通文档用 ASCII kebab-case：`dev-workflow-and-deploy.md`。
- [ ] 需要阅读顺序时用两位数字前缀：`01-`、`02-`。
- [ ] 方案/计划带日期前缀：`2026-11-29-xxx.md`。
- [ ] 文件名不含空格、`#`、`?` 等特殊字符。
- [ ] 历史中文文件名（如 `t3-代买单-技术设计-委托单模式.md`）不批量重命名，避免断链；新增文件优先英文。

---

## 4. 仓库入口 `PROJECT_GUIDE.md`

主要代码仓库根目录必须有一个入口文件，只做三件事：

1. 指向 `docs/projects/<项目>/README.md`
2. 列出本仓库 3-5 条常用命令
3. 提醒本仓库内不要重复维护整套文档

检查：

- [ ] `[阻断]` 入口文件位于仓库根，不放进 `docs/` 子目录。
- [ ] `[阻断]` 使用相对路径（`../docs/projects/...`），不写死 `d:\zhao` 绝对路径。
- [ ] 没有复制整套文档正文。
- [ ] 文档目录迁移后，入口文件路径已同步更新。
- [ ] `vendure` 仓库特别确认：没有把项目文档写进 `vendure/docs/`（那是官方 `@vendure/docs` 包）。

现有入口：

- `d:\zhao\vendure\PROJECT_GUIDE.md`
- `d:\zhao\vshop\PROJECT_GUIDE.md`
- `d:\zhao\strapi\PROJECT_GUIDE.md`
- `d:\zhao\strapi-course\PROJECT_GUIDE.md`
- `d:\zhao\strapi-backend\PROJECT_GUIDE.md`

---

## 5. 链接与导航

- [ ] `[阻断]` 文档间使用相对链接（`./02-backend.md`、`../README.md`）。
- [ ] `[阻断]` 移动/重命名文件后，用全文检索确认没有旧路径残留。
- [ ] 每篇项目文档顶部有返回项目入口的链接。
- [ ] 项目 `README.md` 顶部有返回 `docs/README.md` 的链接。
- [ ] 链接锚点与标题一致，标题改动时同步改锚点。
- [ ] 外部链接优先使用官方文档，不使用会过期的短链。

检查旧路径与绝对链接：

```powershell
Get-ChildItem 'd:\zhao\docs' -Recurse -Filter *.md |
  Where-Object { $_.Name -ne 'documentation-checklist.md' } |
  Select-String -Pattern 'project-guide|\]\([A-Za-z]:\\'
```

---

## 6. 禁止事项

- [ ] `[阻断]` 不把项目文档写进 `vendure/docs/`（Vendure 官方文档包）。
- [ ] `[阻断]` 不在两个项目目录间复制同一篇文档。
- [ ] `[阻断]` 不写入密钥、Token、生产账号、真实用户隐私数据。
- [ ] `[阻断]` 不提交 `node_modules`、构建产物、截图备份目录。
- [ ] 不把 Strapi 的架构、插件、端口写进 Vendure 文档，反之亦然。
- [ ] 不用文档记录一次性聊天结论，过程性内容放 `superpowers/` 或 `plans/`。

---

## 7. 必须更新文档的触发条件

出现以下变化时，对应文档必须同步：

- [ ] 启动/构建/发布命令变化 → 项目 `README.md`、`06-dev-workflow-and-deploy.md`
- [ ] 环境变量新增/删除 → `06`、项目 README
- [ ] 插件注册顺序变化 → `02-backend.md`、`07-conventions-and-pitfalls.md`
- [ ] 目录结构变化 → `01-architecture.md`、项目 README 的目录表
- [ ] 新增 GraphQL 查询/权限点 → `02` 或 `03`、`08-dev-checklist.md`
- [ ] 部署路径、域名、Nginx 变化 → `01`、`06`
- [ ] 新增项目 → `docs/README.md` 项目表 + `docs/projects/<name>/README.md`

---

## 8. 提交前检查（按仓库拆分）

### 8.1 确认改动范围

```powershell
git -C d:\zhao status --short -- docs
git -C d:\zhao\vendure status --short -- PROJECT_GUIDE.md
git -C d:\zhao\vshop status --short -- PROJECT_GUIDE.md
git -C d:\zhao\strapi status --short -- PROJECT_GUIDE.md
```

- [ ] `[阻断]` 只暂存本次文档相关文件，不把业务改动、临时脚本一起提交。
- [ ] `[阻断]` 分清仓库：`docs/` 属于 mono 仓库；三个 `PROJECT_GUIDE.md` 分别属于各自仓库。
- [ ] `[阻断]` 不对未确认的目录执行 `git add .`。

### 8.2 提交信息

- [ ] 使用 `docs:` 前缀，例如 `docs: 按项目重组文档结构`。
- [ ] 一次提交只表达一件事（重组 / 新增清单 / 内容修订分开）。
- [ ] 不擅自 push；推送前确认远端与分支。

### 8.3 链接自检

- [ ] 被移动文件的所有入链已更新。
- [ ] `docs/README.md` 的项目表与实际目录一致。
- [ ] 项目 `README.md` 的索引与实际文件一致。
- [ ] 仓库 `PROJECT_GUIDE.md` 的相对路径可解析。

---

## 9. Code Review 对照

- [ ] 文档位置是否符合第 1 节分类。
- [ ] 是否出现重复正文（应改为链接）。
- [ ] 是否混入另一个项目的内容。
- [ ] 命令是否可直接复制执行，路径是否存在。
- [ ] 是否包含敏感信息或生产数据。
- [ ] 新增文档是否登记到入口/索引。
- [ ] 文档中的“最后更新”或日期是否需要调整。

---

## 10. 定期维护

- [ ] 每月检查一次 `docs/projects/` 是否新增了未登记的项目目录。
- [ ] 每季度清理失效链接、过期命令、已下线功能说明。
- [ ] 项目停止维护时，在项目 `README.md` 顶部标注归档状态。
- [ ] 备份/临时目录（`_admin_assets_bak_*`、`_h5*`、`_tmp*` 等）不建文档、不纳入索引。

---

## 11. 结构变更标准流程

调整文档结构时按顺序执行：

1. 列出“旧路径 → 新路径”映射表。
2. 移动文件，保持目录内相对链接不变。
3. 全文检索旧路径，逐条更新入链。
4. 更新项目 `README.md` 索引。
5. 更新 `docs/README.md` 项目表。
6. 更新各仓库 `PROJECT_GUIDE.md`。
7. 按仓库分别 `git add` 指定文件并提交。
8. 提交后抽查 3 个入口链接是否可打开。

---

## 12. 常用命令

```powershell
# 查看已建立文档的项目
Get-ChildItem 'd:\zhao\docs\projects' -Directory | Select-Object -ExpandProperty Name

# 查看项目文档文件
Get-ChildItem 'd:\zhao\docs\projects\vendure' -File | Select-Object Name

# 查找旧路径/绝对链接残留
Get-ChildItem 'd:\zhao\docs' -Recurse -Filter *.md |
  Where-Object { $_.Name -ne 'documentation-checklist.md' } |
  Select-String -Pattern 'project-guide|\]\([A-Za-z]:\\'

# 分仓库查看待提交状态
git -C d:\zhao status --short -- docs
git -C d:\zhao\vendure status --short
git -C d:\zhao\vshop status --short
git -C d:\zhao\strapi status --short
```
