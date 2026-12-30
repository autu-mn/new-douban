# 基于 PostgreSQL 的新豆瓣

数据库课程大作业二。访客可以浏览、搜索和按标签筛选电影与图书；登录用户可以标记状态、打分、写短评、管理片单或书单、给他人短评点赞，并关注其他用户、查看动态。所有业务数据存储在 PostgreSQL 中。

## 环境要求

| 软件 | 版本 | 说明 |
|------|------|------|
| Python | 3.11 或以上 | 开发时使用 3.11.9 |
| PostgreSQL | 14 或以上 | 开发时使用 14.24。需要服务端工具 `initdb`、`pg_ctl`，只有图形客户端不够 |

## 快速开始

以下命令均在 Windows PowerShell 中执行，并在包含本文件和 `schema.sql` 的目录运行。

**1. 确认 PostgreSQL 命令可用**

```powershell
$env:Path = "C:\Program Files\PostgreSQL\14\bin;" + $env:Path
pg_ctl --version
initdb --version
```

**2. 安装依赖**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

若终端不允许激活脚本，后续命令里的 `python` 都换成 `.\.venv\Scripts\python.exe`。

**3. 从空库导入样本并启动**

```powershell
python -B -X utf8 scripts/local_pg.py init
python -B -X utf8 scripts/import_batch.py
python -B -X utf8 scripts/import_batch.py --check
python -B -X utf8 scripts/enrich.py --apply
python -B -X utf8 scripts/import_media.py
python -B -X utf8 scripts/setup_api.py
python -B -X utf8 -m uvicorn backend.site:app --host 127.0.0.1 --port 8000
```

- 网页：<http://127.0.0.1:8000/>
- 健康检查：<http://127.0.0.1:8000/api/v1/health>
- 关系图：<http://127.0.0.1:8000/relations>
- 接口文档：<http://127.0.0.1:8000/docs>

首次导入后作品数为 100，搜索“活着”得到 2 条，高分榜为空。自己注册并打出第一张票后，榜单才会出现记录。

**4. 生成演示数据（可选）**

另开一个终端：

```powershell
python -B -X utf8 demo/site_run.py
```

等待启动完成后访问 <http://127.0.0.1:8018/>。演示库会写入 8 个模拟账号和 502 张票，退出后清除。演示账号：

| 账号 | 说明 |
|------|------|
| `demo0` | 昵称林溪，密码 `Linxi2026!`，仅用于本次演示库 |
| 自行注册 | 持久库没有预置账号，可直接注册体验 |

## 运行测试

测试自行创建临时 PostgreSQL 集群，不会改写正在运行的项目库。

```powershell
python -B -X utf8 -m pytest tests -q -p no:cacheprovider --tb=short
```

当前结果：45 个测试全部通过。底层约束与并发脚本、浏览器联调见 [测试用例](docs/test_cases.md)。

## 目录结构

```
backend/          FastAPI 接口、登录会话、检索、评分、社区
frontend/         原生 HTML、CSS、JavaScript
scripts/          采集、清洗、导入、授权
schema.sql        建表、约束、视图、触发器
design/           权限 SQL、关系图、图片来源
private/clean/    清洗后的作品、短评和署名
private/artwork/  本地封面
demo/             演示库初始化与浏览器检查
tests/            自动测试
docs/             文档（见下表）
```

## 文档

| 文档 | 内容 |
|------|------|
| [项目完成报告](docs/report.md) | 总结报告：目标、设计、AI 使用过程、测试结果、问题与解决 |
| [数据库设计](docs/database_design.md) | 表、字段、约束、索引、统计方法和设计理由 |
| [数据来源](docs/data_sources.md) | 公开页采集、清洗规则和入库核对 |
| [API 说明](docs/api.md) | 全部 38 个接口 |
| [测试用例](docs/test_cases.md) | 七类用例、步骤、输入、预期和实际结果 |
| [AI 使用日志](docs/AI使用日志.md) | 每次使用 AI 的提示词、结果与修改 |
