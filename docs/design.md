# 设计说明 · 节目详情聚合接口（S6-POD-018）

## 1. 请求生命周期

```
GET /api/mini/podcast/episodes/{slug}
  │
  ├─ 1. 读库（应用线程池｜一次查询，selectinload 章节/嘉宾/外链）      ~2–5ms
  │      └─ 命中 soft-deleted / 状态非 published / 不存在 → 404 EPISODE_UNAVAILABLE
  │
  ├─ 2. 并发拉上游（asyncio.gather，共 4 个调用）                      ≤800ms
  │      ├─ /related/activities       800ms 超时
  │      ├─ /related/courses          800ms 超时
  │      ├─ /related/opportunities    800ms 超时
  │      └─ /member/companies?ids=…   800ms 超时（一次批量，不按嘉宾逐个查）
  │
  ├─ 3. Markdown → rich-text 节点 + 净化（纯 CPU，微秒级）
  ├─ 4. 白名单序列化 + 联系字段自检（命中则打 critical 日志）
  └─ 5. 返回 200
```

**为什么读库走线程池**：SQLAlchemy 的同步 Session 会阻塞事件循环，而详情页的首屏时间
直接决定小程序体验。读库放在 `run_in_threadpool`，后续上游调用才是真异步、可并发超时。

**为什么先读库再拉上游**：先在库里判掉 404，异常状态不必浪费一次上游调用；
同时读库很快，不会把上游的并发窗口往后推。

## 2. 超时与降级

| 上游 | 超时 | 超时后果 | 主体是否受影响 |
| --- | --- | --- | --- |
| 活动 | 800ms | 该块为空 | 否 |
| 课程 | 800ms | 该块为空 | 否 |
| 商机 | 800ms | 该块为空 | 否 |
| 会员企业 | 800ms | `guests[].company = null` | 否（嘉宾姓名/头衔仍在） |

- 四个调用**并发**发出，所以最坏耗时 ≈ 800ms，而不是 4×800ms；验收 3 要求「上游慢 2 秒时仍 1 秒内返回」，
  实测 2s 上游下详情 873ms（见 `evidence/live-smoke.txt`）。
- 超时实现是 `asyncio.timeout()` 包住整次调用（建连+读+解析），同时把 httpx 自身超时设为同值。
  只依赖 httpx 的 read timeout 不够：它不覆盖建连与解析，也依赖底层 transport。
- **不重试**。详情页不是后台任务，重试只会把首屏拖过 1 秒；上游恢复后下一次请求自然正常。
- 失败一律「少一块」，绝不 5xx：推荐位挂掉不能让整页白屏。

## 3. Markdown → rich-text

小程序 `rich-text` 接受 `[{type:"node", name, attrs, children:[{type:"text", text}]}]`。
服务端把编辑后台填的 Markdown 转成这个结构，而不是让小程序端自己解析（避免各端不一致）。

支持的块：`h1–h6`、`p`、`ul/ol/li`、`blockquote`、`pre/code`、`hr`、`img`、`a`。
支持的行内：`**粗体**`、`*斜体*`、`` `代码` ``、`[文字](url)`、`![alt](src)`。

净化规则（与 `tests/test_rich_text.py` 一一对应）：

| 输入 | 处理 | 原因 |
| --- | --- | --- |
| `<script>` / `<style>` / `<iframe>` / `<object>` / `<embed>` / `<form>` / `<svg>` / `<math>` | 整段（含内容）删除 | 注入与越权加载 |
| 其它行内 HTML 标签 | 标签转义成文本，不生成节点 | 只认 Markdown，节点集可控 |
| `onclick` / `onload` 等 `on*` 属性 | 在转义前摘掉 | 事件属性在 rich-text 里无意义且危险 |
| `javascript:` / `data:` / `vbscript:` URL | 摘掉，链接降级为纯文本 | 协议白名单只有 http/https 与站内相对路径 |
| 外链图片（域名不在 `PODCAST_IMAGE_HOSTS`） | 丢弃图片节点，保留 alt 文本 | 小程序只能加载配置过的域名，外链图必然裂图 |
| 代码围栏内的 `<script>` | 保留为文本 | 它是被展示的样例，不是会被执行的 HTML |

转换结果还有一道 `find_unsafe()` 自检：任何危险节点/事件属性/非法 URL 都会打 `critical` 日志，
序列化层再叠一层 `scan_contact_leaks()`，两道都是「宁可少字段也不外泄」的兜底。

## 4. 白名单序列化

`app/serializers.py` 里没有任何 `del payload["phone"]` 之类的「删字段」写法，而是**只挑白名单键重新组装对象**：

- 嘉宾：`display_name`、`job_title`、`role`、`company`
- 企业：`id`、`short_name`、`logo_url`、`capability_tags`（最多 5 个）、`certification_level`

这样上游以后新增任何 `contact_*`、`owner_*` 字段都不会漏出；`CONTACT_FIELD_NAMES` 里列了 20 个历史命名，
运行期递归扫描响应体，出现即打 `critical`。

## 5. 数据模型

| 表 | 关键列 | 说明 |
| --- | --- | --- |
| `podcast_episode` | `slug`(唯一)、`status`、`summary_markdown`、`play_mode`、`stream_object_key`、`embed_*` | 一集节目；状态 `draft/published/unpublished/archived` |
| `podcast_chapter` | `episode_id`、`start_sec`、`title`、`position` | 章节按 `position` 排序 |
| `podcast_guest` | `episode_id`、`company_id`、`display_name`、`job_title`、`role` | 本库不存企业联系方式，只存 `company_id` |
| `podcast_external_link` | `episode_id`、`platform`、`url`、`position` | 各播客平台收听链接 |

四张表都带 `id(UUID)/org_id/site_id/created_at/created_by/updated_at/deleted_at`，
`slug` 唯一索引，`episode_id`、`org_id`、`site_id`、`status` 建普通索引。
迁移：`alembic/versions/20261206_0001_podcast_episode.py`（可 upgrade/downgrade）。

## 6. 错误语义

| HTTP | code | 触发条件 |
| --- | --- | --- |
| 404 | `EPISODE_UNAVAILABLE` | 未发布 / 已下架 / 已归档 / 不存在 / 已软删除 |
| 404 | `EPISODE_UNAVAILABLE` | `/stream` 遇到非 `self_hosted` 或无媒体键 |
| 422 | `INVALID_REQUEST` | 路径/查询参数不合法（FastAPI 校验） |
| 500 | `INTERNAL_ERROR` | 未预期异常 |

「不存在」与「存在但没上架」**共用同一个 code 和同一句话**，避免通过错误码探测上线计划；
404 响应体里不含标题、slug 等任何节目内容（有测试）。

## 7. 可观测

- `StubClient.stats` 记录每次上游调用的来源、耗时、结果、失败原因（timeout / http_error / bad_json）；
- 降级时打 `WARNING`：`upstream degraded source=… elapsed_ms=… reason=… timeout_ms=…`；
- 白名单/净化自检命中时打 `CRITICAL`，便于接告警；
- `/healthz` 供负载均衡探活。

## 8. 二期可扩展点

- 点赞/收藏/播放进度：新增写接口，复用同一套 `org_id/site_id` 与白名单序列化；
- 推荐位排序策略：目前按 `start_at, id` 稳定排序，替换为运营权重时只需改 `fetch_related_items()` 的排序键；
- 多站点：网关注入 `site_id` 后，把 `load_episode_snapshot()` 的 where 条件加上即可；
- 摘要缓存：rich-text 转换是纯函数，可按 `(slug, updated_at)` 做 Redis 缓存，本单未加避免与缓存工单冲突。
