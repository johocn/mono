# 历史日志索引

> 来源：project_memory.md 2026-12-20 归档；新内容请写 docs/projects/<项目>/ 专题页，历史只追加本目录。

本目录按月归档落地记录（保留路径、命令、commit、根因、验证结论）。**新工作不要再往这里写**，写对应专题页；只有「历史事实」才追加。

| 月份 | 条目 | 一句话 | 链接 |
|---|---|---|---|
| 2026-12 | 订单取消 / 退款 / 支付回调 / 结算页 | 取消三处口径统一为「未取货可自助取消」；微信回调多渠道歧义按订单首渠道结算；结算页 try/finally + `resumePay()` | [2026-12.md](2026-12.md) |
| 2026-12 | 下单地址 / 坐标标点 / 骑手导航 | `campusSetDeliveryTarget` 落 `customFields.lat/lng`；未标点不阻断下单；骑手坐标兜底与复制地址降级；H5 地图 key | [2026-12.md](2026-12.md) |
| 2026-11 | h.joho.cn 站点根被覆盖 → SSO 登录卡死 | 根目录被误解包成 waimai H5 导致白屏，用 TAdmin 正常构建整体恢复 | [2026-11.md](2026-11.md) |
| 2026-11 | h.joho.cn 根目录防覆盖规则 | 该目录只托管 TAdmin，root:root + go-w + `.site-owner` + 标题自检 | [2026-11.md](2026-11.md) |
| 2026-11 | 站点部署入口收敛 | TAdmin / waimai 各只有一个 `deploy-h5.mjs`，双端身份校验 + 自动回滚 | [2026-11.md](2026-11.md) |
| 2026-11 | 项目文档体系定稿 | 文档唯一事实源 `d:\zhao\docs`，vendure/strapi 分 01–09 / 01–08 篇 | [2026-11.md](2026-11.md) |
| 2026-10 | game.joho.cn（odoo）部署拓扑 | 后端 `/opt/game-server`（systemd）、1Panel openresty、`.env.prod` 生效、禁开 `DB_SYNCHRONIZE` | [2026-10.md](2026-10.md) |
| 2026-10 | cheng 仓库「七进七出」调试 | eval 动态 import 必须用 `/@fs/` URL；H5 部署到 game.joho.cn `/qqc/` | [2026-10.md](2026-10.md) |
| 2026-10 | Strapi 营销 AB（zhao-studio/zhao-track） | v5 关联过滤用 `{campaign:{documentId}}`、create 只收数值 id；产品日志/归因闭环 | [2026-10.md](2026-10.md) |
| 2026-10 | TAdmin 与 Strapi 插件部署 | 后台独立于 Strapi admin，部署在 h.joho.cn 根；插件必须 build 才生效 | [2026-10.md](2026-10.md) |
| 2026-10 | waimai/vendure P2 收尾包 | 生产真实路径 `/www/apps/vendure`、骑手提现防重、钱包跨渠道汇总 | [2026-10.md](2026-10.md) |
| 2026-10 | 支付超时观测 + 券绑定上线 | payment-timeout 5 个 admin 接口 + web-admin 观测页 + 券绑定卡 | [2026-10.md](2026-10.md) |
| 2026-10 | 消消乐域名与持久化登录 | game.yourbao.cn 域名切换、refresh token 静默续期（0006 迁移） | [2026-10.md](2026-10.md) |
| 2026-10 | tetris 俄罗斯方块上线 | 前端 + TetrisModule + SSO 应用 game-tetris；Content-Type 兜底坑 | [2026-10.md](2026-10.md) |
| 2026-10 | 统一支付计划（预订/分期/租赁） | 23 任务、四包 e2e 全绿；TypeORM 日期列跨库写法铁律 | [2026-10.md](2026-10.md) |
| 2026-10 | tetris setScene 修复 | setScene 工厂化（先 destroy 再 construct），handler 生命周期反复出坑 | [2026-10.md](2026-10.md) |
| 2026-10 | 江湖文案源 Strapi 对接 | Strapi 5.47 生产建集合、U&P 权限 DB 直插、本地上传相对路径 | [2026-10.md](2026-10.md) |
| 2026-10 | tcm 医生工作台落地坑 | uni-app h5 自定义元素、App.vue 引 css 白屏、测试 ID 前缀 | [2026-10.md](2026-10.md) |
| 2026-10 | 消消乐首页改版部署 | 新 UI + xsource 全量入库；bundle 与 index.html 必须成对部署 | [2026-10.md](2026-10.md) |
| 2026-10 | nshop 本地生产构建验证方法论 | 同源反代 + 重写 Set-Cookie + 构建期不起服务 | [2026-10.md](2026-10.md) |
| 2026-10 | phone-auth-plugin 部署事实 | 生产未注册（缺 SMS key）；redis 可选；手机号登录暂缓 | [2026-10.md](2026-10.md) |
| 2026-10 | 服务器稳定性（2G OOM） | 系统级 OOM 循环，pm2 内存护栏 + `pm2 save` | [2026-10.md](2026-10.md) |
| 2026-10 | vshop H5 静态站部署配方 | build:h5 → tar → scp → 整段 base64 远端执行 → hash 校验 | [2026-10.md](2026-10.md) |
| 2026-10 | MeiliSearch 统一知识库 P1 | 密钥/版本锁/无 worker 的队列拓扑/软删过滤坑/错峰启动 | [2026-10.md](2026-10.md) |
| 2026-10 | MeiliSearch C 端搜索 UI P2 | SSR/CSR 双通道、C 端专用 key、`\|\|` 回退、unhead TDZ | [2026-10.md](2026-10.md) |
| 2026-10 | 微信购物助手 P0 | 公众号消息搜商品回卡片下单闭环；Date 列 `@Column({type: Date})` 铁律 | [2026-10.md](2026-10.md) |
| 2026-10 | kb-zh 内容域 0 文档修复 | 三层根因（内容源/CONTENT_MAP/i18n locale）+ 全量重建防残留 | [2026-10.md](2026-10.md) |
| 2026-10 | 错峰重启脚本化 + crash-loop 防护 | `safe-restart.sh` + settle 90s + pm2 `min_uptime` 防 ↺ | [2026-10.md](2026-10.md) |
| 2026-10 | 优惠券 scene 口径与到店券领取 | `couponCentre(scene)` ONLINE/IN_STORE/ALL；租户渠道 = 路径 `/t2` | [2026-10.md](2026-10.md) |
| 2026-10 | 券商城 FORBIDDEN 根因 + TabNav 大字版 | customer role 缺渠道关联导致全量 FORBIDDEN；六格 tab 横滚配方 | [2026-10.md](2026-10.md) |
| 2026-10 | 订单列表「取消单消失」修复 | 取消单行数量清零被 `totalQuantity>0` 过滤连坐 | [2026-10.md](2026-10.md) |
| 2026-10 | 行业分类刷数 + t1 券店付费券 | industryType 仅餐饮两渠道；付费券创建必须带渠道 token | [2026-10.md](2026-10.md) |
| 2026-10 | t1 券店售卖页转化升级 | 券卡/算账条/信任行；文案红线与缓存误判验收坑 | [2026-10.md](2026-10.md) |
| 2026-10 | t3 代买单 C/B 端全量交付 | bill-pay-plugin + nshop 五组件 + web-admin 域；父子路由与 SDL 注释坑 | [2026-10.md](2026-10.md) |
| 2026-10 | t3 代买单生产上线 | 渠道原地改造、dev-server dist 收口、symlink、bill_pay_config seed | [2026-10.md](2026-10.md) |
| 2026-10 | 附：长期规则沉淀原文 | 原记忆头部「硬性约束/工程惯例/经验教训」逐字备份 | [2026-10.md](2026-10.md) |
| 快照 | 收敛前原始记忆 | 2026-12-20 重写为「索引 + 铁律」前的逐字快照 | [\_archive/project_memory-2026-12-20.md](_archive/project_memory-2026-12-20.md) |
