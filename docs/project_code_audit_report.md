# Hello World 项目代码体检与问题清单报告

> 面向协作队友整理，内容客观、可直接认领修复。文内所有文件路径均为仓库相对路径。

## 文档说明与审查基线

- **审查分支**：`dev`（合并提交 `542ff27`，已同步并合入最新后端 `backend` `9a88e65` 与最新前端 `frontend-yzx` `0d48f04`）
- **自动化验证基线**（基于合并后的 `dev` 分支实测）：
  - 前端单元测试 `npm run test`：**57 / 57 通过**
  - 前端类型检查 `npx vue-tsc -b --noEmit`：**通过（0 错误）**
  - 后端检查：因当前审查环境无法联网拉取 Python 依赖，建议在本地 `uv` 环境执行 `uv run ruff check .`、`uv run mypy app`、`uv run pytest` 复核。

---

## 一、已落地亮点与近期已修复项

在列问题前先同步好消息，以下能力在最新 `dev` 中已经就位或修复，**无需重复返工**：

1. **核心业务模块已齐备**：`backend/app/api/v1/router.py` 已完整挂载 AI 导演（`director`）、AI 生图（`image_generation`）、剪辑工程（`clip_projects`）、资料库（`library`）、国家文化禁忌词库（`cultural_guidances`）、提示词模板库（`prompt_templates`）、OBS 对象存储以及生图后台 Worker（`backend/app/workers/image_worker.py`）。
2. **全站公开统计字段已补齐**：`backend/app/schemas/site_traffic.py:30-42` 的 `SiteTrafficSummary` 已包含 `total_tokens`、`total_creations`、`creations_breakdown`、`total_users`、`published_works`、`daily_tokens_14d` 等真实指标。
3. **日志脱敏 `%s` 参数漏洞已修复**：`backend/app/core/logging.py:45-62` 的 `SensitiveFilter` 已改为先 `record.getMessage()` 格式化后再脱敏，并清空 `record.args`，防止第三方日志把密钥或签名 URL 重新插回输出。
4. **AI 导演吞错并返回假剧本问题已修复**：提交 `48845b4` 已移除 `frontend/src/services/director.ts` 出错时的预设剧本兜底，并补充了 6 项单测验证错误透传。
5. **新模块安全规范值得推广**：
   - `backend/app/providers/video/minimax_h3_v2.py:190-206`：下载 CDN 视频时不携带厂商 `Authorization` 头、流式校验 `settings.video_max_bytes` 上限、严格校验 HTTP `200`。
   - `backend/app/api/v1/image_generation.py:17-128`：所有写接口均挂载 `Depends(require_csrf)`，上传接口限制了读取上限。旧适配器与老接口可直接参照这两处对齐。

---

## 二、问题总览表（Checklist）

| 编号 | 优先级 | 归属 | 问题摘要 | 主要涉及文件 |
| :--- | :---: | :---: | :--- | :--- |
| [ ] P0-1 | P0 | 后端 | 国家文化禁忌词库缺少管理员校验与 CSRF 防护 | `backend/app/api/v1/cultural_guidances.py` |
| [ ] P0-2 | P0 | 后端 | 提示词模板详情/版本接口未鉴权（IDOR），且全写接口缺 CSRF | `backend/app/api/v1/prompt_templates.py` |
| [ ] P0-3 | P0 | 后端 | 剪辑工程写接口缺少 CSRF 防护 | `backend/app/api/v1/clip_projects.py` |
| [ ] P0-4 | P0 | 联调 | OBS 直传完成回执 `POST /assets/{id}/complete` 契约不匹配（必报 422） | `backend/app/api/v1/assets.py`, `frontend/src/services/libraryApi.ts` |
| [ ] P0-5 | P0 | 联调 | 编辑视频 API 配置必报 405/422 且密钥掩码字段名不一致 | `frontend/src/views/ApiConfigView.vue`, `backend/app/api/v1/video_api_configs.py` |
| [ ] P0-6 | P0 | 后端 | SSRF 漏洞（`generic_async_json_v1`、路径注入、`100.64.0.0/10`）与旧适配器 CDN 密钥泄露 | `backend/app/core/ssrf.py`, `backend/app/providers/video/*.py`, `backend/app/services/video_api_config_service.py` |
| [ ] P1-1 | P1 | 后端 | 退出登录未向浏览器返回清除 Cookie 响应头 | `backend/app/api/v1/auth.py` |
| [ ] P1-2 | P1 | 后端 | 老上传接口 `POST /assets` 无上限全量 `read()`（OOM 风险） | `backend/app/api/v1/assets.py` |
| [ ] P1-3 | P1 | 后端 | Redis 客户端在每次请求中新建与销毁，未复用连接池 | `backend/app/db/redis.py` |
| [ ] P1-4 | P1 | 后端 | 视频任务缺少后台 Worker，且 Redis 轮询锁 TTL 仅 4 秒 | `backend/app/services/video_job_service.py`, `backend/app/workers/` |
| [ ] P1-5 | P1 | 后端 | 资料库接口接收 `cursor` 但未实现分页（恒返 `next_cursor: None`） | `backend/app/api/v1/library.py` |
| [ ] P1-6 | P1 | 后端 | 素材类型检测无音频签名，且图片/视频条件写反 | `backend/app/services/asset_service.py` |
| [ ] P1-7 | P1 | 后端 | 列表 N+1 / `previous_job_id` 未校验归属 / `/readyz` 探活瑕疵 / 未捕获 500 无日志 | `backend/app/services/video_job_service.py`, `backend/app/main.py`, `backend/app/core/errors.py` |
| [ ] P1-8 | P1 | 前端 | 多处资源泄漏（Three.js、`AudioContext`、`pagehide` 监听、Blob `ObjectURL`） | `Perspective3DModal.vue`, `useClipEngine.ts`, `MultiTrackTimeline.vue`, `clipProjectPersistence.ts`, `useFileSystemWorkspace.ts`, `MediaPanel.vue` |
| [ ] P1-9 | P1 | 前端 | 路由守卫/404 缺失、中转确认框默认勾选、引导重复弹出、价格计算/假骨架图、代理默认指线上、导出格式与分割 Bug | `router/index.ts`, `ApiConfigView.vue`, `useOnboarding.ts`, `LandingView.vue`, `vite.config.ts`, `useClipEngine.ts` |
| [ ] P2-1 | P2 | 工程 | 双锁文件、未使用的 `pinia`、残留死文件、超大组件与 GitHub 仓库迁移/默认分支提醒 | `frontend/`, 仓库根目录 |

---

## 三、P0 高危问题（安全漏洞 & 联调必报错）

### P0-1 [后端] 国家文化禁忌词库缺少管理员校验与 CSRF 防护
- **位置**：`backend/app/api/v1/cultural_guidances.py:44-100`
- **现状**：`POST /cultural-guidances` 与 `PUT /cultural-guidances/{code}` 仅依赖 `get_current_user`，未校验管理员身份，也未挂载 `require_csrf`。
- **风险/影响**：任何普通注册用户都可以新增、篡改或关闭全平台的国家负面提示词和文化禁忌配置；同时存在 CSRF 跨站修改风险。
- **修复建议**：参照 `material_library.py` 复用 `get_material_library_admin`（或新增专用管理员依赖），并在两个写接口上添加 `Depends(require_csrf)`。

### P0-2 [后端] 提示词模板接口存在越权读取（IDOR）与写接口缺 CSRF
- **位置**：`backend/app/api/v1/prompt_templates.py:84-192`
- **现状**：
  - `GET /prompt-templates/{template_id}`、`GET /{template_id}/versions`、`GET /{template_id}/versions/{version_num}` 未注入当前用户依赖，也未校验 `scope == "system"` 或 `template.user_id == current_user.id`。
  - 所有写接口（`POST`、`PUT`、`DELETE`、`POST /rollback`）均未挂载 `Depends(require_csrf)`。
- **风险/影响**：任何人只要拿到或猜到 `template_id`，即可未登录读取他人私有模板及全部历史版本；写接口存在 CSRF 风险。
- **修复建议**：
  - 详情与版本查询接口注入 `get_optional_user`（或 `get_current_user`），仅允许读取 `scope == "system"` 或属于当前用户的模板，否则统一返回 404。
  - 所有写接口添加 `Depends(require_csrf)`。

### P0-3 [后端] 剪辑工程写接口缺少 CSRF 防护
- **位置**：`backend/app/api/v1/clip_projects.py:28-101`
- **现状**：`POST /clip-projects`、`PUT /clip-projects/{project_id}`、`DELETE /clip-projects/{project_id}` 均未挂载 `Depends(require_csrf)`。
- **风险/影响**：在基于 Cookie 的会话认证模式下，写操作可能被跨站页面伪造触发。
- **修复建议**：为上述 3 个写接口统一加上 `Depends(require_csrf)`（或直接挂载在路由级/依赖列表中按写方法校验）。

### P0-4 [前后端联调] OBS 直传完成回执契约不匹配（必报 422）
- **位置**：
  - 后端：`backend/app/api/v1/assets.py:42-52`
  - 前端：`frontend/src/services/libraryApi.ts:94-96`
- **现状**：后端 `POST /assets/{asset_id}/complete` 签名中 `req: AssetUploadCompleteRequest` **没有默认值**，FastAPI 会强制要求客户端传 JSON 请求体；而前端 `libraryApi.completeUpload(assetId)` 调用 `request.post(\`/assets/${assetId}/complete\`)` 时未传任何请求体。
- **风险/影响**：剪辑台直传 OBS 完成后回执接口必然返回 `422 Unprocessable Entity`，素材无法转为 `ready`。
- **修复建议**：
  - 后端将参数改为 `req: AssetUploadCompleteRequest = Body(default_factory=AssetUploadCompleteRequest)`（兼容空体）；
  - 前端 `completeUpload` 显式传入 `{}` 或可选的 `{ file_hash }`。

### P0-5 [前后端联调] 编辑视频 API 配置必报 405/422 且密钥掩码字段不一致
- **位置**：
  - 前端：`frontend/src/views/ApiConfigView.vue:294, 429-436`
  - 后端：`backend/app/api/v1/video_api_configs.py:72`、`backend/app/schemas/video_api_config.py:130-135, 184`
- **现状**：
  1. 前端发送 `request.put(\`/video-api-configs/${cfg.id}\`, payload)`，但后端仅支持 `PATCH`（会报 **405**）。
  2. 后端 `VideoApiConfigPatchRequest` 强制要求传入 `expected_version: int`（且 `extra="forbid"`），前端未传（改为 `PATCH` 后也会报 **422**）。
  3. 后端返回密钥掩码字段为 `key_hint_json`，前端 `ApiConfigView.vue:294` 读取的是 `cfg.masked_key`。
- **风险/影响**：用户无法修改已有视频 API 配置名称或更新 API Key；列表中永远只显示写死的 `'••••••••••••••••'`。
- **修复建议**：
  - `ApiConfigView.vue:436` 改为 `request.patch(...)` 并在 `payload` 中带上 `expected_version: cfg.version`；
  - 掩码展示改为读取 `cfg.key_hint_json`（并同步统一 `frontend/src/types/api.ts`）。

### P0-6 [后端] SSRF 漏洞与旧视频适配器 CDN 密钥泄露 / 无上限下载
- **位置**：
  - `backend/app/providers/video/generic_async_json_v1.py:72, 100, 118, 129-140`
  - `backend/app/services/video_api_config_service.py:97`（`_assemble_custom_template`）
  - `backend/app/core/ssrf.py:40-66, 99, 138-152`
  - `backend/app/providers/video/ark_seedance_v1.py:300-315`
  - `backend/app/providers/video/dashscope_async_v1.py:120-134`
  - `backend/app/providers/video/fal_queue_v1.py:134-149`
- **现状**：
  1. **全回显 SSRF**：`generic_async_json_v1.py` 的 `download_result()` 未调用公网 URL 校验，直接拉取接口返回的任意地址并落盘为用户的 `Asset`。
  2. **自定义路径 Authority 注入**：`_assemble_custom_template()` 未要求 `submit_path`/`poll_path` 以 `/` 开头且禁止 `@` 等字符；适配器通过字符串拼接 `ctx.base_url.rstrip("/") + endpoint.path` 构造 URL（例如 `@127.0.0.1:8000/...` 会把原本的 `base_url` 变成 URL 用户名，绕过校验）。
  3. **SSRF 判定缺口**：`ssrf.py` 的 `_is_public_ip()` 逐个判断属性而未使用 `ip.is_global`，会放行 RFC 6598 网段（包含**阿里云 ECS 元数据地址 `100.100.100.200`**）；`normalize_base_url()` 拼接 IPv6 主机名时缺少 `[...]`；且 `check_base_url()` 返回的 `resolved_ip` 在发起请求时未被复用（存在 DNS Rebinding TOCTOU）。
  4. **向第三方 CDN 泄露 API Key + 内存打爆 + 302 误判**：`ark_seedance_v1`、`dashscope_async_v1`、`fal_queue_v1`、`generic_async_json_v1` 四个旧适配器在 `download_result()` 中：
     - 仍然携带 `headers=self._headers(ctx)`（将用户或平台的 `Authorization` 密钥发送给第三方 CDN/对象存储）；
     - 仍然使用 `resp.content` 全量读入内存（无大小限制）；
     - 只判断 `if resp.status_code >= 400:`，遇到 `302` 重定向会把空响应体或 HTML 当作 MP4 保存。
- **修复建议**：
  - 在 `backend/app/providers/video/base.py` 抽取统一的公网安全流式下载辅助函数，严格参照 `minimax_h3_v2.py:190-206`（不带鉴权头、流式限 `settings.video_max_bytes`、校验 HTTP `200`、每次请求前做公网校验），4 个旧适配器统一复用。
  - `_assemble_custom_template` 强制路径以 `/` 开头并禁止 `@`/`..`/空白/scheme，校验拼接后的完整 URL。
  - `ssrf.py` 改为使用 `ip.is_global`（IPv6 解包 `ipv4_mapped`）并保留黑名单地址，修复 IPv6 方括号格式。

---

## 四、P1 稳定性、资源泄漏与体验问题

### P1-1 [后端] 退出登录未向浏览器返回清除 Cookie 响应头
- **位置**：`backend/app/api/v1/auth.py:49-52, 120-144`
- **现状**：`logout` 与 `logout_all` 在注入的 `response` 上调用 `_clear_auth_cookies(response)` 后，又执行了 `return Response(status_code=204)`。在 FastAPI 中直接返回新的 `Response` 实例会丢弃注入 `response` 上的 `Set-Cookie` 头。
- **修复建议**：直接将 `delete_cookie` 调用在要返回的 `Response(status_code=204)` 对象上（或设置 `response.status_code = 204` 并 `return None`），同时透传 `samesite=settings.cookie_samesite, secure=settings.cookie_secure`。

### P1-2 [后端] 老上传接口无上限全量读入内存（OOM 风险）
- **位置**：`backend/app/api/v1/assets.py:79`
- **现状**：`POST /assets` 直接执行 `data = await file.read()`，在校验大小限制前就把整个上传文件读进内存。
- **修复建议**：参照 `backend/app/api/v1/image_generation.py:26` 的做法，按允许上限 `max_bytes + 1` 分块读取，超限立即返回 413。

### P1-3 [后端] Redis 客户端每次请求新建并销毁
- **位置**：`backend/app/db/redis.py:25-31`
- **现状**：`get_redis()` 在每个 HTTP 请求中都调用 `build_redis_client()` 新建连接池并在结束时关闭。
- **修复建议**：在应用 `lifespan` 中初始化并复用全局 `AsyncRedis` 实例（共享连接池），关闭时调用 `await redis.aclose()`。

### P1-4 [后端] 视频任务缺少后台 Worker 与 4 秒轮询锁竞态
- **位置**：`backend/app/workers/`、`backend/app/services/video_job_service.py:337-353, 452-463`
- **现状**：目前仅生图有后台 Worker（`image_worker.py`），视频任务仍完全依赖前端调用 `GET /video-jobs/{job_id}` 被动触发轮询与下载；一旦用户关闭网页，任务停滞且厂商临时直链可能过期。同时 `_acquire_poll_lock()` TTL 仅 4 秒，而轮询与下载耗时可能超过 4 秒，解锁也不校验锁持有者 token。
- **修复建议**：补齐视频任务后台轮询/下载/过期清理 Worker；轮询锁延长 TTL 并改用随机 token + Lua 原子解锁，将下载状态与任务状态解耦。

### P1-5 [后端] 资料库列表接口未实现游标分页
- **位置**：`backend/app/api/v1/library.py:36-97`
- **现状**：接口接收了 `cursor` 参数，但查询时未使用，且固定返回 `{"items": items, "next_cursor": None}`。
- **修复建议**：对齐其他列表接口实现游标分页（多查 1 条判断 `has_more` 并编码 `next_cursor`），否则用户素材超过 20 条后无法翻页查看。

### P1-6 [后端] 素材检测无音频签名且图片/视频条件写反
- **位置**：`backend/app/services/asset_service.py:71-101`
- **现状**：
  - `_detect_kind_mime()` 没有任何音频格式魔数识别，`purpose="audio"` 上传必然失败。
  - 第 97–99 行 `if detected_kind != suggested_kind and not (suggested_kind == "video" and detected_kind == "image"):` 与第 100 行注释（“source_video 也拒绝图片”）相反，允许图片冒充 `source_video` 上传并绕过 Pillow 解码和像素上限校验。
- **修复建议**：修正为 `if detected_kind != suggested_kind:`；补充常见音频魔数检测，或明确对不支持的音频上传返回清晰错误提示。

### P1-7 [后端] 其余可靠性与可观测性问题
- **跨用户引用探测**：`backend/app/services/video_job_service.py:276` 创建任务时直接写入 `command.previous_job_id`，未校验该任务是否存在及归属当前用户（不存在触发 FK 500，他人 ID 可被引用）。
- **探活假延迟与并发竞态**：`backend/app/main.py:95, 109, 121-124` `/readyz` 把 `latency_ms` 硬编码为 `1`，且多个探活请求共用同一个 `.readyz-probe` 文件可能互相删文件误报不可用；建议改为真实计时并使用唯一临时文件名。
- **未捕获 500 不打堆栈日志**：`backend/app/core/errors.py:230-242` 的 `_unhandled_error_handler` 直接返回 JSON 500，未调用 `logger.exception(...)`，排查线上报错困难。

### P1-8 [前端] 多处内存 / GPU / 监听器泄漏
- **Three.js 未完整释放**：`frontend/src/components/Perspective3DModal.vue` 清理时未调用 `controls.dispose()`，未释放场景中 Mesh 的 `geometry`/`material`。
- **`AudioContext` 未关闭**：`frontend/src/composables/useClipEngine.ts` 与 `frontend/src/components/editor/MultiTrackTimeline.vue` 创建的 `AudioContext` 从未调用 `.close()`（多次进出剪辑台可能触发浏览器并发上限导致静音）。
- **`pagehide` 监听泄漏**：`frontend/src/services/clipProjectPersistence.ts:116-149` 注册了匿名 `pagehide` 监听器且 `destroy()` 未移除，`EditorView.vue` 卸载时也未调用 `destroy()`。
- **Blob `ObjectURL` 未回收**：`frontend/src/composables/useFileSystemWorkspace.ts:113` 与 `frontend/src/components/editor/MediaPanel.vue` 创建的 `URL.createObjectURL(...)` 缺少对应的 `URL.revokeObjectURL(...)`。

### P1-9 [前端] 路由、配置页、引导与展示逻辑 Bug
- **路由守卫与 404 兜底缺失**：`frontend/src/router/index.ts` 没有 `router.beforeEach`（`/editor` 的 `meta: { requiresAuth: true }` 未生效），也没有通配 404 路由。
- **API 配置页默认值问题**：`frontend/src/views/ApiConfigView.vue:355, 378` `isLoggedIn` 默认 `true`（短暂展示写死的假用户信息），且第三方中转风险确认框 `relay_risk_accepted` 默认就是 `true`（建议默认 `false` 由用户主动勾选）。
- **新手引导重复弹出**：`frontend/src/onboarding/useOnboarding.ts:49` 在最后一步调用 `finishTour()` 时漏传了 `accountId`，导致登录用户完成引导后标记写进了 `guest` 键，下次进入仍重复弹出。
- **首页价格涨幅与骨架图问题**：
  - `frontend/src/views/LandingView.vue:313`：对比 ¥25.92 与 ¥18.71（差额 `+¥7.21`）文案写的是 `贵 27.8%`（实际是 `7.21/25.92`，应为 `贵 38.5%` = `7.21/18.71`；同区块其余百分比建议一并复核）。
  - `frontend/src/views/LandingView.vue:626-635`：当后端无每日 Token 数据时，用写死的递增数组 `SKELETON_BARS` 贴上真实近 14 天日期，容易误导演示观众（建议明确标注为“暂无数据/示例”或空态）。
- **本地开发代理默认指向线上**：`frontend/vite.config.ts:7` 默认 `apiTarget` 为 `https://hello-world.zerohyh.com/`，本地调试建议默认为 `http://127.0.0.1:8000` 并通过 `.env.local` 按需覆盖。
- **剪辑台导出与片段分割**：`frontend/src/composables/useClipEngine.ts` 实际为实时 `canvas.captureStream` + `MediaRecorder`（非 WebAV 离线合成），切后台标签易掉帧，浏览器不支持 `video/mp4` 时回退 WebM 却仍按 `.mp4` 保存；分割片段逻辑未乘 `playback_rate`。

---

## 五、P2 代码卫生与协作建议

1. **统一前端包管理器锁文件**：`frontend/` 下同时提交了 `package-lock.json` 和 `pnpm-lock.yaml`，建议团队约定只保留一份，防止依赖版本漂移。
2. **清理未使用依赖与死文件**：
   - `pinia` 已安装并在 `main.ts` 注册，但全项目目前 0 个 store。
   - 残留模板/未引用文件：`frontend/src/components/HelloWorld.vue`、`frontend/src/style.css`、`frontend/src/components/tv/FlipStage.vue`、`frontend/src/components/tv/JournalStage.vue`、`frontend/fronend-change.md`。
3. **超大组件后续逐步拆分**：`WorkspaceView.vue`（约 5200+ 行）、`LandingView.vue`（约 2800+ 行）、`Perspective3DModal.vue`（约 1965 行），建议后续迭代时按业务面板拆分组件/composable。
4. **Git 仓库与分支提醒**：
   - 团队目前已统一合流至 `dev` 分支（并已推送到 `origin/dev`），建议后续日常开发在 `dev` 上拉取→小步提交→推送，避免前后端长期分叉。
   - GitHub 默认分支 `main` 目前仍只有 9 月份的 `README.md`，**比赛评审/交付前建议将稳定版 `dev` 同步到 `main`**。
   - 推送时 GitHub 提示仓库地址已迁移至 `https://github.com/Humphrey-lackfaith/hello-world.git`，建议大家择机更新本地 `origin` 地址。
