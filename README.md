# 会员空间平台 · 创始人播客栏目 · 节目详情聚合接口（S6-POD-018）

小程序端「节目详情」页一次取数所需的后端实现：基本信息、rich-text 摘要、章节、嘉宾卡（含会员企业摘要）、
相关推荐、合作披露、播放信息、外部收听链接。

- 工单：`S6-POD-018`（Stage vi 陪跑与二期第一批 / 模块：创始人播客栏目）
- 范围：只读接口，不含后台编辑、上传与转码
- 技术栈：Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16（本机 SQLite 可跑演示）
- 依赖工单：S2-CRM（会员数据模块）——本仓库用接口桩，契约见下文「对接点」

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/mini/podcast/episodes/{slug}` | 详情聚合（本单主体） |
| GET | `/api/mini/podcast/episodes/{slug}/stream` | `self_hosted` 播放地址，302 到现签的媒体地址（300s 有效） |
| GET | `/api/stubs/related/{activities,courses,opportunities}` | 上游接口桩（联调用，上线指向真实网关） |
| GET | `/api/stubs/member/companies?ids=` | 会员模块接口桩（故意带联系字段，用于白名单回归） |
| GET | `/healthz` | 存活探针 |
| GET | `/openapi.json` | OpenAPI 3.1（同时导出 `docs/openapi.json`） |

响应结构（省略细节）：

```json
{
  "slug": "ep-042-supply-chain-2026",
  "title": "…", "subtitle": "…", "cover_url": "…",
  "channel": {"id": "ch-founder-talk", "name": "创始人播客"},
  "duration_sec": 2634, "published_at": "2026-11-18T10:00:00+08:00",
  "summary": [{"type": "node", "name": "p", "attrs": {}, "children": [{"type": "text", "text": "…"}]}],
  "chapters": [{"start_sec": 312, "title": "…"}],
  "guests": [{"display_name": "…", "job_title": "…", "role": "…",
              "company": {"id": "co-1001", "short_name": "…", "logo_url": "…",
                          "capability_tags": ["…"], "certification_level": "A"}}],
  "related_items": [{"type": "activity", "id": "act-2001", "title": "…", "status": "registration_open",
                     "start_at": "…", "url_path": "/activities/act-2001"}],
  "disclosure": "…",
  "play": {"mode": "self_hosted", "stream_path": "/api/mini/podcast/episodes/{slug}/stream",
           "stream_expires_in_sec": 300},
  "external_links": [{"platform": "小宇宙", "url": "…"}]
}
```

`play.mode = external_embed` 时是
`{"mode": "external_embed", "platform": "小宇宙", "external_url": "…"}`。

几条固定规则：

- `related_items` 最多 6 条：可用候选多于 6 时按 `(start_at, id)` 排序后截断，第 7 条起直接丢弃（`tests/test_related_timeout.py::test_related_items_are_truncated_to_six`）；
- 嘉宾企业 `capability_tags` 最多 5 个，上游给 6 个也只回 5 个（`tests/test_serializer_whitelist.py::test_capability_tags_six_inputs_five_outputs`）；
- `guests[].company` 在上游超时/缺数据时为 `null`，嘉宾姓名与头衔照常返回；
- 404 一律 `code=EPISODE_UNAVAILABLE`，响应体不含标题、slug 等节目内容。

## 跑起来

```bash
python -m pip install -r requirements-dev.txt

# 1) 演示（SQLite，最省事）
export PODCAST_DATABASE_URL=sqlite:///./var/demo.db
python scripts/seed_demo.py                     # 灌 5 集虚构节目
uvicorn app.main:app --port 8080

# 2) 生产形态（PostgreSQL 16 + Alembic）
export PODCAST_DATABASE_URL=postgresql+psycopg://podcast@127.0.0.1:5432/podcast
python -m alembic upgrade head
python scripts/seed_demo.py --keep               # 可选：灌演示数据
uvicorn app.main:app --port 8080
```

环境变量（全部只从环境变量读，无硬编码密钥）：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `PODCAST_DATABASE_URL` | `sqlite:///./var/podcast.db` | 数据库地址；生产为 `postgresql+psycopg://…` |
| `PODCAST_STUB_BASE_URL` | `http://127.0.0.1:8000/api/stubs` | 上游网关根地址，上线指向真实网关 |
| `PODCAST_RELATED_TIMEOUT_MS` | `800` | 相关推荐每个上游的单次超时 |
| `PODCAST_MEMBER_TIMEOUT_MS` | `800` | 会员模块（企业摘要）的单次超时 |
| `PODCAST_RELATED_LIMIT` | `6` | 推荐条数上限 |
| `PODCAST_IMAGE_HOSTS` | `cdn.example-podcast.test,img.example-podcast.test` | rich-text 允许加载的图片域名 |
| `PODCAST_STREAM_BASE_URL` | `https://media.example-podcast.test/podcast` | 媒体存储前缀 |
| `PODCAST_STREAM_SIGN_SECRET` | 空 | 设置后 `/stream` 会对地址做 HMAC 签名 |
| `PODCAST_RELATED_STUB_DELAY_MS` / `PODCAST_MEMBER_STUB_DELAY_MS` | `0` | 仅联调：让接口桩人为变慢，用于演示超时降级 |

## 测试

```bash
python -m pytest                 # 71 passed, 2 skipped
```

- 行为用例跑 SQLite（每个用例一套干净库）；
- `tests/test_pg_schema.py` 在**真 PostgreSQL 16** 上跑 `alembic upgrade head → 接口 200/404 → downgrade base`，
  没设置 `PODCAST_TEST_PG_DSN` 时自动跳过：

```bash
export PODCAST_TEST_PG_DSN=postgresql+psycopg://postgres@127.0.0.1:55433/podcast
python -m pytest                 # 73 passed
python scripts/record_pg.py      # 只跑 PG 用例并写 evidence/pg-integration.txt
```

真起 uvicorn 的冒烟（两轮：正常上游 / 上游慢 2 秒）：

```bash
python scripts/smoke_live.py --out evidence/live-smoke.txt
```

## 证据

| 文件 | 内容 |
| --- | --- |
| `evidence/tests.txt` | `python -m pytest` 完整输出（73 passed，含 2 个真 PostgreSQL 用例） |
| `evidence/live-smoke.txt` | 真起 uvicorn 的两轮 HTTP 冒烟：正常 82ms / 上游慢 2s 时 873ms 且 `related_items=[]`，含三个上游逐条降级日志 |
| `evidence/pg-integration.txt` | 真 PostgreSQL 16.9 上的迁移 + 端到端 + 唯一索引用例 |
| `docs/openapi.json` | 导出的 OpenAPI（`tests/test_openapi.py` 会校验它与代码一致） |
| `fixtures/*.json` | 虚构演示数据（域名全部 `.test`，企业名一律「示例…」） |

### 实测摘要（摘录，完整输出见上面几个文件）

```
$ python -m pytest
============================= 73 passed in 10.38s =============================

$ python scripts/smoke_live.py     # 第 2 轮：接口桩被调成慢 2 秒
  接口桩 related/activities       status=200 elapsed=2018ms
  接口桩 related/courses          status=200 elapsed=2018ms
  接口桩 related/opportunities    status=200 elapsed=2005ms
GET 详情            status=200 elapsed=873ms
  related_items   = []
  服务端降级日志（3 条，逐上游）:
    upstream degraded source=/related/activities elapsed_ms=809 reason=timeout timeout_ms=800
    upstream degraded source=/related/courses elapsed_ms=807 reason=timeout timeout_ms=800
    upstream degraded source=/related/opportunities elapsed_ms=806 reason=timeout timeout_ms=800
```

`/stream` 的签名规则：`{PODCAST_STREAM_BASE_URL}/{stream_object_key}?exp=<unix 秒>&sig=<hmac>`，
`exp = 当前时间 + 300s`，`sig = HMAC-SHA256(PODCAST_STREAM_SIGN_SECRET, "{object_key}:{exp}")` 前 32 位十六进制；
未设置密钥时不带 `sig`（仅本机演示）。

## 对接点（上线前要和谁对齐什么）

1. **会员数据模块（S2-CRM）**：`GET {PODCAST_STUB_BASE_URL}/member/companies?ids=co-1,co-2` →
   `{"items": [{"id", "short_name", "logo_url", "capability_tags", "certification_level", …}]}`。
   上游可以带 `phone/mobile/wechat/email/contact_person`，本服务**只用白名单键组装响应**，
   并有 `tests/test_serializer_whitelist.py` 常驻回归。企业摘要缺失/超时不报错，`company` 为 `null`。
2. **活动 / 课程 / 商机**：`/related/activities`、`/related/courses`、`/related/opportunities` 各返回
   `{"items": [{"id", "title", "status", "start_at", "url_path"}]}`。状态枚举：
   活动 `published|registration_open|…`、课程 `public|enrolling|…`、商机 `public|…`；
   本服务只保留上面这些状态，其余丢弃。上线时把 `PODCAST_STUB_BASE_URL` 指向真实网关即可，客户端代码不改。
3. **对象存储 / CDN**：`self_hosted` 节目只需给出 `stream_object_key`；播放地址由 `/stream` 现签，
   对接时替换 `_sign_stream_url()`（`app/api/episodes.py`）为客户的鉴权方式。
4. **富文本图片域名**：小程序 `rich-text` 只能加载小程序后台配置过的域名，
   因此 `PODCAST_IMAGE_HOSTS` 必须与客户 CDN 域名保持一致，否则正文图片会被服务端剔除（保留 alt 文本）。
5. **org/site 上下文**：本单接口按 `slug` 唯一取数，`org_id`/`site_id` 已在表上建索引；
   多站点场景由网关把 `site_id` 注入为查询条件（本单未加，避免与其它工单的参数约定冲突）。

## 与统一技术约定的对应

- 业务表统一含 `id(UUID)/org_id/site_id/created_at/created_by/updated_at/deleted_at`，查询一律带 `deleted_at IS NULL`；
- 金额一律「分」：本单不含金额字段（如后续加付费节目，`price_cents` 用整数）；
- 配置与密钥只从环境变量读取，仓库内无任何密钥；
- 未引入任何向境外发送数据的第三方 SDK；唯一外呼是内部网关与对象存储；
- 依赖工单未就绪 → 用 `app/services/stubs.py` 接口桩先行，契约写死并可执行；
- 交付物中不含客户名称，演示数据全部虚构。

## 目录

```
app/                FastAPI 应用（api/ 路由，services/ 上游客户端与聚合，rich_text.py 转换与净化）
alembic/            迁移（20261206_0001 建 4 张表）
fixtures/           虚构演示数据
scripts/            灌数据、导出 OpenAPI、真 HTTP 冒烟、测试与 PG 证据
tests/              73 个用例（4 条验收逐条覆盖）
docs/openapi.json   导出的 OpenAPI 契约
evidence/           跑出来的证据
```
