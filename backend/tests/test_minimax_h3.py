"""MiniMax 国内站 V2 合约和画布集成测试，不连接真实厂商。"""

from io import BytesIO
from json import loads

from app.core.config import settings
from app.core.errors import AppError
from app.core.ssrf import check_base_url, validate_public_host
from app.providers.video import get_video_provider
from app.providers.video.base import AdapterContext, VideoProviderError
from app.providers.video.minimax_h3_v2 import MiniMaxH3Provider, _build_body
from app.schemas.agent import VideoBrief
from app.schemas.video_api_config import VideoApiConfigBase
from app.services.video_generation_policy import (
    GenerationTarget,
    propose_settings,
    validate_settings,
)
from app.services.video_verification_service import _validate_constraints
from app.video_registry.registry import get_profile
from httpx import AsyncClient, MockTransport, Response
from PIL import Image
from pytest import fixture, mark, raises

from test_canvas import ControlledProvider, create_project
from test_model_bound_review import config, confirm, prepare, save, submit

BASE = "https://api.minimax.cn"
VIDEO = "https://cdn.example.com/video.mp4?signature=test"
PIC = "https://cdn.example.com/first.png"
PROTOCOL = "minimax_h3_v2"
CTX = AdapterContext(BASE, {"api_key": "test-key"}, {}, "MiniMax-H3")
REQUEST = {
    "remote_model_id": "MiniMax-H3",
    "duration_seconds": 5,
    "resolution": "2K",
    "aspect_ratio": "16:9",
    "mode": "text_to_video",
    "prompt": "瓷器",
}


@fixture(autouse=True)
def offline(monkeypatch):
    def resolver(host):
        return ["127.0.0.1"] if host == "localhost" else ["1.1.1.1"]

    monkeypatch.setattr(
        "app.providers.video.base.check_base_url", lambda url: check_base_url(url, resolver)
    )
    monkeypatch.setattr(
        "app.providers.video.minimax_h3_v2.validate_public_host",
        lambda host: validate_public_host(host, resolver),
    )
    monkeypatch.setattr(settings, "video_provider", PROTOCOL)


def mock_http(monkeypatch, handler):
    monkeypatch.setattr(
        MiniMaxH3Provider, "_client", lambda self: AsyncClient(transport=MockTransport(handler))
    )


@mark.parametrize(
    ("model", "minimum", "resolution"),
    [
        ("MiniMax-H3", 4, "2K"),
        ("MiniMax-H3-Lite", 4, "480p"),
        ("MiniMax-H3-Highspeed", 4, "768p"),
        ("MiniMax-H3-Max", 5, "768p"),
    ],
)
def test_model_rules_and_wire(model, minimum, resolution):
    profile = get_profile(PROTOCOL, model.lower())
    assert profile.remote_model_id == model
    assert profile.durations_seconds == tuple(range(minimum, 16))
    assert profile.resolutions == (("768p", "2K") if model == "MiniMax-H3" else ("480p", "768p"))
    target = GenerationTarget({}, model, profile)
    spec = VideoBrief(mode="text_to_video")
    requested = {"duration_seconds": minimum, "resolution": resolution, "generate_audio": False}
    assert propose_settings(target, spec, {**requested, "duration_seconds": minimum - 1})["issues"]
    prepared = propose_settings(target, spec, requested)
    assert not prepared["issues"]
    validate_settings(target, spec, prepared["settings"], prepared["wire"])
    body = _build_body({**REQUEST, **prepared["wire"], "remote_model_id": model})
    assert body == {
        "model": model,
        "content": [{"type": "text", "text": "瓷器"}],
        "ratio": "16:9",
        "resolution": resolution.upper(),
        "duration": minimum,
        "generate_audio": False,
    }


@mark.parametrize(
    ("mode", "ids", "urls", "roles"),
    [
        (
            "first_frame_to_video",
            {"first_frame_asset_id": "a"},
            {"first_frame_url": PIC},
            ["first_frame"],
        ),
        (
            "first_last_frame_to_video",
            {"first_frame_asset_id": "a", "last_frame_asset_id": "b"},
            {"first_frame_url": PIC, "last_frame_url": PIC + "?end"},
            ["first_frame", "last_frame"],
        ),
        (
            "reference_image_to_video",
            {"reference_asset_ids": list("123456789")},
            {"reference_image_urls": [PIC + f"?{n}" for n in range(9)]},
            ["reference_image"] * 9,
        ),
    ],
)
def test_image_roles_and_ratio(mode, ids, urls, roles):
    target = GenerationTarget({}, "MiniMax", get_profile(PROTOCOL, "minimax-h3-lite"))
    spec = VideoBrief(mode=mode, **ids)
    prepared = propose_settings(target, spec, {"duration_seconds": 15, "resolution": "768p"})
    assert not prepared["issues"]
    validate_settings(target, spec, prepared["settings"], prepared["wire"])
    body = _build_body(
        {**REQUEST, **prepared["wire"], "remote_model_id": "MiniMax-H3-Lite", "mode": mode, **urls}
    )
    assert body["ratio"] == ("adaptive" if "first_frame" in roles else "16:9")
    assert [item["role"] for item in body["content"][1:]] == roles
    assert body["content"][1]["image_url"]["url"].startswith(PIC)


@mark.parametrize(
    "bad",
    [
        {"resolution": "480p"},
        {"prompt": " "},
        {"aspect_ratio": "adaptive"},
        {"first_frame_url": PIC, "reference_image_urls": [PIC]},
        {"last_frame_url": PIC},
        {"reference_image_urls": [PIC] * 10},
        {"audio_url": PIC},
        {"source_video_url": VIDEO},
        {
            "mode": "first_frame_to_video",
            "first_frame_url": "https://localhost/a",
            "aspect_ratio": "adaptive",
        },
    ],
)
def test_reject_invalid_request(bad):
    with raises(VideoProviderError):
        _build_body({**REQUEST, **bad})


@mark.parametrize(
    "bad",
    [
        {"base_url": "https://other.example.com"},
        {"source_type": "relay"},
        {"auth": {"api_key": "  "}},
        {"template_mode": "custom"},
        {"capability_profile_code": "minimax-h3-max"},
        {"remote_model_id": "unknown"},
    ],
)
def test_configuration_guard(bad):
    payload = VideoApiConfigBase(
        **{
            "protocol_code": PROTOCOL,
            "source_type": "official",
            "remote_model_id": "MiniMax-H3",
            "auth": CTX.auth,
            **bad,
        }
    )
    with raises(AppError):
        _validate_constraints(payload)


@mark.parametrize(
    ("mode", "roles"),
    [
        ("text_to_video", []),
        ("first_frame_to_video", ["first_frame"]),
        ("first_last_frame_to_video", ["first_frame", "last_frame"]),
        ("reference_image_to_video", ["reference_image"] * 9),
    ],
)
async def test_canvas_byok_to_download(client, monkeypatch, mode, roles):
    cid, headers, document = await create_project(client)
    presets = (await client.get("/api/v1/video-api-presets")).json()["items"]
    preset = next(p for p in presets if p["code"] == PROTOCOL)
    assert preset["official_base_url"] == BASE and not preset["template_required"]
    profiles = (
        await client.get("/api/v1/video-model-profiles", params={"protocol_code": PROTOCOL})
    ).json()["items"]
    assert len(profiles) == 4 and all(p["max_reference_images"] == 9 for p in profiles)
    cfg = await config(client, headers, "minimax-h3", PROTOCOL)
    current = (await client.get(f"/api/v1/conversations/{cid}/project")).json()
    monkeypatch.setattr(settings, "app_base_url", "https://canvas.example.com")
    if roles:
        for i in range(len(roles)):
            data = BytesIO()
            Image.new("RGB", (256, 256), (i, 0, 0)).save(data, format="PNG")
            upload = await client.post(
                "/api/v1/assets",
                headers=headers,
                files={"file": (f"input{i}.png", data.getvalue(), "image/png")},
                data={"purpose": "reference"},
            )
            assert upload.status_code == 201, upload.text
            aid = upload.json()["id"]
            document["nodes"].append(
                {
                    "id": f"pic{i}",
                    "type": "image",
                    "title": f"图{i}",
                    "x": i * 20,
                    "y": 0,
                    "asset_id": aid,
                    "url": f"/api/v1/assets/{aid}/content",
                }
            )
            document["connections"].append({"id": f"c{i}", "from": "target", "to": f"pic{i}"})
        current = await save(client, cid, headers, current, document)
    monkeypatch.setattr(
        "app.services.agent_service.get_vision_provider", lambda: ControlledProvider()
    )
    monkeypatch.setattr(
        "app.services.agent_service.get_text_provider", lambda: ControlledProvider()
    )
    project = await prepare(
        client,
        cid,
        headers,
        current,
        api_config_id=cfg["id"],
        resolution="2K",
        duration_seconds=5,
        mode=mode,
    )
    assert project["canvas_data"]["generation_review"]["status"] == "ready"
    assert (await confirm(client, cid, headers, project)).status_code == 200
    calls = []

    def handler(req):
        calls.append(str(req.url))
        if str(req.url) == VIDEO:
            assert "authorization" not in req.headers
            return Response(200, content=b"video")
        assert req.headers["authorization"] == "Bearer test-key"
        if req.method == "POST":
            assert str(req.url) == BASE + "/v2/video_generation"
            body = loads(req.content)
            assert body["content"][0] == {"type": "text", "text": project["compiled_prompt"]}
            images = body["content"][1:]
            assert [item["role"] for item in images] == roles
            assert all(
                item["image_url"]["url"].startswith(
                    "https://canvas.example.com/api/v1/provider-assets/"
                )
                for item in images
            )
            assert body["resolution"] == "2K" and body["generate_audio"] is True
            return Response(200, json={"task_id": "123"})
        assert str(req.url) == BASE + "/v2/query/video_generation/123"
        return Response(
            200,
            json={
                "task": {
                    "id": "123",
                    "status": "succeeded",
                    "content": {"url": VIDEO},
                    "usage": {"total_tokens": 12, "prompt_tokens": 4, "completion_tokens": 8},
                }
            },
        )

    mock_http(monkeypatch, handler)
    result = await submit(client, cid, headers, project)
    assert result.status_code == 202, result.text
    job = result.json()
    assert job["status"] == "queued", job
    polled = await client.get(f"/api/v1/video-jobs/{job['id']}")
    assert polled.json()["status"] == "succeeded", polled.text
    assert polled.json()["download_status"] == "stored", polled.text
    assert VIDEO in calls


@mark.parametrize("status", ["queued", "running", "cancelled", "failed", "succeeded"])
async def test_status_and_unsafe_direct_link(monkeypatch, status):
    mock_http(
        monkeypatch,
        lambda _: Response(
            200,
            json={
                "task": {
                    "status": status,
                    "content": {"url": "https://localhost/out.mp4"},
                    "usage": {"prompt_tokens": 4, "completion_tokens": 8},
                }
            },
        ),
    )
    provider = get_video_provider(PROTOCOL)
    result = await provider.poll("123", CTX)
    assert result.raw_status == status and result.result_url is None
    if status == "failed":
        assert result.error_code == "PROVIDER_TASK_FAILED"
    elif status == "succeeded":
        assert (result.input_tokens, result.output_tokens) == (4, 8)
        assert result.total_tokens is None  # 厂商未提供汇总值
    assert await provider.cancel("123", CTX) is False


@mark.parametrize("code", [401, 402, 422, 429, 500])
async def test_http_failure_does_not_echo_credentials(monkeypatch, code):
    mock_http(monkeypatch, lambda _: Response(code, json={"error": {"message": "test-key"}}))
    with raises(VideoProviderError) as err:
        await MiniMaxH3Provider().submit(REQUEST, CTX)
    assert "test-key" not in err.value.message
    assert err.value.retryable == (code >= 500)
