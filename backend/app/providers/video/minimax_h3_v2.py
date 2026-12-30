"""MiniMax 国内站 H3 V2。仅接收已审理的文字、首尾帧和参考图。"""

from json import dumps
from re import fullmatch
from typing import Any
from urllib.parse import urlsplit

from httpx import HTTPError, Response

from app.core.config import settings
from app.core.ssrf import UnsafeUrlError, validate_public_host
from app.providers.video.base import (
    AdapterContext,
    VideoProvider,
    VideoProviderError,
    VideoSubmitResult,
    VideoTaskStatus,
)
from app.services.llm_usage_service import parse_token_usage
from app.video_registry.core_protocols import MINIMAX_PRESET, MINIMAX_PROFILES


def _invalid(message: str) -> VideoProviderError:
    return VideoProviderError("VIDEO_INPUT_INVALID", message, retryable=False)


def _build_body(request: dict[str, Any]) -> dict[str, Any]:
    model = request.get("remote_model_id")
    profile = next((p for p in MINIMAX_PROFILES if p.remote_model_id == model), None)
    if not profile:
        raise _invalid("未知的 MiniMax H3 模型。")
    prompt = request.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise _invalid("MiniMax 需要非空的文字提示。")
    duration, resolution = request.get("duration_seconds"), request.get("resolution")
    if duration not in profile.durations_seconds or resolution not in profile.resolutions:
        raise _invalid("当前 MiniMax 模型不支持该时长或清晰度，请重新审理。")

    first, last = request.get("first_frame_url"), request.get("last_frame_url")
    refs = request.get("reference_image_urls") or []
    if request.get("source_video_url") or request.get("audio_url"):
        raise _invalid("当前仅支持文字和图片输入。")
    if (last and not first) or (refs and first) or len(refs) > profile.max_reference_images:
        raise _invalid("请检查首尾帧和参考图的角色与数量。")
    if first:
        mode = "first_last_frame_to_video" if last else "first_frame_to_video"
    else:
        mode = "reference_image_to_video" if refs else "text_to_video"
    if request.get("mode") != mode:
        raise _invalid("提交素材与审理模式不符，请重新选择素材。")
    ratio = request.get("aspect_ratio")
    if (first and ratio != "adaptive") or (not first and ratio not in profile.aspect_ratios):
        raise _invalid("当前 MiniMax 生成模式不支持该画幅，请重新审理。")

    content = [{"type": "text", "text": prompt}]
    images = [("first_frame", first), ("last_frame", last)]
    images.extend(("reference_image", url) for url in refs)
    for role, url in images:
        if url is None and role != "reference_image":
            continue
        try:
            parsed = urlsplit(url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username:
                raise ValueError
            validate_public_host(parsed.hostname)
        except (UnsafeUrlError, ValueError, TypeError) as exc:
            raise VideoProviderError(
                "VIDEO_INPUT_UNREACHABLE", "请使用厂商可访问的公网图片地址。", retryable=False
            ) from exc
        content.append({"type": "image_url", "image_url": {"url": url}, "role": role})
    body = {
        "model": model,
        "content": content,
        "duration": duration,
        "resolution": resolution.upper(),
        "ratio": ratio,
        "generate_audio": request.get("generate_audio", True),
    }
    if len(dumps(body, ensure_ascii=False).encode()) > 64_000_000:
        raise _invalid("MiniMax 请求超过 64 MB，请精简输入。")
    return body


def _response(resp: Response, *, submitting: bool) -> dict:
    code = "VIDEO_SUBMISSION_FAILED" if submitting else "VIDEO_POLL_FAILED"
    if not resp.is_success:
        hint = {
            400: "请核对模型与输入参数。",
            401: "请检查 MiniMax 国内站 API Key。",
            402: "请检查 MiniMax 账户余额。",
            403: "请检查模型调用权限。",
            422: "请检查提示词和输入素材是否符合厂商要求。",
            429: "已达到调用限制，请稍后重试。",
        }.get(resp.status_code, "请稍后检查厂商任务状态。")
        raise VideoProviderError(
            code, f"MiniMax 返回 HTTP {resp.status_code}。{hint}", retryable=resp.is_server_error
        )
    try:
        data = resp.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise VideoProviderError(code, "MiniMax 响应不是有效的任务对象。")
    return data


class MiniMaxH3Provider(VideoProvider):
    code = MINIMAX_PRESET.code

    async def _endpoint(self, ctx: AdapterContext) -> str:
        base = ctx.base_url.rstrip("/")
        if base != MINIMAX_PRESET.official_base_url or not ctx.auth.get("api_key"):
            raise _invalid("请检查 MiniMax 国内站地址与 API Key。")
        await self._require_public(base)
        return base

    async def submit(self, request: dict[str, Any], ctx: AdapterContext) -> VideoSubmitResult:
        base = await self._endpoint(ctx)
        if request.get("remote_model_id") != ctx.remote_model_id:
            raise _invalid("MiniMax 通道与审理模型不一致。")
        body = _build_body(request)
        try:
            async with self._client() as client:
                resp = await client.post(
                    base + "/v2/video_generation", json=body, headers=self._headers(ctx)
                )
        except HTTPError as exc:
            raise VideoProviderError("VIDEO_SUBMISSION_FAILED", "提交 MiniMax 任务失败。") from exc
        task_id = _response(resp, submitting=True).get("task_id")
        if not task_id or not fullmatch(r"[a-zA-Z0-9_-]+", str(task_id)):
            raise VideoProviderError("VIDEO_SUBMISSION_FAILED", "MiniMax 未返回有效任务编号。")
        return VideoSubmitResult(provider_task_id=str(task_id))

    async def poll(self, task_id: str, ctx: AdapterContext) -> VideoTaskStatus:
        base = await self._endpoint(ctx)
        if not fullmatch(r"[a-zA-Z0-9_-]+", task_id):
            raise _invalid("MiniMax 任务编号无效。")
        try:
            async with self._client() as client:
                resp = await client.get(
                    f"{base}/v2/query/video_generation/{task_id}", headers=self._headers(ctx)
                )
        except HTTPError as exc:
            raise VideoProviderError("VIDEO_POLL_FAILED", "查询 MiniMax 任务失败。") from exc
        task = _response(resp, submitting=False).get("task")
        if not isinstance(task, dict) or task.get("status") not in (
            "queued",
            "running",
            "succeeded",
            "failed",
            "cancelled",
        ):
            raise VideoProviderError("VIDEO_POLL_FAILED", "MiniMax 未返回有效的任务状态。")
        if "id" in task and str(task["id"]) != task_id:
            raise VideoProviderError("VIDEO_POLL_FAILED", "MiniMax 返回的任务编号不一致。")
        status = task["status"]
        if status == "failed":
            return VideoTaskStatus(
                raw_status=status,
                error_code="PROVIDER_TASK_FAILED",
                error_message=f"MiniMax 生成失败，请在厂商控制台查看任务 {task_id} 的失败原因。",
            )
        url = None
        content = task.get("content")
        if status == "succeeded" and isinstance(content, dict):
            candidate = content.get("url")
            if isinstance(candidate, str) and candidate:
                try:
                    await self._require_public(candidate)
                except VideoProviderError:
                    # 保留已成功的任务状态，禁止无效直链进入 OBS 或返回给用户。
                    pass
                else:
                    url = candidate
        input_tokens, output_tokens, total_tokens = parse_token_usage(task.get("usage"))
        return VideoTaskStatus(
            raw_status=status,
            result_url=url,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        )

    async def fetch_result_url(self, task_id: str, ctx: AdapterContext) -> str | None:
        try:
            return (await self.poll(task_id, ctx)).result_url
        except VideoProviderError:
            return None

    async def download_result(self, task_id: str, ctx: AdapterContext) -> bytes | None:
        url = await self.fetch_result_url(task_id, ctx)
        if not url:
            return None
        # CDN 使用签名地址，绝不携带厂商鉴权头。
        try:
            async with self._client() as client, client.stream("GET", url) as resp:
                if resp.status_code != 200:
                    return None
                data = bytearray()
                async for chunk in resp.aiter_bytes():
                    if len(data) + len(chunk) > settings.video_max_bytes:
                        return None
                    data.extend(chunk)
                return bytes(data) or None
        except HTTPError:
            return None

    async def cancel(self, task_id: str, ctx: AdapterContext) -> bool:
        # 厂商 DELETE 同时用于删除完成记录，无法原子地限定只取消排队任务。
        return False
