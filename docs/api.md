# 后端接口与事务说明

[运行说明](../README.md) · [机器可读接口契约](openapi.json) · [请求校验与事务](../backend/core.py) · [表结构与统计](database_design.md)

## 一、调用约定

网站和接口由同一服务提供。持久模式基址为 `http://127.0.0.1:8000/api/v1`，独立演示模式默认改用 8018 端口。下表省略基址。`/openapi.json` 位于站点根路径。接口路径版本 v1、FastAPI 契约信息中的 4.0 和数据库结构 v5 属于不同对象。

- 注册和登录请求发送 JSON。后续写入使用 `Authorization: Bearer <access_token>`，服务端从会话确定当前用户。用户名、昵称等文字会去除首尾空白，密码按原值核验。未知请求字段会被拒绝。
- 分页接口默认 `limit=20`、`offset=0`，单页 1 至 100 条。常规分页结果包含 `items`、`total`、`limit`、`offset`。超出末页时返回空数组，total 仍是筛选后的总数。
- 下面的 `{work_id}` 等占位符表示数据库内部正整数 ID。外部编号 `1292052` 用于导入对照，不能直接当作作品接口 ID。先搜作品再读取 `items[].work_id`。

## 二、全部 30 条路径和 38 个操作

### 2.1 服务与账号

| 方法及路径 | 身份 | 输入或关键结果 |
|---|---|---|
| GET `/health` | 公开 | 返回 ready。检查后端所需对象是否就绪，数据质量另由导入脚本验证 |
| POST `/auth/register` | 公开 | username 1～40 字符、password 8～128 字符、nickname 1～60 字符。成功 201，返回账号信息 |
| POST `/auth/login` | 公开 | username、password。成功返回 access_token、token_type、user_id、expires_at |
| POST `/auth/logout` | 登录 | 删除当前令牌摘要对应的会话，204 |
| GET `/me` | 登录 | 自己的公开字段和 marks、ratings、reviews、lists 计数 |
| GET `/users` | 公开 | 可用 q 搜索用户名或昵称，结果不含口令散列 |

登录用 Argon2id 核验密码，令牌寿命为 24 小时。退出一台设备只删除该令牌。其他独立会话在到期前仍然有效。实现见 [accounts.py](../backend/accounts.py)。

### 2.2 作品、短评阅读与榜单

| 方法及路径 | 身份 | 输入或关键结果 |
|---|---|---|
| GET `/works` | 公开 | kind、q、year、credit、isbn、重复 tag 可组合，按作品 ID 分页 |
| GET `/tags` | 公开 | 可按 kind 限定标签 |
| GET `/works/{work_id}` | 公开 | 基本资料、标签、参考快照、本站人数与均分、star1 至 star5、评论数 |
| GET `/works/{work_id}/cover` | 公开 | 返回本地图片二进制，响应 Content-Type 取决于实际格式 |
| GET `/works/{work_id}/reviews` | 可选登录 | origin 选 all、source、local，sort 选 recent、useful、source_useful。登录时返回本人点赞状态 |
| GET `/works/{work_id}/similar` | 公开 | 同类且共享标签的其他条目，按 Jaccard 相似度排名 |
| GET `/rankings` | 公开 | kind 和 min_votes 可选。默认至少一票，按未舍入均分和人数降序计算名次 |

`q` 和 `credit` 使用包含匹配，转义 !、% 和下划线。标签先去重再求交集。多条件需同时满足。相似度等于标签交集大小除以并集大小，结果包含匹配的标签。实现见 [catalog.py](../backend/catalog.py)。

**短评返回值如何解释**

| 字段 | 来源短评 | 站内短评 |
|---|---|---|
| author_id、nickname | 账号 ID 为空，显示采集昵称 | 关联本站账号及昵称 |
| source_stars、author_stars | 采样星级有值，作者本站星级为空 | 来源星级为空，作者当前对该作品的票可为空 |
| source_published_at、published_at | 使用来源发表时间 | 使用本站发表时间 |
| source_useful、likes | 原站有用数和本站获赞数分别展示 | 来源值为空，展示本站赞 |
| liked_by_me | 未提供认证时为 null | 同样区分未登录和登录后未点赞 |

`sort=source_useful` 要求同时设置 `origin=source`。参数不符返回 422。最近排序先区分本站发表时间和外部发表时间，最后用评论 ID 解决同一时间的顺序。

### 2.3 个人记录

均需登录。写入成功后三种个人列表可用于交叉核对。实现见 [records.py](../backend/records.py)。

| 方法及路径 | 输入 | 成功结果 |
|---|---|---|
| PUT / DELETE `/works/{work_id}/mark` | PUT 使用 `{"state":"wish"}`，另有 doing、done | 新增或覆盖返回 200，移除 204 |
| POST / PATCH / DELETE `/works/{work_id}/rating` | 新增和修改传 `{"stars":5}`，限定 1～5 的整数 | 201 / 200 / 204。重复创建 409，未打分直接修改 404 |
| POST `/works/{work_id}/reviews` | `{"body":"两次观看，注意到不同的细节。"}` | 201，返回新评论 ID，无需先投票 |
| PATCH / DELETE `/reviews/{review_id}` | 修改传 body，删除无正文 | 200 / 204，仅允许作者操作 |
| GET `/me/marks` | 分页 | 当前标记作品 |
| GET `/me/ratings` | 分页 | 当前评分及对应作品 |
| GET `/me/reviews` | 分页 | 自己的评论、当前评分与获赞数 |

### 2.4 清单和社区

| 方法及路径 | 身份 | 输入或关键结果 |
|---|---|---|
| POST `/lists` | 登录 | name、kind 必填，description 可选。201，返回清单 ID |
| GET / DELETE `/lists/{list_id}` | 读取公开，删除限所有者 | 头部和条目分页 / 删除清单及所有条目 |
| POST `/lists/{list_id}/items` | 所有者 | items 为 1～50 项，每项含 work_id 和可选 note。整批成功 201，返回 added |
| DELETE `/lists/{list_id}/items/{work_id}` | 所有者 | 204，仅移除该项，不删除作品 |
| GET `/users/{user_id}/lists` | 公开 | 浏览指定用户的清单 |
| GET `/me/lists` | 登录 | 查询本人清单 |
| POST / DELETE `/reviews/{review_id}/like` | 登录 | 无需正文，点赞 201，取消 204。不可自赞或重复点赞 |
| POST / DELETE `/users/{user_id}/follow` | 登录 | 关注 201，取关 204。不可自关注或重复关注 |
| GET `/me/following` | 登录 | 当前账号关注的人 |
| GET `/me/followers` | 登录 | 当前账号的粉丝 |
| GET `/me/feed` | 登录 | 所关注用户的当前评分、短评和事件时间 |

[community.py](../backend/community.py) 在校验清单所属用户时锁定清单行。一个批次只有一次提交。清单名最多 100 字符，简介最多 1,000 字符，推荐语最多 500 字符。示例请求体如下。

```json
{
  "items": [
    {"work_id": 1, "note": "同一故事的电影改编"},
    {"work_id": 3, "note": "重看图书馆这一段"}
  ]
}
```

## 三、可以直接运行的请求示例

启动一份新的演示站，在项目目录运行下面的 Python 片段。只改演示账号在临时库中的数据。为避免覆盖已有票，初始票数不符或创建失败时停止。登录令牌只保存在进程中。

```python
import httpx

with httpx.Client(base_url="http://127.0.0.1:8018/api/v1/", timeout=12) as c:
    auth = c.post("auth/login", json={"username": "demo0", "password": "Linxi2026!"})
    auth.raise_for_status()
    c.headers["Authorization"] = "Bearer " + auth.json()["access_token"]
    item = c.get("works", params={"q": "肖申克"}).json()["items"][0]
    url = "works/" + str(item["work_id"])
    def show():
        data = c.get(url).raise_for_status().json()
        print(data["voters"], data["mean_stars"], data["reference"]["score"])
        return data["voters"]
    try:
        if show() != 5:
            raise RuntimeError("请使用全新演示库")
        c.post(url + "/rating", json={"stars": 5}).raise_for_status()
        try:
            show()
            c.patch(url + "/rating", json={"stars": 1}).raise_for_status()
            show()
        finally:
            c.delete(url + "/rating").raise_for_status()
        show()
    finally:
        c.post("auth/logout").raise_for_status()
```

人数应为 5、6、6、5。均分按两位小数显示为 4.40、4.50、3.83、4.40。最后一列一直是 9.7。程序只删除刚刚新增成功的那张票。

## 四、错误语义和事务边界

| HTTP | 例子 | 服务端判断 |
|---:|---|---|
| 401 | 过期令牌、密码不匹配 | 认证失败 |
| 403 | 改他人评论、向他人清单写入 | 目标存在，所有者不符 |
| 404 | 不存在的作品或尚未创建的个人票 | 未定位目标，或外键报 23503 |
| 409 | 重复投票、关注或点赞 | 唯一冲突 23505，另含事务冲突 40001、死锁 40P01 |
| 422 | 非整数星级、跨类入单、自赞 | 请求模型校验或数据库 23514、23502 |
| 503 | 运行账号配置缺失、数据库暂时不可用 | 站点不把数据库连接详情返回浏览器 |

具体错误映射见 [main.py](../backend/main.py)。一个写请求是一笔事务。写短评和打分是两个独立请求，任一成功都不以另一项存在为条件。批量入单则是同一请求，冲突时所有新增项一起回滚。
