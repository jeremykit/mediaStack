"""测试：点播详情页「播放地址复制」功能（管理员专属）。

对应需求文档 2.5 节「播放地址复制功能（管理员）」：
- 按钮仅管理员登录后可见，访客不可见；
- 复制 HLS/M3U8 播放流的绝对地址（纯音频文件为音频直链）；
- 复制成功/失败给出提示，非安全上下文降级为文本域复制。

前端无浏览器测试框架，故与 test_nginx_upload_limit.py 一致，
以源码静态契约断言保证功能不被后续改动意外移除。
"""
import re

import pytest

from conftest import REPO_ROOT

VIDEO_DETAIL = REPO_ROOT / "frontend" / "src" / "views" / "VideoDetail.vue"
VIDEOS_API = REPO_ROOT / "frontend" / "src" / "api" / "videos.ts"
VIDEO_SCHEMA = REPO_ROOT / "backend" / "app" / "schemas" / "video.py"
REQUIREMENTS = REPO_ROOT / "docs" / "requirements.md"


@pytest.fixture(scope="module")
def detail() -> str:
    assert VIDEO_DETAIL.exists(), f"视频详情页不存在: {VIDEO_DETAIL}"
    return VIDEO_DETAIL.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def copy_block(detail: str) -> str:
    """提取模板中「播放地址复制」区块（到下一个注释前）。"""
    match = re.search(
        r"<!-- Play URL Copy \(admin only\) -->(.*?)<!--", detail, re.DOTALL
    )
    assert match, "未找到播放地址复制区块"
    return match.group(1)


def test_video_detail_exists():
    """视频详情页文件必须存在。"""
    assert VIDEO_DETAIL.exists()


def test_copy_button_admin_only(copy_block: str):
    """复制区块必须挂在 authStore.isLoggedIn 条件下，仅管理员可见。"""
    assert 'class="play-url-actions" v-if="authStore.isLoggedIn"' in copy_block
    assert 'class="copy-play-url-btn"' in copy_block
    assert "@click=\"handleCopyPlayUrl\"" in copy_block
    assert "复制播放地址" in copy_block


def test_copy_handler_is_defined(detail: str):
    """按钮必须绑定到实际存在的复制处理函数。"""
    assert "const handleCopyPlayUrl = async () =>" in detail


def test_absolute_play_url_is_built(detail: str):
    """复制到剪贴板的必须是绝对地址，可直接在外部播放器打开。"""
    assert "new URL(streamUrl.value, window.location.origin).href" in detail
    assert "const absolutePlayUrl = computed(" in detail
    assert "{{ absolutePlayUrl || '播放地址加载中...' }}" in detail


def test_clipboard_api_with_http_fallback(detail: str):
    """HTTPS 使用 navigator.clipboard，非安全上下文降级为 textarea + execCommand。"""
    assert "navigator.clipboard.writeText(text)" in detail
    assert "window.isSecureContext" in detail
    assert "document.execCommand('copy')" in detail
    assert "document.createElement('textarea')" in detail


def test_copy_result_feedback(detail: str):
    """成功、未加载、失败三种状态都要给出提示。"""
    assert "ElMessage.success('播放地址已复制')" in detail
    assert "ElMessage.warning('播放地址尚未加载')" in detail
    assert "ElMessage.error" in detail


def test_play_api_type_matches_backend_schema():
    """前端 VideoPlay 类型需覆盖后端 VideoPlayResponse 的全部地址字段。"""
    api_text = VIDEOS_API.read_text(encoding="utf-8")
    schema_text = VIDEO_SCHEMA.read_text(encoding="utf-8")
    api_block = re.search(r"export interface VideoPlay \{(.*?)\}", api_text, re.DOTALL)
    schema_block = re.search(r"class VideoPlayResponse\(BaseModel\):(.*?)\n\n", schema_text, re.DOTALL)
    assert api_block, "未找到前端 VideoPlay 类型定义"
    assert schema_block, "未找到后端 VideoPlayResponse 定义"
    for field in ("hls_url", "audio_url", "file_type"):
        assert field in api_block.group(1), f"前端 VideoPlay 缺少 {field}"
        assert field in schema_block.group(1), f"后端 VideoPlayResponse 缺少 {field}"


def test_load_video_handles_audio_fallback(detail: str):
    """纯音频文件没有 hls_url，需回退到 audio_url 作为播放地址。"""
    assert "streamUrl.value = playRes.data.hls_url ?? playRes.data.audio_url ?? ''" in detail
    assert "playUrl.value = playRes.data.hls_url ?? ''" in detail


def test_requirements_document_records_feature():
    """需求文档需记录该功能（CLAUDE.md Note 2）。"""
    text = REQUIREMENTS.read_text(encoding="utf-8")
    assert "播放地址复制功能（管理员）" in text
    assert "播放地址复制：仅管理员" in text
