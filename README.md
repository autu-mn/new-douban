# 基于 PostgreSQL 的新豆瓣

基于 **PostgreSQL 14.24 + FastAPI（参数化 SQL）+ 原生 HTML/CSS/JS 前端** 构建的简化版电影与图书评分社区。访客可以浏览、搜索和按标签筛选作品；登录用户可以标记状态、打分、写短评、管理片单或书单、给他人短评点赞，并关注其他用户、查看动态。全部业务数据存储在 PostgreSQL 的 20 张规范化表中，来源参考分、来源短评与本站用户互动分开保存。

### 交付内容快速导航

| 交付项 | 仓库位置 | 内容说明 |
| :--- | :--- | :--- |
| **后端与前端代码** | [backend/](backend/)、[frontend/](frontend/) | FastAPI 参数化 SQL 后端（4 组业务路由）及零构建静态前端。页面与接口由同一服务提供 |
| **采集、清洗与导入脚本** | [scripts/](scripts/) | 公开页采集、清洗、详情补采、图片入库、持久库初始化和 API 角色授权 |
| **建表脚本与示例数据** | [schema.sql](schema.sql)、[private/clean/](private/clean/)、[private/artwork/](private/artwork/) | 20 张表、24 条外键、6 个普通视图、9 个触发器、11 条显式索引，以及电影 50 部、图书 50 本、来源短评 1,200 条、本地封面 100 张 |
| **本地运行说明** | [requirements.txt](requirements.txt)、本文第三节 | Python 依赖，以及从空库导入到启动持久站、演示站的完整步骤 |
| **数据库设计文档** | [docs/database_design.md](docs/database_design.md) | 需求与拆表取舍、20 表 Mermaid ER 图、125 字段数据字典、约束、统计方法和 11 条索引 |
| **测试用例与验证脚本** | [docs/test_cases.md](docs/test_cases.md)、[tests/](tests/)、[pilot/](pilot/)、[demo/](demo/) | 七类用例报告、45 项 pytest、底层约束与并发脚本、浏览器自动化验收 |
| **AI 使用日志** | [docs/AI使用日志.md](docs/AI使用日志.md) | 各轮提示词、结果与修改 |

---

## 一、目录结构

```text
PR2/
├── backend/                         # FastAPI 后端与参数化 SQL 访问层
│   ├── site.py                      # 托管前端、关系图，限制本机 Host
│   ├── main.py                      # 应用入口、路由注册、校验错误与 PostgreSQL 异常映射
│   ├── core.py                      # 每请求连接与事务、登录依赖、属主检查、分页
│   ├── accounts.py                  # 注册、登录、退出、个人资料；Argon2id 与会话摘要
│   ├── catalog.py                   # 检索、标签、详情、封面、短评列表、相似作品、高分榜
│   ├── records.py                   # 标记、评分、短评改删、个人记录
│   ├── community.py                 # 片单书单、点赞、关注、粉丝、动态
│   └── output.py                    # 响应模型与 OpenAPI 字段白名单
├── frontend/                        # 零打包静态前端，由 FastAPI 直接托管
│   ├── index.html                   # 单页入口
│   ├── app.js                       # 路由、会话、页面装配
│   ├── catalog.js                   # 首页、检索、榜单
│   ├── detail.js                    # 作品详情、标记、评分、短评
│   ├── community.js                 # 清单、关注、动态
│   ├── ui.js                        # 请求、转义、对话框
│   ├── sources.js                   # 封面来源展示
│   ├── site.css / details.css / mobile.css
│   └── logo.svg / hills.svg
├── schema.sql                       # 20 张表、6 个视图、9 个触发器、11 条显式索引
├── scripts/
│   ├── collect_books.py             # 图书公开页采集
│   ├── collect_movies_public.py     # 电影公开页采集，优先读取展开后的完整简介
│   ├── collect_movies.py            # 历史电影采集入口，当前交付批次不走这条路径
│   ├── collect_extras.py            # 图书版次等补充字段
│   ├── review_sources.py            # 短评公开署名、时间和有用数核验
│   ├── refresh_reviews.py           # 短评候选刷新
│   ├── cover_sources.py             # 封面来源核对
│   ├── prepare.py                   # 清洗、去重、ISBN 与短评规则
│   ├── import_batch.py              # 空库建表并导入基础样本；--check 只核验
│   ├── enrich.py                    # 导入详情快照、电影/图书子表和分角色署名
│   ├── import_media.py              # 导入来源短评明细和本地封面
│   ├── local_pg.py                  # 创建并管理本项目专用 PostgreSQL 集群
│   ├── setup_api.py                 # 创建受限 API 角色并写入本机连接配置
│   ├── migrate_api.py / migrate_v5.py
│   └── catalog_docs.py              # 从系统目录生成关系图
├── private/clean/
│   ├── works.json                   # 100 部作品、署名、标签和入选短评
│   ├── details.json                 # 补采详情快照
│   ├── quality.json                 # 批次统计与未入选原因
│   └── attribution/                 # 每作一份短评署名核对文件
├── private/artwork/                 # 100 张本地封面及对应元数据
├── private/site/                    # 页面截图
├── design/
│   ├── api_permissions.sql          # API 角色的表、列权限与短评行级策略
│   ├── cover_sources.json           # 封面来源清单
│   ├── database.html                # 可离线打开的关系图
│   └── database-preview.png
├── demo/
│   ├── site_run.py                  # 启动独立演示库，默认 8018 端口
│   ├── instance.py                  # 写入 8 个模拟账号和 502 张票
│   ├── verify_rankings.sql          # 从投票表重算榜单
│   ├── check_site.py                # 演示站浏览器验收
│   └── check_clean_site.py          # 空站首末票与双窗口回滚
├── tests/
│   ├── conftest.py                  # 会话级临时 PostgreSQL 集群
│   ├── test_accounts.py             # 导入、健康检查、登录退出
│   ├── test_catalog.py              # 同名检索、标签、ISBN
│   ├── test_records.py              # 标记、评分、短评、统计
│   ├── test_community.py            # 清单原子性、点赞、关注
│   ├── test_contract.py             # 38 个接口契约与并列排名
│   ├── test_audit.py                # 密码原值、约束拒绝路径
│   ├── test_details.py / test_media.py
│   ├── test_public_snapshot.py      # 公开页批次核对
│   ├── test_rated_batch.py          # 空榜到撤票
│   ├── test_review_ratings.py       # 短评旁的当前星级
│   └── test_final_audit.py          # 署名与最终批次
├── pilot/
│   ├── verify_pg.py                 # 一次性集群
│   ├── audit_pg.py                  # 约束、并发、执行计划
│   ├── audit_final.py               # 最终批次验收
│   ├── check.py / movie_sample.py
│   ├── observations.json            # 早期字段观察记录
│   └── requirements.txt             # 采集用的 beautifulsoup4、requests
├── docs/
│   ├── report.md                    # 项目完成报告
│   ├── database_design.md
│   ├── data_sources.md
│   ├── api.md
│   ├── openapi.json
│   ├── test_cases.md
│   ├── evidence.txt
│   └── AI使用日志.md
├── 启动全站演示.cmd
├── requirements.txt
└── README.md
```

---

## 二、核心设计与工程实现说明

### 1. PostgreSQL 数据库建模要点（20 张表）

- **同名作品分开保存。** 电影和图书共用 `work`，外部身份是 `(kind, subject_id)`，库内引用 `work.id`。搜索“活着”会同时得到张艺谋的电影和余华的小说，两条记录的署名、短评和评分互不影响。片长、上映记录放在 `film_fact`、`film_release`，页数、出版社、ISBN 放在 `book_fact`。子表用复合外键 `(work_id, kind)` 阻止跨品类错配。
- **来源数据与本站互动分开。** `work.source_score`、`source_votes` 保存初采参考分；`work_reference` 另存同一次补采的分数、人数和五星百分比。来源短评写入 `review`，`author_id` 为空、`source_key` 有值。本站评分在 `rating`，本站短评 `author_id` 有值。删除评分不删短评，删除短评级联清理点赞。
- **统计字段不写回作品表。** 均分、人数、五档分布由 `rating_stats` 读取时计算。`sample_overview` 先按作品汇总，再拼接署名、标签和来源短评，避免多表连接把票数放大。榜单按未舍入均分和人数排序，展示时再保留小数。
- **会话、触发器与行级策略。** `auth_session` 只存令牌的 SHA-256 摘要，退出登录删除对应行。9 个触发器分别锁定作品、清单、短评、评分的身份字段，检查清单品类，禁止自赞，并维护更新时间。短评的新增、修改、删除还受行级策略约束：`author_id` 必须等于当前事务中的 `pr2.actor_id`，且不能改来源短评。

### 2. 数据库连接方式与并发写入

- **每请求新建连接。** [backend/core.py](backend/core.py) 使用 psycopg2。每个 HTTP 请求打开一次连接，在请求结束时提交或回滚后关闭。GET 使用只读的 `REPEATABLE READ`，保证详情页头部和分页列表看到同一快照。每个请求设置 `search_path` 和 8 秒语句超时。
- **属主检查与整批回滚。** 修改或删除短评、改清单时，先核对所有者。清单写入前对清单行执行 `SELECT ... FOR UPDATE`。批量入单在同一事务中插入，任一项跨品类、重复或不存在时整批回滚，接口返回 422、409 或 404。
- **接口角色权限最小化。** 持久库由 `pr2_owner` 建表维护，请求使用 `pr2_api`。该角色只获得业务所需的表和列权限，见 [design/api_permissions.sql](design/api_permissions.sql)。

### 3. 密码与登录规则

- 密码用 Argon2id 存储。注册要求用户名 1～40 字符、密码 8～128 字符、昵称 1～60 字符。
- 用户名、昵称等文字去除首尾空白；**密码按原值核验，不做 `strip()`**。
- 用户不存在与密码错误返回同一句“用户名或密码错误”，并对缺失账号走一次假哈希比较。
- 登录成功后签发 24 小时 Bearer 令牌。服务端从会话确定当前用户，不接受请求体里的用户 ID。退出只删除当前令牌，其他未过期会话仍然有效。

### 4. 数据采集与清洗

- 当前交付批次 `rated-named-v1` 的 100 部作品均来自豆瓣公开页，来源模式为 `public_page`。电影由 [scripts/collect_movies_public.py](scripts/collect_movies_public.py) 读取条目页和独立短评页；简介优先取 `#link-report-intra .all.hidden` 等展开节点，避免只收到折叠后的 `...` 摘要。
- [scripts/prepare.py](scripts/prepare.py) 清除控制字符，校验 ISBN、分数和人数，过滤缺星、过短、含联系方式或注销标记的短评。每部保留 12 条带星且可核对署名的来源短评。
- 初次导入不创建本站账号、评分或点赞。持久库导入后高分榜为空；演示账号只由 [demo/instance.py](demo/instance.py) 写入独立临时库。

---

## 三、本地配置、建库、导数据与启动步骤

<a id="install"></a>

### 1. 环境准备

| 软件 | 版本 | 说明 |
|------|------|------|
| Python | 3.11 或以上 | 开发时使用 3.11.9 |
| PostgreSQL | 14 或以上 | 开发时使用 14.24。需要服务端工具 `initdb`、`pg_ctl`，只有图形客户端不够 |

以下命令均在 Windows PowerShell 中执行，并在包含本文件和 `schema.sql` 的目录运行。

```powershell
$env:Path = "C:\Program Files\PostgreSQL\14\bin;" + $env:Path
pg_ctl --version
initdb --version

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

若终端不允许激活脚本，后续命令里的 `python` 都换成 `.\.venv\Scripts\python.exe`。本项目会自行创建专用集群，不需要先连本机默认的 5432 实例。

### 2. 建库、建表并导入 100 部示例数据

```powershell
python -B -X utf8 scripts/local_pg.py init
python -B -X utf8 scripts/import_batch.py
python -B -X utf8 scripts/import_batch.py --check
python -B -X utf8 scripts/enrich.py --apply
python -B -X utf8 scripts/import_media.py
python -B -X utf8 scripts/setup_api.py
```

上述命令按顺序完成：

1. `local_pg.py init` 在 `private/postgres/` 初始化专用集群和数据库 `pr2_douban`。该目录含本机凭据，不要提交。
2. `import_batch.py` 在空库执行 [schema.sql](schema.sql)，导入 100 部作品、署名、标签和 1,200 条来源短评。再次运行或加 `--check` 时只核验，应看到 `verify_only`。
3. `enrich.py --apply` 写入详情快照、电影/图书子表和分角色署名。
4. `import_media.py` 写入来源短评明细和 100 张本地封面。
5. `setup_api.py` 创建 `pr2_api` 角色，并把连接信息写到 `private/postgres/api.json`。

导入完成后，作品数为 100，搜索“活着”得到 2 条，本站票数为 0，高分榜为空。自己注册并打出第一张票后，榜单才会出现记录。

### 3. 启动持久站

```powershell
python -B -X utf8 -m uvicorn backend.site:app --host 127.0.0.1 --port 8000
```

- 网页：<http://127.0.0.1:8000/>
- 健康检查：<http://127.0.0.1:8000/api/v1/health>
- 关系图：<http://127.0.0.1:8000/relations>
- OpenAPI 契约：<http://127.0.0.1:8000/openapi.json>
- 接口说明：[docs/api.md](docs/api.md)

持久库没有预置账号。打开登录框后自行注册即可体验标记、打分、短评、清单、点赞和关注。

### 4. 启动演示站并使用林溪账号

另开一个终端：

```powershell
python -B -X utf8 demo/site_run.py
```

也可以双击 [启动全站演示.cmd](启动全站演示.cmd)。等待启动完成后访问 <http://127.0.0.1:8018/>。演示库会写入 8 个模拟账号和 502 张票，退出进程后本次数据清除。

公开试用账号只有林溪这一组，另外七个模拟账号使用随机密码，页面上不能直接登录：

| 项目 | 值 |
|------|------|
| 昵称 | 林溪 |
| 用户名 | `demo0` |
| 密码 | `Linxi2026!` |
| 使用范围 | 仅本次 8018 演示库 |

用林溪登录后可以核对这些初始状态：

- 「我的」里有 3 条标记：电影《活着》为看过，图书《红楼梦》为在读，图书《三体》为想读；
- 名下有片单「银幕上的人生」和书单「从小说读起」；
- 已关注「孟夏」，可打开动态查看对方的评分和短评；
- 林溪本人初始没有投票、没有站内短评，适合继续测打分、改分、撤票、写短评、点赞他人短评、改自己的清单。

一组可直接做的页面检查：

1. 打开 <http://127.0.0.1:8018/>，用空白登录表单输入 `demo0` / `Linxi2026!`，确认页头显示「林溪」。
2. 搜索「活着」，确认同时出现电影和图书两条。
3. 打开《肖申克的救赎》，记下当前人数和均分；打五星后人数加 1，改成一星后人数不变、均分下降，撤销后回到原值。参考分保持 9.7。
4. 给他人短评点赞，确认本人短评没有自赞入口。
5. 在自己的片单里加入一部图书，应被拒绝，清单内容保持原样。

8000 端口的持久库请自行注册。演示口令只用于 8018 演示库。

---

## 四、测试与可复跑验收指南

### 1. 运行 pytest（共 45 项，会话级临时集群）

测试自行创建临时 PostgreSQL 集群，不会改写正在运行的项目库。

```powershell
python -B -X utf8 -m pytest tests -q -p no:cacheprovider --tb=short
```

[tests/conftest.py](tests/conftest.py) 在会话开始时启动一次性集群，导入当前样本，请求使用 `pr2_api`。各用例之间的账号和互动会被清理。当前结果：45 个测试全部通过。

### 2. 运行底层约束与最终批次验收

```powershell
python -B -X utf8 pilot/audit_pg.py
python -B -X utf8 pilot/audit_final.py
```

- `audit_pg.py` 在隔离实例上检查约束、并发写入和执行计划，输出 PASS 行。
- `audit_final.py` 用实际 100 部作品检查最终批次，并拒绝缺项和异常写入。

### 3. 运行浏览器自动化验收

浏览器验收需要 Playwright 和 Chromium：

```powershell
python -m pip install playwright==1.65.3
python -m playwright install chromium
python -B -X utf8 demo/check_site.py
python -B -X utf8 demo/check_clean_site.py
```

- `check_site.py` 启动独立演示库，用林溪登录，覆盖 38 个 API 操作和主要页面路径，截图写到 `private/site/`。
- `check_clean_site.py` 在空站注册用户，检查第一张票上榜、最后一张票撤下，以及两个窗口同时改同一清单时整批回滚。

详细步骤、输入和预期见 [docs/test_cases.md](docs/test_cases.md)，运行输出见 [docs/evidence.txt](docs/evidence.txt)。

---

## 五、文档

| 文档 | 内容 |
|------|------|
| [项目完成报告](docs/report.md) | 目标、需求、系统设计、数据库设计、测试结果、问题与 AI 使用 |
| [数据库设计](docs/database_design.md) | 表、字段、约束、索引、统计方法和设计理由 |
| [数据来源](docs/data_sources.md) | 公开页采集、清洗规则和入库核对 |
| [API 说明](docs/api.md) | 全部 38 个接口、鉴权、状态码和请求示例 |
| [测试用例](docs/test_cases.md) | 七类用例、步骤、输入、预期和实际结果 |
| [AI 使用日志](docs/AI使用日志.md) | 每次使用 AI 的提示词、结果与修改 |
