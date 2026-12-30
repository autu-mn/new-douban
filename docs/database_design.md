# 新豆瓣数据库设计说明书

**设计基线**　PostgreSQL 14.24 · [建表脚本](../schema.sql) · [运行角色及行级策略](../design/api_permissions.sql) · [交互式 ER 图](../design/database.html)

本系统处理两种独立变化。外部条目会补充新资料、变更参考分，本站读者会改分、撤票和删除评论。前者需要保留来源，后者需要事务内的一致性。两者在作品详情页相遇，分数、人数和时间各有自己的含义。

[一、需求与业务规则](#needs)　[二、完整 ER 图](#er)　[三、20 表逐字段说明](#dictionary)　[四、约束与事务](#integrity)　[五、统计与榜单](#stats)　[六、索引与执行计划](#index)　[七、入库与复核](#audit)

<a id="needs"></a>

## 一、需求与业务规则

本批 100 条作品均为 public_page。结构中保留 archive 兼容分支，两列归档地址本批均为 NULL。电影条目与补充详情同次读取，图书两次观测分别存放。

### 1.1 从两个真实条目确定作品身份

| 样本 | 来源标识 | 发行年 | 首批署名 | 专属信息 |
|---|---|---:|---|---|
| 电影《活着》 | `movie / 1292365` | 1994 | 张艺谋 | 导演、演员、片长、上映记录 |
| 小说《活着》 | `book / 4913064` | 2012 | 余华 | 版本、出版社、ISBN、页数 |

标题同时命中两个条目。将标题作为主键会丢失其中一条，按标题关联短评又会把电影评价带进图书。项目用 `(kind, subject_id)` 识别外部条目，为每条作品分配内部 `work.id`。不同库导入顺序可能不同，跨库核对优先用前者，数据库内的评分、标签和清单统一引用后者。

同一书名的不同版本也可以有不同来源编号。当前采样程序为了样本覆盖面在同一品类内去重标题，这只是本批抽样条件，数据库没有把标题或 ISBN 设成唯一键。

### 1.2 需求怎样落实到关系

| 操作 | 一条记录描述的事实 | 约束或查询 | 可验证的行为 |
|---|---|---|---|
| 注册和退出 | 一个账号可签发多个独立会话 | 登录名唯一，令牌摘要为会话主键 | 退出一端不会撤销另一端 |
| 作品检索 | 一部作品可有多个标签，一个标签可属于多部作品 | 标签名唯一，关联表联合主键 | 传两次“剧情”仍只算一个条件 |
| 补录详情 | 一个条目最多一个补采快照，品类确定专属子表 | 复合外键和子表固定生成列 | 图书不能挂接电影片长 |
| 标记和打分 | 用户和作品共同决定当前状态、当前分数 | 两个表各以用户和作品为主键 | 撤票后仍可保留“看过” |
| 写评、改评 | 一条短评有独立身份，作者可以对同一作品多次发表 | 短评主键、来源互斥、行级安全策略 | 评论可独立改删，改分不会生成新评论 |
| 点赞 | 用户对某条短评作一次“有用”标记 | 联合主键阻止重复，触发器核验作者 | 本人不可自赞，删除评论清理关联赞 |
| 组织清单 | 同一作品在不同清单可以有不同推荐语 | 推荐语属于清单项，触发器检查类别 | 添加异类作品时整批回滚 |
| 关注与动态 | A 关注 B 和 B 关注 A 是两条不同的边 | 有向复合主键、禁止自环、动态视图 | 双方可互关，取消一个方向不会撤销另一个方向 |
| 统计与榜单 | 一张票对一部作品贡献一个星级 | 普通视图按作品汇总，窗口函数排位 | 改分人数不变，撤掉最后一票后退出榜单 |

### 1.3 拆表和冗余的取舍

1. **共享作品主键。** 如果电影、图书各有一套独立主表，评分和清单项就需要两条可空外键或一个数据库无法直接引用的多态 ID。共享 `work` 后，外键只有一个目标。片长和页数放在各自子表，避免在每行反复判断哪些字段不适用。
2. **保留初采与补采的边界。** `work.source_score`、`source_votes` 对应最初读入的样本。`work_reference` 另存同一次补采的分数、人数和五星百分比。不同批次观测值允许不同。如果把最新分数写回初采行、沿用旧人数，就会拼出一个从未观测到的组合。
3. **把重复组拆成关系。** 一部电影可以有多位演员、多次上映。若混在一张表，新增一次上映就要复制演员名单。`detail_credit` 与 `film_release` 分别保存顺序，读取时独立聚合。标签需要反查、筛选和去重，因此使用关联表。
4. **标记、评分与短评各自独立。** 状态和评分的粒度都是“一人一作”，短评的粒度是“一次发表”。共用一行会限制评论次数，也难以表达只看过但没有打分、先写评再改分等状态。评论列表按作者和作品左连接当前评分，保留未打分的评论。
5. **保留有明确用途的冗余。** `collection_item` 的类型可由清单确定，表中不重复保存。`detail_credit.kind` 则依赖主键的一部分 `work_id`，保留它可用复合外键和本行角色检查拒绝错配。语言、别名等有序展示值用数组，当前不独立管理这些词条。若新增地区统计，应先拆维表及关联表。不能据此宣称所有关系都满足第三范式。

<a id="er"></a>

## 二、完整 ER 图与关系基数

图中每个实体框列出该表字段、类型和 PK/FK/UK。连线对应 **24 条实际外键**。`||` 表示恰好一个，`o|` 或 `|o` 表示至多一个，`o{` 表示零到多个。实线表示外键列参与子表主键，虚线表示不参与。可下载 [HTML 交互图](../design/database.html) 后离线打开，也可启动网站访问 `/relations`。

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

**容易误读的三处关系**

- `work → work_reference → film_fact / book_fact` 均为一对零或一。外键能保证“子行指向合法父行”，不能保证“每个父行都有子行”。本批数据要求每部都有匹配资料，这一方向由导入验收函数检查。
- `account → review` 在评论一端允许没有本站作者。来源评论有外部编号和来源明细，不需要创建虚假账号。`review_source_detail` 引用的是 `review(work_id, source_key)`，并非单独引用评论 ID。
- `account → follow` 有两条外键，分别指向发起者和被关注者。`account ↔ work` 通过评分和状态表表达不同的多对多关系。清单与作品的多对多关系另外携带推荐语、入单时间。

<a id="dictionary"></a>

## 三、详细表结构与字段字典

本节合计 **20 张表、125 个字段**。字段类型、可空性、键和默认值从交付版 PostgreSQL 系统目录读取。各表标题中的行数来自持久库全量导入后、首次用户注册前的实测。下表“必填”表示最终行不允许 NULL，带默认值或生成规则的字段通常可以省略。`PK`、`U`、`FK` 分别表示主键、唯一约束、外键。带编号的同一组键必须合起来理解。`timestamptz` 是 `timestamp with time zone` 的简写，`star_value` 是基于 numeric 的域。

### 3.1　账号与会话（2 表，9 字段）

#### 3.1.1　`account` · 账号（初始 0 行）

登录身份只属于本站。昵称可以相同，登录名必须唯一。注册时用 Argon2id 散列密码。用户公开资料不返回密码散列。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `id` | `bigint` | PK | 是 | 自增 | 系统生成 | 账号主键 |
| `username` | `text` | U1 | 是 | — | 去首尾空白且非空，唯一 | 唯一登录名 |
| `password_hash` | `text` | — | 是 | — | 非空白，保存散列 | Argon2口令散列 |
| `nickname` | `text` | — | 是 | — | 非空白，可重名 | 公开昵称 |
| `created_at` | `timestamptz` | — | 是 | now() | 数据库时间 | 注册时间 |

**主键** `(id)` · **U1** `(username)`


#### 3.1.2　`auth_session` · 登录会话（初始 0 行）

一个用户可以同时从两端登录。原始令牌只在登录响应中返回，库内保存 SHA-256 摘要。退出删除本会话，登录时清除过期行。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `token_digest` | `bytea` | PK | 是 | — | 恰好 32 字节 | 令牌摘要32字节 |
| `user_id` | `bigint` | FK1 | 是 | — | 账号删除时级联 | 登录账号 |
| `created_at` | `timestamptz` | — | 是 | now() | 签发时间 | 签发时间 |
| `expires_at` | `timestamptz` | — | 是 | — | 必须晚于创建时间，接口签发 24 小时 | 失效时间 |

**主键** `(token_digest)`

- FK1　`(user_id)` → `account(id)`，ON DELETE CASCADE

### 3.2　作品、署名与标签（4 表，26 字段）

#### 3.2.1　`work` · 作品条目（初始 100 行）

公共条目承担所有业务引用。首次读取的数值保留在这里，补采值另有来源和时间。品类与来源编号共同去重，主键与品类另设组合唯一约束供子表引用。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `id` | `bigint` | PK, U1 | 是 | 自增 | 系统生成 | 作品主键 |
| `kind` | `text` | U1, U2 | 是 | — | movie 或 book | 电影或图书 |
| `subject_id` | `text` | U2 | 是 | — | 正整数字符串，无前导零 | 来源条目号 |
| `title` | `text` | — | 是 | — | 非空白，允许同名 | 完整题名 |
| `release_year` | `smallint` | — | 是 | — | 1 至 9999 | 发行年 |
| `release_month` | `smallint` | — | 否 | — | 1 至 12 | 月份未知可空 |
| `release_day` | `smallint` | — | 否 | — | 必须给出月份且符合当月实际天数 | 日未知可空 |
| `publisher` | `text` | — | 否 | — | 仅图书，非空白 | 图书出版社 |
| `isbn13` | `text` | — | 否 | — | 仅图书，验证 13 位及校验位 | 图书版本校验码 |
| `synopsis` | `text` | — | 是 | — | 非空白 | 简介原文 |
| `source_score` | `numeric` | — | 是 | — | 0 至 10，最多一位有效小数 | 首次采集十分制评分 |
| `source_votes` | `bigint` | — | 否 | — | 非负 | 首次采集评价数 |
| `source_url` | `text` | — | 是 | 自动生成 URL | 由品类和来源号生成 | 品类和编号生成条目链接 |
| `observed_at` | `timestamptz` | — | 是 | — | 本地读取时刻 | 首次读取时间 |
| `source_mode` | `text` | — | 否 | — | public_page 或 archive | 公开页或归档 |
| `comments_observed_at` | `timestamptz` | — | 否 | — | 有来源模式时必填 | 首批短评读取时间 |
| `archive_metadata_url` | `text` | — | 否 | — | 归档时必填 HTTPS，其他模式为空 | 历史元数据文件地址 |
| `archive_comments_url` | `text` | — | 否 | — | 归档时必填 HTTPS，其他模式为空 | 历史短评分片地址 |

**主键** `(id)` · **U1** `(id, kind)` · **U2** `(kind, subject_id)`


#### 3.2.2　`work_credit` · 首批署名（初始 118 行）

基础署名保留首次入库顺序。电影的导演、图书的主要署名可用于初始浏览。多人署名不能挤进一列，也不能假设姓名唯一。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `work_id` | `bigint` | PK, FK1 | 是 | — | 随作品级联 | 所属作品 |
| `position` | `smallint` | PK | 是 | — | 正整数，同作不重复 | 原始次序 |
| `display_name` | `text` | — | 是 | — | 非空白 | 导演或作者栏署名 |

**主键** `(work_id, position)`

- FK1　`(work_id)` → `work(id)`，ON DELETE CASCADE

#### 3.2.3　`tag` · 标签（初始 32 行）

标准化后的标签名全库共享。“历史”和“科幻”在书影两类都有记录。分品类 23 和 11 个名称，去掉 2 个交集后全库 32 个。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `id` | `bigint` | PK | 是 | 自增 | 系统生成 | 标签主键 |
| `name` | `text` | U1 | 是 | — | 去首尾空白且非空，唯一 | 唯一标签名 |

**主键** `(id)` · **U1** `(name)`


#### 3.2.4　`work_tag` · 分类关联（初始 187 行）

一条边只表示一个作品与一个标签的归属。来源描述这条归属的依据，同一标签可在不同作品上有不同来源。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `work_id` | `bigint` | PK, FK2 | 是 | — | 随作品级联 | 作品 |
| `tag_id` | `bigint` | PK, FK1 | 是 | — | 被引用标签禁止直接删除 | 标签 |
| `origin` | `text` | — | 是 | — | genre、tag_page 或 curated | 类型或标签页等分类证据 |

**主键** `(work_id, tag_id)`

- FK1　`(tag_id)` → `tag(id)`，ON DELETE RESTRICT
- FK2　`(work_id)` → `work(id)`，ON DELETE CASCADE

### 3.3　补采快照与品类子表（6 表，51 字段）

#### 3.3.1　`work_reference` · 详情参考快照（初始 100 行）

补采快照每作至多一个。分数、人数和百分比来自同一记录。百分比按五星到一星排列，不能乘人数后伪造精确票数。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `work_id` | `bigint` | PK, U1, FK1 | 是 | — | 与品类共同引用父行 | 作品 |
| `kind` | `text` | U1, FK1 | 是 | — | 由父行限定 | 与作品一致的类别 |
| `cover_url` | `text` | — | 是 | — | 限定豆瓣图片域名及路径格式 | 外部原图地址 |
| `data_url` | `text` | — | 是 | — | 以 HTTPS 开头 | 公开资料出处 |
| `retrieved_at` | `timestamptz` | — | 是 | — | 补采时刻 | 补采读取时间 |
| `score` | `numeric` | — | 是 | — | 0 至 10，最多一位有效小数 | 参考十分制评分 |
| `votes` | `bigint` | — | 是 | — | 正整数 | 同批评价人数 |
| `pct` | `numeric[]` | — | 是 | — | 5 个非空值，各 0 至 100，最多一位有效小数，合计 99.7 至 100.3 | 五星到一星百分比 |
| `source_comments` | `integer` | — | 否 | — | 非负，未知留空 | 可见来源短评总量 |

**主键** `(work_id)` · **U1** `(work_id, kind)`

- FK1　`(work_id, kind)` → `work(id, kind)`，ON DELETE CASCADE

#### 3.3.2　`film_fact` · 影片资料（初始 50 行）

电影子表的固定品类与作品编号共同指向参考表。数组保存来源顺序与展示文本，检索标签另走关联表。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `work_id` | `bigint` | PK, FK1 | 是 | — | 每片至多一行 | 电影 |
| `kind` | `text` | FK1 | 是 | 生成 movie | 固定 movie | 固定生成movie |
| `imdb` | `text` | U1 | 是 | — | tt 后接 7 至 10 位数字，唯一 | 电影外部编号 |
| `runtime_minutes` | `integer` | — | 是 | — | 正整数 | 主版本分钟数 |
| `versions` | `text[]` | — | 是 | — | 非空一维数组 | 片长版本原文 |
| `regions` | `text[]` | — | 是 | — | 非空一维数组 | 制片地区 |
| `languages` | `text[]` | — | 是 | — | 非空一维数组 | 对白语言 |
| `genres` | `text[]` | — | 是 | — | 非空一维数组 | 来源类型排序 |
| `aliases` | `text[]` | — | 是 | — | 允许空数组，不允许空白元素 | 别名列表 |

**主键** `(work_id)` · **U1** `(imdb)`

- FK1　`(work_id, kind)` → `work_reference(work_id, kind)`，ON DELETE CASCADE

#### 3.3.3　`film_release` · 上映记录（初始 95 行）

同一电影可在不同地区或电影节多次上映。位置保存展示顺序，同日可有多条记录。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `work_id` | `bigint` | PK, FK1 | 是 | — | 随影片资料级联 | 电影 |
| `position` | `smallint` | PK | 是 | — | 正整数，同片不重复 | 源页面次序 |
| `released_on` | `date` | — | 是 | — | 真实日期 | 上映日期 |
| `market` | `text` | — | 否 | — | 可缺市场说明 | 市场或电影节 |

**主键** `(work_id, position)`

- FK1　`(work_id)` → `film_fact(work_id)`，ON DELETE CASCADE

#### 3.3.4　`book_fact` · 图书版本（初始 50 行）

一行保存当前书目版本的专属信息。价格原文与人民币值并存，补录页数和价格时可以保留各自出处。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `work_id` | `bigint` | PK, FK1 | 是 | — | 每个版本至多一行 | 图书 |
| `kind` | `text` | FK1 | 是 | 生成 book | 固定 book | 固定生成book |
| `pages` | `integer` | — | 是 | — | 正整数 | 页数 |
| `binding` | `text` | — | 是 | — | 非空白 | 装帧 |
| `price_cny` | `numeric` | — | 是 | — | 大于 0 且不超过 9999999.99，最多两位有效小数 | 人民币元 |
| `price_raw` | `text` | — | 否 | — | 保留币种等原文 | 定价原文 |
| `original_title` | `text` | — | 否 | — | 可缺 | 原作名 |
| `imprint` | `text` | — | 否 | — | 可缺 | 出品方 |
| `series` | `text` | — | 否 | — | 可缺 | 丛书 |
| `biography` | `text` | — | 否 | — | 可缺 | 作者介绍 |
| `contents` | `text` | — | 否 | — | 可缺 | 目录 |
| `pages_source` | `text` | — | 否 | — | 可缺，供复核 | 页数补录出处 |
| `price_source` | `text` | — | 否 | — | 可缺，供复核 | 价格补录出处 |

**主键** `(work_id)`

- FK1　`(work_id, kind)` → `work_reference(work_id, kind)`，ON DELETE CASCADE

#### 3.3.5　`detail_credit` · 分角色署名（初始 1,072 行）

同一个人可以在一部电影同时任编剧和导演。同一角色按位置区分。电影允许导演、编剧、演员，图书允许作者、译者、绘者、编者、注者。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `work_id` | `bigint` | PK, FK1 | 是 | — | 与品类组合引用快照 | 作品 |
| `kind` | `text` | FK1 | 是 | — | 与快照一致 | 受复合外键限制的类别 |
| `role` | `text` | PK | 是 | — | 按品类限制角色 | 具体署名角色 |
| `position` | `smallint` | PK | 是 | — | 正整数，角色内唯一 | 角色内次序 |
| `display_name` | `text` | — | 是 | — | 非空白 | 公开姓名 |
| `person_key` | `text` | — | 否 | — | 正整数字符串，不以姓名补全 | 来源人物号，缺失不推断 |

**主键** `(work_id, role, position)`

- FK1　`(work_id, kind)` → `work_reference(work_id, kind)`，ON DELETE CASCADE

#### 3.3.6　`cover_asset` · 本地图片索引（初始 100 行）

本表保存图片清单。请求仅接收作品号，由服务端读取匹配的本地文件。导入时对照 IMDb、ISBN 或版本信息并计算文件摘要。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `work_id` | `bigint` | PK, FK1 | 是 | — | 随作品级联 | 作品 |
| `filename` | `text` | U1 | 是 | — | 品类-编号及 jpg、png 或 webp 后缀，全库唯一 | 受限本地文件名 |
| `content_sha256` | `text` | — | 是 | — | 64 位小写十六进制 | 图片内容摘要 |
| `width_px` | `integer` | — | 是 | — | 正像素值 | 像素宽 |
| `height_px` | `integer` | — | 是 | — | 正像素值 | 像素高 |
| `provider` | `text` | — | 是 | — | 非空白 | 图片目录名称 |
| `source_url` | `text` | — | 是 | — | 以 HTTPS 开头 | 原图出处 |
| `page_url` | `text` | — | 是 | — | 以 HTTPS 开头 | 目录条目页 |
| `matched_by` | `text` | — | 是 | — | 非空白 | 版本或编号核对依据 |
| `observed_at` | `timestamptz` | — | 是 | — | 采集时刻 | 获取时间 |

**主键** `(work_id)` · **U1** `(filename)`

- FK1　`(work_id)` → `work(id)`，ON DELETE CASCADE

### 3.4　状态与投票（2 表，9 字段）

#### 3.4.1　`shelf_mark` · 阅读与观影状态（初始 0 行）

状态用一个值表示，避免同一条目同时出现“想看”和“看过”。图书显示为想读、在读、读过。再次标记通过 ON CONFLICT 更新。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `user_id` | `bigint` | PK, FK1 | 是 | — | 账号须存在 | 标记人 |
| `work_id` | `bigint` | PK, FK2 | 是 | — | 作品须存在 | 目标作品 |
| `state` | `text` | — | 是 | — | wish、doing、done | 想看或读、进行中、已完成 |
| `updated_at` | `timestamptz` | — | 是 | now() | 更新触发器维护 | 最后标记时间 |

**主键** `(user_id, work_id)`

- FK1　`(user_id)` → `account(id)`，ON DELETE NO ACTION
- FK2　`(work_id)` → `work(id)`，ON DELETE NO ACTION

#### 3.4.2　`rating` · 本站投票（初始 0 行）

每人每作只有当前一票。新增使用 INSERT，重复发起会报冲突。改分更新原行，撤票删除原行，其他记录保持独立。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `user_id` | `bigint` | PK, FK1 | 是 | — | 不能迁移给另一账号 | 投票人 |
| `work_id` | `bigint` | PK, FK2 | 是 | — | 不能换作品 | 作品 |
| `stars` | `star_value` | — | 是 | — | 整数 1 至 5，不能为空 | 整数1至5星 |
| `created_at` | `timestamptz` | — | 是 | now() | 保留首次发表时间 | 首次评分时间 |
| `updated_at` | `timestamptz` | — | 是 | now() | 更新触发器维护 | 最后改分时间 |

**主键** `(user_id, work_id)`

- FK1　`(user_id)` → `account(id)`，ON DELETE NO ACTION
- FK2　`(work_id)` → `work(id)`，ON DELETE NO ACTION

### 3.5　短评、署名和点赞（3 表，17 字段）

#### 3.5.1　`review` · 短评（初始 1,200 行）

来源短评与站内短评共用评论 ID，点赞只需一个外键。来源短评以作品号与来源键联合去重。站内评论的来源键为空，普通 UNIQUE 允许多行 NULL，因此同一作者可多次评论。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `id` | `bigint` | PK | 是 | 自增 | 系统生成 | 短评主键 |
| `work_id` | `bigint` | U1, FK2 | 是 | — | 不可换作品 | 所属作品 |
| `author_id` | `bigint` | FK1 | 否 | — | 站内必填，来源为空 | 本站作者，外部为空 |
| `source_key` | `text` | U1 | 否 | — | 来源必填且非空白，站内为空 | 原短评编号，本站为空 |
| `source_stars` | `star_value` | — | 否 | — | 来源星级 1 至 5，站内必须为空 | 来源星级，本站为空 |
| `body` | `text` | — | 是 | — | 非空白 | 短评正文 |
| `created_at` | `timestamptz` | — | 是 | now() | 本站发表或导入时刻 | 本站发表或导入时间 |
| `updated_at` | `timestamptz` | — | 是 | now() | 更新触发器维护 | 记录更新时间 |

**主键** `(id)` · **U1** `(work_id, source_key)`

- FK1　`(author_id)` → `account(id)`，ON DELETE NO ACTION
- FK2　`(work_id)` → `work(id)`，ON DELETE NO ACTION

#### 3.5.2　`review_source_detail` · 来源短评证据（初始 1,200 行）

只保存采集短评的外部身份、原站“有用”和时间。扩展行的两个键都非空，因此不会错误关联到站内评论。导入最终批次时要求每条来源短评都有一份明细。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `work_id` | `bigint` | PK, FK1 | 是 | — | 与来源键共同引用原评论 | 所属作品 |
| `source_key` | `text` | PK, FK1 | 是 | — | 不可单独跨作品匹配 | 原短评编号 |
| `public_name` | `text` | — | 是 | — | 非空白，非本站账号 | 公开署名 |
| `useful_count` | `integer` | — | 是 | — | 非负，零是有效观测 | 采集时有用数 |
| `source_time` | `timestamptz` | — | 是 | — | 有限且不晚于观测 | 来源发表时间 |
| `observed_at` | `timestamptz` | — | 是 | — | 有限时间 | 补采读取时间 |
| `source_url` | `text` | — | 是 | — | 以 HTTPS 开头，导入时核对作品 | 短评页或归档分片 |

**主键** `(work_id, source_key)`

- FK1　`(work_id, source_key)` → `review(work_id, source_key)`，ON DELETE CASCADE

#### 3.5.3　`review_like` · 本站有用（初始 0 行）

一条关系即一次站内点赞。作者检查由触发器完成。取消直接删除该行，来源“有用”不受影响。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `review_id` | `bigint` | PK, FK1 | 是 | — | 随评论级联 | 被点赞短评 |
| `user_id` | `bigint` | PK, FK2 | 是 | — | 与评论组合唯一，不可自赞 | 点赞用户 |

**主键** `(review_id, user_id)`

- FK1　`(review_id)` → `review(id)`，ON DELETE CASCADE
- FK2　`(user_id)` → `account(id)`，ON DELETE NO ACTION

### 3.6　清单与社交（3 表，13 字段）

#### 3.6.1　`collection` · 片单与书单（初始 0 行）

清单名称允许重复。清单的身份、归属和品类不能更改。用户可公开查看内容，增删操作校验所有者。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `id` | `bigint` | PK | 是 | 自增 | 系统生成 | 清单主键 |
| `owner_id` | `bigint` | FK1 | 是 | — | 必须是已有账号 | 所有者 |
| `kind` | `text` | — | 是 | — | movie 或 book | 限定条目类别 |
| `name` | `text` | — | 是 | — | 非空白 | 清单名 |
| `description` | `text` | — | 是 | 空字符串 | 允许空字符串 | 清单简介 |
| `created_at` | `timestamptz` | — | 是 | now() | 数据库时间 | 创建时间 |

**主键** `(id)`

- FK1　`(owner_id)` → `account(id)`，ON DELETE NO ACTION

#### 3.6.2　`collection_item` · 清单条目（初始 0 行）

推荐语由清单和作品共同决定。同一电影加入另一个清单可写另一段推荐语。清单被删只清理关联行。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `collection_id` | `bigint` | PK, FK1 | 是 | — | 随清单级联 | 所属清单 |
| `work_id` | `bigint` | PK, FK2 | 是 | — | 必须与清单同类 | 收录作品 |
| `note` | `text` | — | 是 | 空字符串 | 允许空字符串 | 此清单的推荐语 |
| `added_at` | `timestamptz` | — | 是 | now() | 入单时刻 | 入单时间 |

**主键** `(collection_id, work_id)`

- FK1　`(collection_id)` → `collection(id)`，ON DELETE CASCADE
- FK2　`(work_id)` → `work(id)`，ON DELETE NO ACTION

#### 3.6.3　`follow` · 关注（初始 0 行）

账号对自身的有向多对多关系。读关注列表时按发起者查，读粉丝时反向查。互关需要两行。

| 字段名 | PostgreSQL 类型 | 键 | 必填 | 默认或生成方式 | 约束与取值 | 业务含义 |
|---|---|---|:---:|---|---|---|
| `follower_id` | `bigint` | PK, FK2 | 是 | — | 与被关注者不同 | 发起关注者 |
| `followed_id` | `bigint` | PK, FK1 | 是 | — | 与发起者不同 | 被关注者 |
| `created_at` | `timestamptz` | — | 是 | now() | 数据库时间 | 建立关系时间 |

**主键** `(follower_id, followed_id)`

- FK1　`(followed_id)` → `account(id)`，ON DELETE NO ACTION
- FK2　`(follower_id)` → `account(id)`，ON DELETE NO ACTION


<a id="integrity"></a>

## 四、约束、删除策略与并发写入

### 4.1 约束分别保证什么

系统目录记录 20 个主键、8 个附加唯一约束、24 条外键和 66 个表级 CHECK。`NOT NULL`、星级域的检查、触发器和行级策略单独统计。主键和唯一约束会产生索引，外键的引用端不会因此自动得到反向索引。

| 问题 | 数据库如何处理 | 接口表现 |
|---|---|---|
| 同一用户同时提交两张票 | `rating(user_id, work_id)` 主键仲裁并发插入 | 一次 201，另一次 409。已存在的票使用 PATCH |
| 写入 3.5 星、NaN、越界分值 | `star_value` 只接受 1、2、3、4、5。`rating.stars` 另有非空约束 | 请求模型拒绝小数、布尔和数字字符串。直接写库仍受域约束 |
| 输入 10.04 分或 28.004 元 | 未限定小数位的 numeric 先保留原数，再检查范围和舍入后是否相等 | 超精度值被拒绝。事先限定小数位可能在检查前已舍入 |
| 来源时间晚于读取时间 | 来源行的两个时间都必须有限，发表时间不晚于观测时间 | 直接写库得到 23514 |
| 清单混入不同类型的作品 | 触发器读取清单和作品检查类别 | HTTP 422，当前批次不保留部分成功项 |
| 删除短评、清单、会话 | 删除短评级联至其赞和来源明细。删除清单只级联清单项。删除会话不删除账号 | 已删除的评论不会留下赞，清单移除后作品仍可检索 |

**没有通用的“删除账号即删除所有贡献”规则。** 账号删除会级联清理会话，但评分、短评、关注等普通外键仍可阻止删除账号。作品删除同样受到个人记录、评论和清单项的引用保护。当前 API 没有提供删除账号和作品的操作。

### 4.2 九个触发器与跨表约束

| 触发器 | 时机 | 守住的条件 |
|---|---|---|
| `work_identity` | 作品更新前 | ID、品类、来源编号不可变，已有电影不能事后变成书 |
| `list_identity` | 清单更新前 | ID、所有者、品类不能改，避免绕开既有清单项的类别检查 |
| `review_identity` | 短评更新前 | 评论 ID、作品、作者、来源键不可改，防止将已有点赞转到其他作者名下 |
| `rating_identity` | 评分更新前 | 只允许在原来的用户与作品组合上修改分值 |
| `list_type` | 新增清单项或改关联键前 | 清单与作品类别匹配 |
| `like_author` | 点赞插入或更新前 | 读取被赞评论作者，禁止本人点赞 |
| `mark_touch`、`rating_touch`、`review_touch` | 各自记录更新前 | 统一写入更新时间，保留原发表时间用于动态排序 |

检查用户不能关注自己只需要比较同一行的两列，因此用 CHECK。点赞用户与短评作者分属两表，单行 CHECK 无法完成这项比较。两处跨表检查使用 `FOR KEY SHARE` 读取关联行，再配合上面的身份不可变规则，使父行的后续修改也无法破坏已经验证的关系。

### 4.3 一次清单操作怎样成为一个事务

[连接与鉴权](../backend/core.py)为每次请求打开连接，通过连接上下文提交或回滚。GET 在只读的 REPEATABLE READ 事务内执行，清单头部和条目页共享快照。写请求保留连接默认隔离级别。每个请求局部设置 `search_path` 和 8 秒语句超时。

以用户把电影 1 和图书 2 一起加入片单为例。

1. 服务端用令牌摘要查会话，确认未过期。账号 ID 来自会话。`ensure_owner` 通过 `SELECT ... FOR UPDATE` 锁清单行，核对所有者。
2. [批量接口](../backend/community.py)在同一连接内执行多次插入。第一项通过。第二项触发 `list_type`，抛出 23514。
3. 异常退出事务，第一项同时回滚。FastAPI 将错误映射为 422。若是另一窗口抢先加入相同作品，联合主键报告 23505，接口返回 409。两个分支均没有半份清单。
4. 窗口间的检查不保证提交时仍然有效。页面保留输入，用户可以移除冲突项并重试。[双窗口验证](../demo/check_clean_site.py)在真实界面覆盖这一情况。

### 4.4 权限边界

`pr2_owner` 用于持久库建表与维护，`pr2_api` 面向请求。角色只获业务所需的表和列权限。短评还有四条行级策略。查询允许展示来源评和站内评，新增、改、删要求 `author_id` 等于事务中的 `pr2.actor_id` 且 `source_key IS NULL`。该参数由会话校验后用 `set_config(..., true)` 设置，事务结束失效。

清单和点赞检查函数需要读取并锁定普通 API 角色无权修改的父行。授权脚本为这两个函数设定执行身份、固定搜索路径并撤销 PUBLIC 直接执行权限。短评以外的部分所有权检查仍由服务端负责。共享的数据库登录凭据不能分发给浏览器。

<a id="stats"></a>

## 五、均分、人数、星级分布和榜单

### 5.1 六个普通视图各自返回什么

| 视图 | 一行的粒度 | 设计意图 |
|---|---|---|
| `rating_stats` | 每部作品一行，包含零票作品 | 计算本站人数、均分、五档票数 |
| `sample_overview` | 每部作品一行 | 汇集基础署名、标签、来源评论数和评分统计，供样本复查 |
| `review_stats` | 每条短评一行 | 左连接点赞关系，没人点时仍返回零 |
| `followed_activity` | 一个浏览者能看到的一条当前记录 | 把关注者可见的评分与短评用 UNION ALL 合并 |
| `seed_gaps` | 一部作品的一种缺失项 | 汇报缺基础署名、标签或来源短评的作品 |
| `reference_detail` | 每个参考快照一行 | 分别聚合署名和上映记录，组合电影或图书详情，避免数组重复展开 |

### 5.2 从投票表重算

以下为 [建表脚本](../schema.sql) 中 `rating_stats` 的查询主体。普通视图保存查询定义。写事务只改变投票行，下一次开启的读事务按新快照计算结果，无需刷新物化视图或同步冗余计数。已开启的可重复读事务仍然读取原快照。

```sql
SELECT w.id AS work_id, count(r.stars) AS voters, avg(r.stars) AS mean_stars,
       count(*) FILTER (WHERE r.stars = 1) AS star1,
       count(*) FILTER (WHERE r.stars = 2) AS star2,
       count(*) FILTER (WHERE r.stars = 3) AS star3,
       count(*) FILTER (WHERE r.stars = 4) AS star4,
       count(*) FILTER (WHERE r.stars = 5) AS star5
FROM work AS w LEFT JOIN rating AS r ON r.work_id = w.id
GROUP BY w.id;
```

- **为什么不用 `count(*)` 计总人数。** 左连接会给零票作品保留一行空侧记录。`count(*)` 会返回 1，`count(r.stars)` 忽略 NULL，返回 0。评分列非空且联合主键限制每人一票，所以票数就是人数。零票时均分为空，五档均为 0。
- **为什么不能把所有明细连接后再算。** 电影《活着》有 3 个标签、12 条来源短评。加入 2 张票，按作品连接三张明细表可得到 72 行，不能当作 72 位评分者。[反例测试](../tests/test_contract.py)对照接口验证实际为 2 人、4 星、12 条短评。先在各自粒度汇总，最后才连接。
- **为什么不直接取参考分。** 《肖申克的救赎》的基础记录和详情快照均来自同一次公开页读取，都是 9.7 / 10。本站尚无评分时仍应显示暂无评分。来源短评中的 12 个星级既不代表豆瓣全网分布，也不进入本站投票表。

### 5.3 排序与并列

[榜单接口](../backend/catalog.py)依据实际均值、人数生成名次。以下查询可在完成导入的数据库中运行。无票作品不满足门槛。

```sql
WITH qualified AS (
  SELECT w.id, w.title, s.mean_stars, s.voters
  FROM work w JOIN rating_stats s ON w.id = s.work_id
  WHERE w.kind = 'movie' AND s.voters >= 1
)
SELECT dense_rank() OVER (ORDER BY mean_stars DESC, voters DESC) AS place,
       id, title, round(mean_stars, 2) AS displayed, voters
FROM qualified
ORDER BY place, id LIMIT 10;
```

先筛选品类和 `min_votes`，再开窗排名，最后按名次和 ID 取页。相同均值时人数多的在前，同分同票并列且下一名连续。ID 若写进窗口排序就会拆散并列。分值只在展示时舍入。默认 1 票即可入榜，小样本中单票五星可能排在高位，调整门槛可以观察这一影响。

| 演示操作 | 星数总和 | 人数 | 一至五星人数 | 均分 | 电影名次 |
|---|---:|---:|---|---:|---:|
| 模拟初始数据 | 22 | 5 | 0 / 0 / 0 / 3 / 2 | 4.40 | 2 |
| 林溪投五星 | 27 | 6 | 0 / 0 / 0 / 3 / 3 | 4.50 | 1 |
| 林溪改一星 | 23 | 6 | 1 / 0 / 0 / 3 / 2 | 3.83 | 3 |
| 撤掉林溪的票 | 22 | 5 | 0 / 0 / 0 / 3 / 2 | 4.40 | 2 |

[演示库独立重算](../demo/verify_rankings.sql)先按作品和星级分组，再用加权和计算平均值，与视图逐部对比。初始 100 部作品均一致，共 502 票。[测试用例](test_cases.md)另列全新库从零票到最后一票撤销的结果。

### 5.4 短评与关注动态的统计口径

`review_source_detail.useful_count` 记录采样时外站有用数。本站点赞按 `review_like` 计数。比如来源有用数为 26,617 时，站内用户点赞再取消，本站计数经历 0、1、0，外部字段始终不变。

`followed_activity` 把被关注者的评分和本站短评分别连接到关注边，再合并结果。接口按 `event_at DESC, event_type, actor_id, work_id, review_id DESC` 排序。事件时间采用发表时间，改分更新原记录的值，不制造第二条动态。撤票后该评分动态消失。取关只影响可见范围，不删除对方内容。该视图表示当前关系下可见的活动，不能用于追溯全部历史版本。

<a id="index"></a>

## 六、索引选择与执行计划

### 6.1 十一个显式索引

下列索引均由根目录 DDL 创建。另有主键和唯一约束支撑的 28 个索引，两项分开计数。索引选取依据是实际访问方向和排序，不能仅凭索引存在判断查询会使用它。

| 索引 | 列顺序或谓词 | 为什么需要 |
|---|---|---|
| `session_expiry_idx` | expires_at | 登录时清理过期会话，无需按令牌逐个查询 |
| `session_user_idx` | user_id | 由账号找会话，支持账号相关的关联清理 |
| `work_title_idx` | title | 支持精确标题查找，任意子串匹配仍可能顺序扫描 |
| `work_tag_reverse_idx` | tag_id, work_id | 与作品在前的主键互补，适合反查标签交集 |
| `rating_by_work_idx` | work_id, stars | 反向查作品下的票和星级分组，主键首列为用户 |
| `rating_feed_idx` | user_id, created_at DESC, work_id DESC | 读取某账号近期评分，相同时间有作品键可用 |
| `review_by_work_idx` | work_id, created_at DESC, id DESC | 从作品定位评论。混合两种发表时间或按有用数排序仍可能需要额外排序 |
| `review_feed_idx` | author_id, created_at DESC, id DESC，限定作者非空 | 只索引站内作者的评论，排除采集样本 |
| `follow_fans_idx` | followed_id, follower_id | 主键查关注列表，反向索引查粉丝 |
| `collection_owner_idx` | owner_id, created_at DESC | 个人清单按创建时间浏览 |
| `detail_person_idx` | person_key, work_id，限定人物号非空 | 按来源人物号找作品，不保证姓名子串检索使用 |

例外是短评获赞计数。`review_like` 主键以 `review_id` 开头，已能定位某条短评的赞。再建同前缀单列索引只会增加写入维护成本，现有查询没有提出这一需求。

### 6.2 多标签查询为什么能用 COUNT

传入“剧情、家庭、剧情”，后端先去掉重复条件。`tag.name` 唯一，`work_tag` 又保证每部作品的同一标签只有一条，因此分组后命中两行就意味着两种标签同时满足。

```sql
SELECT wt.work_id
FROM work_tag wt JOIN tag t ON t.id = wt.tag_id
WHERE t.name IN ('剧情', '家庭')
GROUP BY wt.work_id
HAVING count(*) = 2
ORDER BY wt.work_id;
```

本批实测返回 6 部。若只用 IN 而不分组过滤，会把只满足一种标签的条目也选进来。接口把标签条件放进子查询，避免因命中两项而在主列表重复返回作品。

### 6.3 计划观察及适用范围

[数据库实验](../pilot/audit_pg.py)在单独的临时库构造 6 条夹具和 10,000 条扩充标题，观察同一词项的访问方式。下表为[执行记录](evidence.txt)中 PLAN 行的读数，shared_blocks 为计划根节点的 Shared Hit Blocks 与 Shared Read Blocks 之和。

| 场景 | 节点 | 返回行 | 过滤行 | shared_blocks |
|---|---|---:|---:|---:|
| 标题等值 | Index Scan，work_title_idx | 1 | 0 | 3 |
| 子串包含 | Seq Scan | 1 | 10,005 | 172 |
| 临时加三元组 GIN 后的包含查询 | Bitmap Heap Scan | 1 | 0 | 10 |

这里的测试词是英文，块数是脚本读取的计划指标，不能当作毫秒或物理磁盘读取次数。当前交付库只有 100 部作品。考虑中文短词、语言环境及索引维护代价，保留 B-tree 和参数化 ILIKE，未将 pg_trgm 列为运行依赖。

<a id="audit"></a>

## 七、入库、验收和复查

### 7.1 为什么需要三层检查

| 层次 | 作用时机 | 能发现什么 |
|---|---|---|
| Python 文件检查 | 数据库写入前 | 批次标识错误、作品文件摘要不同、重复正文、署名错配、图片文件和哈希不一致 |
| DDL、域与触发器 | 各次写入时 | 缺失父行、重复业务键、越界值、错误品类、本人点赞 |
| `assert_seed_complete → assert_course_batch → assert_final_batch` | 导入代码显式调用 | 已有父行但缺标签、署名、来源短评、子表、图片或必要信息 |

当前导入按基础数据、补采详情、图片及来源署名分阶段提交。基础导入先获取事务级咨询锁，已有数据时核对，避免简单重复写入。最后阶段失败不会自动撤销此前已提交的基础阶段。运行时不对每个用户操作强制执行全库批次检查，否则新评论可能被误认为多出的来源样本。详见[清洗与入库](data_sources.md)。

### 7.2 从空库核对

以下只读查询分别核对初始批次、分布不变量、作者身份。第一条在新建持久库返回两行，各 50 部、600 条来源评和 0 票。第二、三条在任一合法状态下都应返回零行。

```sql
SELECT kind, count(*) AS works, sum(review_count) AS imported, sum(voters) AS votes
FROM sample_overview GROUP BY kind ORDER BY kind;

SELECT work_id FROM rating_stats
WHERE voters <> star1 + star2 + star3 + star4 + star5
   OR (voters = 0) <> (mean_stars IS NULL);

SELECT id FROM review
WHERE (author_id IS NULL) = (source_key IS NULL)
   OR (author_id IS NOT NULL AND source_stars IS NOT NULL);
```

首次建库、逐表计数和验证步骤见 [README](../README.md)。修改结构后可在副本中运行 `python -B -X utf8 scripts/catalog_docs.py`，从空库重建交互图。正文中的业务动机及实测值仍需结合变更重新核对。

