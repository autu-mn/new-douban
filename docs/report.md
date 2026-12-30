# 项目完成报告：基于 PostgreSQL 的新豆瓣

仓库地址：https://github.com/autu-mn/new-douban

## 1. 项目目标

开发一个简化版的电影与图书评分社区：访客浏览和检索作品，注册用户打分、写短评、标记状态，并使用片单、点赞和关注。按作业要求，重点放在：

- PostgreSQL 数据库设计：拆表、主外键、约束、索引，以及平均分和评分人数的统计方法；
- 示例数据：从豆瓣公开页采集、清洗并全部导入数据库；
- 后端业务逻辑：注册登录、检索、评分短评、榜单和社区互动；
- 全程使用 AI 编程工具，并如实记录使用过程。

最终成果：

| 项目 | 数量 |
|------|------|
| 示例作品 | 电影 50 部、图书 50 本 |
| 来源短评 | 1,200 条，每部 12 条 |
| 本地图片 | 100 张 |
| 数据表 / 视图 | 20 / 6 |
| 接口 | 38 个 |
| 自动测试 | 45 个，全部通过 |
| 文档 | 见 README |

同名作品必须分开保存。搜索“活着”会同时得到张艺谋的电影和余华的小说，两条记录的署名、短评和评分互不影响。

## 2. 需求与功能

### 2.1 作业要求的功能

| 需求 | 实现 |
|------|------|
| 从豆瓣取得公开样本并入库 | 电影、图书均来自公开页，清洗后写入 PostgreSQL |
| 每条作品含名称、年代、导演或作者、标签、简介、初始评分和短评 | `work`、`work_credit`、`work_tag`、`review` |
| 注册、登录、退出 | 用户名唯一；密码存 Argon2id 哈希；会话存令牌摘要 |
| 查看个人记录 | 标记、评分、短评、清单分别查询 |
| 未登录也可浏览、搜索、按标签筛选、看详情 | 详情展示基本信息、标签、均分、评分人数和短评列表 |
| 标记想看 / 在看 / 看过 | `shelf_mark`，一人一作一条 |
| 打分 1 至 5，可改可删 | `rating` 联合主键，一人一作一票 |
| 发表、修改、删除自己的短评 | 仅作者可改删 |
| 高分榜、均分、评分人数、五档分布 | `rating_stats` 读取时计算，改分后立即更新 |
| 片单 / 书单 | 可创建、加入、移除、删除；可查看他人清单 |
| 短评点赞与取消 | 同一用户对同一短评只能点赞一次 |
| 关注、粉丝、动态 | 不能关注自己，不能重复关注 |

### 2.2 关键需求决策

| 问题 | 决定 | 理由 |
|------|------|------|
| 同名电影和图书如何区分 | 内部 `work.id`，外部用 `(kind, subject_id)` | 标题不能当主键 |
| 来源分和本站星级 | 分开保存 | 来源分是十分制快照，本站是 1 至 5 星 |
| 来源短评是否建成用户 | 不建 | 外部评论没有本站账号 |
| 均分是否写回作品表 | 不写回，读取时计算 | 避免改分后出现两份不一致的统计 |
| 演示数据放哪里 | 独立临时库 | 正式库保持导入后的空互动状态 |

## 3. 系统设计

```mermaid
flowchart LR
    Browser["浏览器：HTML + 原生 JS"] -->|"HTTP / JSON"| API
    subgraph backend ["FastAPI 后端"]
        API["accounts / catalog / records / community"] --> SQL["参数化 SQL"]
    end
    SQL --> PG[("PostgreSQL")]
```

- **技术栈**：Python 3.11 + FastAPI + psycopg2，PostgreSQL 14.24，Argon2id，前端为原生 HTML / JS / CSS。
- **请求**：每个请求独立连接和事务。登录后用 Bearer 令牌识别当前用户，不接受请求体里的用户 ID。
- **页面**：由同一服务提供，无需单独启动前端。

![首页](../private/site/首页.png)

## 4. PostgreSQL 设计

详见[数据库设计](database_design.md)，这里概括要点。

### 4.1 为什么这样拆表

作品和账号是两侧中心。电影和图书共用 `work`，片长和上映记录放在电影子表，页数、出版社、ISBN 放在图书子表。标签、署名、上映记录都是一对多或多对多，因此单独建表。

状态和评分的粒度都是“一人一作”，所以 `shelf_mark` 和 `rating` 使用 `(user_id, work_id)` 联合主键。短评的粒度是“一次发表”，同一用户可以对同一作品写多条，因此 `review` 使用独立主键。

完整 ER 图如下。实体框列出字段、类型和 PK/FK/UK。连线对应 24 条外键。`||` 表示恰好一个，`o|` 或 `|o` 表示至多一个，`o{` 表示零到多个。实线表示外键列参与子表主键，虚线表示不参与。

![20 张业务表与外键关系](../design/database-preview.png)

```mermaid
erDiagram
    direction LR

    film_fact {
        bigint work_id PK,FK "复合FK到work_reference"
        text kind "固定 movie"
        text imdb UK "tt编号"
        integer runtime_minutes "大于0"
        text_array versions "片长版本"
        text_array regions "制片地区"
        text_array languages "对白语言"
        text_array genres "来源类型"
        text_array aliases "别名"
    }

    film_release {
        bigint work_id PK,FK "CASCADE"
        smallint position PK "上映次序"
        date released_on "上映日期"
        text market "市场或电影节"
    }

    book_fact {
        bigint work_id PK,FK "复合FK到work_reference"
        text kind "固定 book"
        integer pages "大于0"
        text binding "装帧"
        numeric price_cny "人民币元"
        text price_raw "定价原文"
        text original_title "原作名"
        text imprint "出品方"
        text series "丛书"
        text biography "作者介绍"
        text contents "目录"
        text pages_source "页数补录出处"
        text price_source "价格补录出处"
    }

    detail_credit {
        bigint work_id PK,FK "复合FK到work_reference"
        text kind PK "与作品品类一致"
        text role PK "导演演员或作者译者等"
        smallint position PK "角色内次序"
        text display_name "公开姓名"
        text person_key "来源人物号可空"
    }

    work_reference {
        bigint work_id PK,FK "复合FK到work"
        text kind UK "与作品品类一致"
        text cover_url "外部原图地址"
        text data_url "公开资料出处"
        timestamptz retrieved_at "补采读取时间"
        numeric score "参考十分制"
        bigint votes "同批评价人数"
        numeric_array pct "五星到一星百分比"
        integer source_comments "来源短评总量可空"
    }

    cover_asset {
        bigint work_id PK,FK "CASCADE"
        text filename UK "本地文件名"
        text content_sha256 "内容摘要"
        integer width_px "像素宽"
        integer height_px "像素高"
        text provider "图片目录"
        text source_url "原图出处"
        text page_url "目录条目页"
        text matched_by "版本核对依据"
        timestamptz observed_at "获取时间"
    }

    work {
        bigint id PK "uq_id_kind 第1列"
        text kind UK "uq_kind_subject 第1列"
        text subject_id UK "uq_kind_subject 第2列"
        text title "允许同名"
        smallint release_year "发行年"
        smallint release_month "未知可空"
        smallint release_day "未知可空"
        text publisher "仅图书"
        text isbn13 "仅图书"
        text synopsis "简介"
        numeric source_score "初采十分制"
        bigint source_votes "初采评价人数"
        text source_url "由品类和编号生成"
        timestamptz observed_at "首次读取时间"
        text source_mode "public_page 或 archive"
        timestamptz comments_observed_at "首批短评读取时间"
        text archive_metadata_url "归档元数据地址可空"
        text archive_comments_url "归档短评地址可空"
    }

    work_credit {
        bigint work_id PK,FK "CASCADE"
        smallint position PK "署名次序"
        text display_name "导演或作者栏"
    }

    tag {
        bigint id PK
        text name UK "唯一标签名"
    }

    work_tag {
        bigint work_id PK,FK "CASCADE"
        bigint tag_id PK,FK "RESTRICT"
        text origin "genre tag_page curated"
    }

    account {
        bigint id PK
        text username UK "唯一登录名"
        text password_hash "Argon2散列"
        text nickname "公开昵称"
        timestamptz created_at "注册时间"
    }

    auth_session {
        bytea token_digest PK "32字节摘要"
        bigint user_id FK "CASCADE"
        timestamptz created_at "签发时间"
        timestamptz expires_at "晚于签发时间"
    }

    shelf_mark {
        bigint user_id PK,FK
        bigint work_id PK,FK
        text state "wish doing done"
        timestamptz updated_at "最后标记时间"
    }

    rating {
        bigint user_id PK,FK
        bigint work_id PK,FK
        star_value stars "1至5整数"
        timestamptz created_at "首次评分时间"
        timestamptz updated_at "最后改分时间"
    }

    review {
        bigint id PK
        bigint work_id FK,UK "uq_work_source 第1列"
        bigint author_id FK "站内作者可空"
        text source_key UK "原短评编号可空"
        star_value source_stars "来源星级可空"
        text body "短评正文"
        timestamptz created_at "发表或导入时间"
        timestamptz updated_at "更新时间"
    }

    review_source_detail {
        bigint work_id PK,FK "复合FK到review"
        text source_key PK,FK "原短评编号"
        text public_name "公开署名"
        integer useful_count "采集时有用数"
        timestamptz source_time "来源发表时间"
        timestamptz observed_at "补采读取时间"
        text source_url "短评页出处"
    }

    review_like {
        bigint review_id PK,FK "CASCADE"
        bigint user_id PK,FK "触发器禁止自赞"
    }

    follow {
        bigint follower_id PK,FK "关注者"
        bigint followed_id PK,FK "被关注者"
        timestamptz created_at "建立关系时间"
    }

    collection {
        bigint id PK
        bigint owner_id FK "所有者"
        text kind "movie 或 book"
        text name "清单名"
        text description "清单简介"
        timestamptz created_at "创建时间"
    }

    collection_item {
        bigint collection_id PK,FK "CASCADE"
        bigint work_id PK,FK
        text note "推荐语"
        timestamptz added_at "入单时间"
    }

    work ||--o| work_reference : "1:0..1 详情快照"
    work_reference ||--o| film_fact : "0..1:1 电影资料"
    work_reference ||--o| book_fact : "0..1:1 图书版本"
    film_fact ||--o{ film_release : "1:N 上映记录"
    work_reference ||--o{ detail_credit : "1:N 分角色署名"
    work ||--o| cover_asset : "1:0..1 本地图片"
    work ||--o{ work_credit : "1:N 首批署名"
    work ||--o{ work_tag : "1:N 作品标签"
    tag ||--o{ work_tag : "1:N 标签作品"

    work ||--o{ shelf_mark : "1:N 被标记"
    work ||--o{ rating : "1:N 被评分"
    work ||--o{ review : "1:N 被短评"
    work ||--o{ collection_item : "1:N 被清单收录"

    account ||--o{ auth_session : "1:N 登录会话"
    account ||--o{ shelf_mark : "1:N 标记作品"
    account ||--o{ rating : "1:N 站内评分"
    account |o--o{ review : "0..1:N 站内作者"
    account ||--o{ review_like : "1:N 点赞"
    account ||--o{ follow : "1:N 关注他人"
    account ||--o{ follow : "1:N 被他人关注"
    account ||--o{ collection : "1:N 创建清单"

    review ||--o| review_source_detail : "1:0..1 来源证据"
    review ||--o{ review_like : "1:N 短评获赞"
    collection ||--o{ collection_item : "1:N 清单条目"
```

| 表 | 存什么 | 设计要点 |
|------|--------|---------|
| `account` | 账号 | 用户名唯一；只存密码哈希 |
| `work` | 作品条目 | `(kind, subject_id)` 唯一；允许同名 |
| `rating` | 本站投票 | 一人一作一票，分值 1 至 5 |
| `review` | 短评 | 站内作者与来源编号互斥 |
| `review_like` | 本站点赞 | 联合主键防止重复点赞 |
| `follow` | 关注 | 有方向，禁止关注自己 |
| `collection` / `collection_item` | 片单书单 | 推荐语属于清单与作品的组合 |

当前结构共 20 张表、125 个字段、20 个主键、24 条外键、8 个附加唯一约束、66 个表级 CHECK、9 个触发器和 11 个显式索引。

### 4.2 约束

| 规则 | 数据库做法 |
|------|-----------|
| 用户名唯一 | `account.username` 唯一 |
| 同一用户对同一作品只能打一次分 | `rating(user_id, work_id)` 主键 |
| 评分只能是 1 至 5 的整数 | `star_value` 域 |
| 同一用户对同一短评只能点赞一次 | `review_like(review_id, user_id)` 主键 |
| 不能给自己的短评点赞 | 触发器核对短评作者 |
| 不能重复关注，也不能关注自己 | `follow` 联合主键，并检查两人不是同一账号 |
| 片单只收电影，书单只收图书 | 写入清单项时由触发器核对品类 |

### 4.3 平均分和评分人数怎样统计

如果把评分、标签和短评直接连在一起再计数，人数会被放大。电影《活着》有 3 个标签、12 条来源短评；两位用户各投一票后，直接连接会得到 72 行。正确人数仍是 2。

```sql
SELECT w.id,
       count(r.stars) AS voters,
       avg(r.stars) AS mean_stars,
       count(*) FILTER (WHERE r.stars = 1) AS star1,
       count(*) FILTER (WHERE r.stars = 2) AS star2,
       count(*) FILTER (WHERE r.stars = 3) AS star3,
       count(*) FILTER (WHERE r.stars = 4) AS star4,
       count(*) FILTER (WHERE r.stars = 5) AS star5
FROM work w
LEFT JOIN rating r ON r.work_id = w.id
GROUP BY w.id;
```

零票作品保留在结果中，人数为 0，均分为空。新增、修改或删除评分后，下一次查询直接得到新结果。高分榜先按品类和最低票数过滤，再按未舍入均分和人数计算名次；同分同票并列。

### 4.4 索引

按访问方向建立索引：作品标题、按标签反查作品、按作品统计评分、按用户读取评分和短评、按被关注者查粉丝、按所有者列清单。点赞表主键已经以短评编号开头，因此不再重复建立同前缀单列索引。

## 5. 示例数据

电影和图书都从豆瓣公开页采集，入库标记为 `public_page`。详见[数据来源](data_sources.md)。

| 项目 | 电影 | 图书 |
|------|-----:|-----:|
| 入选作品 | 50 | 50 |
| 候选短评 | 1,000 | 999 |
| 最终短评 | 600 | 600 |

1,999 条候选短评中，249 条未能核对称谓，52 条缺星，1 条昵称无效，19 条长度不符，4 条含联系方式或截断标记，474 条超过每部 12 条的配额。初次导入不创建本站账号、评分或点赞。

## 6. 核心 API

完整列表见[API 说明](api.md)。

| 功能 | 主要接口 |
|------|---------|
| 注册、登录、退出 | `POST /api/v1/auth/register`、`/login`、`/logout` |
| 检索与详情 | `GET /api/v1/works`、`GET /api/v1/works/{work_id}` |
| 评分 | `POST/PATCH/DELETE /api/v1/works/{work_id}/rating` |
| 短评 | `POST /api/v1/works/{work_id}/reviews` |
| 榜单 | `GET /api/v1/rankings` |
| 清单、点赞、关注、动态 | `/lists`、`/reviews/{id}/like`、`/users/{id}/follow`、`/me/feed` |

已登录用户向 `/api/v1/works/1/rating` 提交 `{"stars":5}`，首次写入返回 201。再次提交返回 409。未登录写入返回 401，非法分值返回 422。

## 7. AI 使用过程

### 7.1 工具与工作方式

- **工具**：OpenAI Codex，以及后期的 Cursor。
- **工作方式**：按阶段推进。先确定样本和表结构，再实现接口、页面和测试。每轮提示词、结果和修改记录在[AI 使用日志](AI使用日志.md)中。

### 7.2 AI 帮了什么

- 按作业要求整理采集、建库、接口、页面和测试步骤；
- 把表结构写成可执行 SQL，并实现后端、前端和自动化测试；
- 用系统目录核对表和约束，用非法输入和并发写入检查拒绝路径；
- 整理运行说明、测试记录和本报告初稿。

### 7.3 AI 做错了什么

| 问题 | 怎么发现的 | 怎么处理的 |
|------|-----------|-----------|
| 早期样本字段不全，短评缺少昵称、时间和有用数 | 打开详情页核对 | 补采详情和短评署名 |
| 收入未标星和带注销标记的评论 | 清点清洗结果 | 重新筛选带星且可核对的短评 |
| 数值类型把 3.5 星存成 4 星 | 约束测试 | 改用 numeric 域，先保留原值再检查 |
| 清单项多出冗余品类列 | 对照表结构 | 删除该列，改由触发器核对品类 |
| 演示页提供快捷登录 | 按正常登录流程验收 | 改为普通登录表单 |
| 电影批次一度使用历史归档 | 对照来源说明和入库结果 | 按公开页重采并重新入库 |
| 13 部电影简介被收成折叠文本 | 对照公开页完整介绍 | 按公开页补全并同步入库 |

### 7.4 自己改了什么、决定了什么

- 选择同时做电影和图书，要求先看真实样本再定表结构；
- 作品身份用内部编号加 `(品类, 来源编号)`，不用标题；
- 评分、状态、短评分开保存；来源分和本站星级分开；
- 均分和人数由评分表现算，不写回作品表；
- 答辩用的模拟数据放在独立演示库。

## 8. 测试结果

详见[测试用例](test_cases.md)，运行输出见 [evidence.txt](evidence.txt)。

- **自动测试**：45 个全部通过。
- **覆盖范围**：作业要求的七类，即数据导入与查询、注册登录、搜索与标签筛选、评分与短评、数据库约束、评分统计、社区互动。
- **几项关键结果**：
  - 搜索“活着”得到电影和图书两条；
  - 重复打分、重复点赞、重复关注、关注自己、0 星和 6 星在数据库层被拒绝；
  - 电影《活着》在 2 票、3 个标签、12 条短评时，直接连接得到 72 行，接口仍返回 2 人；
  - 浏览器联调覆盖 38 个接口操作，清单双窗口冲突时整批回滚。

| 页面 | 截图 |
|------|------|
| 同名检索 | ![同名检索](../private/site/同名检索.png) |
| 电影详情 | ![电影详情](../private/site/电影详情.png) |
| 高分榜 | ![高分榜](../private/site/高分榜.png) |

## 9. 遇到的问题及解决方法

| 问题 | 解决 |
|------|------|
| 同名电影和图书会被标题混在一起 | 用内部 ID 和 `(kind, subject_id)` 区分作品 |
| 多表连接会把评分人数算大 | 先按作品汇总评分，再与标签、短评组合 |
| 小数和超精度数值会被类型提前改写 | 使用未限定小数位的 numeric，再检查范围和精度 |
| 短评旁边的星级不会跟着改分变化 | 评论列表按作者和作品读取当前票 |
| 两个窗口同时改同一清单会写出半批数据 | 锁定清单行，冲突则整笔回滚 |
| 电影公开页简介曾被折叠 | 按公开页完整剧情介绍补全 |
| 演示数据不能写进正式库 | 模拟账号只存在于演示用临时库 |
