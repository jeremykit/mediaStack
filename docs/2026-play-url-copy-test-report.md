# 测试用例报告 - 详情页播放地址复制（管理员）

**日期：** 2026-12-13
**对应需求：** `docs/requirements.md` 2.5 节「播放地址复制功能（管理员）」

## 1. 背景

管理员登录后需要在点播详情页（如 `https://media.jidan.cool/video/33`）直接取得视频的 M3U8 流地址，
以便粘贴到 VLC 等外部播放器使用。此前 `GET /api/videos/{id}/play` 已返回 `/vod/{filename}/index.m3u8`
（音频文件为 `/audio/{filename}`），但前端只把它传给播放器，没有复制入口。

**实现：**
- `frontend/src/views/VideoDetail.vue`：信息区新增「复制播放地址」按钮，仅 `authStore.isLoggedIn` 时显示；
  点击复制由相对地址转换出的绝对流地址，并给出成功/未加载/失败提示。
- `frontend/src/api/videos.ts`：`VideoPlay` 类型补齐 `audio_url`、`file_type`，与后端 `VideoPlayResponse` 对齐。

## 2. 测试目标

1. 按钮仅管理员登录后可见，访客不可见。
2. 复制内容为绝对 M3U8 地址（音频文件回退为音频直链），而非相对路径或页面 URL。
3. 复制结果有明确反馈；地址未加载完成时不允许复制到空值。
4. HTTPS 环境用 `navigator.clipboard`，非安全上下文（HTTP）可降级复制。
5. 前后端播放地址字段定义一致，需求文档已同步记录。

## 3. 测试环境

- 操作系统：Windows（本地开发环境）
- 测试框架：pytest 7+（本机未安装 pytest，见第 5 节）
- 被测对象：`frontend/src/views/VideoDetail.vue`、`frontend/src/api/videos.ts`、
  `backend/app/schemas/video.py`、`docs/requirements.md`
- 构建验证：`cd frontend && npm run build`（含 `vue-tsc` 类型检查）
- 测试目录：`backend/tests/`

## 4. 测试用例

文件：`backend/tests/test_play_url_copy.py`（源码静态契约断言，与 `test_nginx_upload_limit.py` 同风格）

| # | 用例 | 验证点 | 期望结果 |
|---|------|--------|----------|
| 1 | `test_video_detail_exists` | 视频详情页存在 | 通过 |
| 2 | `test_copy_button_admin_only` | 复制区块挂在 `authStore.isLoggedIn` 下，含按钮与点击绑定 | 通过 |
| 3 | `test_copy_handler_is_defined` | 存在 `handleCopyPlayUrl` 处理函数 | 通过 |
| 4 | `test_absolute_play_url_is_built` | `new URL(streamUrl, window.location.origin)` 生成绝对地址并展示 | 通过 |
| 5 | `test_clipboard_api_with_http_fallback` | `navigator.clipboard` + `isSecureContext` 判断 + `execCommand` 降级 | 通过 |
| 6 | `test_copy_result_feedback` | 成功 / 未加载 / 失败三种提示 | 通过 |
| 7 | `test_play_api_type_matches_backend_schema` | 前端 `VideoPlay` 与后端 `VideoPlayResponse` 字段一致 | 通过 |
| 8 | `test_load_video_handles_audio_fallback` | 无 `hls_url` 时回退到 `audio_url` | 通过 |
| 9 | `test_requirements_document_records_feature` | 需求文档已记录功能与权限说明 | 通过 |

## 5. 测试结果

```
cd frontend && npm run build
vue-tsc 类型检查通过，vite build 成功（18.71s）
✓ built in 18.71s

静态契约断言（离线等效执行，本机无 pytest 模块）：
PASS test_absolute_play_url_is_built
PASS test_clipboard_api_with_http_fallback
PASS test_copy_button_admin_only
PASS test_copy_handler_is_defined
PASS test_copy_result_feedback
PASS test_load_video_handles_audio_fallback
PASS test_play_api_type_matches_backend_schema
PASS test_requirements_document_records_feature
PASS test_video_detail_exists
全部 9 项断言通过
```

| 用例编号 | 结果 |
|----------|------|
| 1-9 | ✅ 全部通过 |

**结论：** 9 项静态契约断言全部通过，前端类型检查与生产构建通过。
浏览器内 clipboard 实际写入行为需部署 HTTPS 后人工冒烟验证一次（见第 7 节）。

## 6. 人工冒烟检查清单（部署后）

| # | 步骤 | 期望 |
|---|------|------|
| 1 | 未登录访问 `/video/33` | 信息区不出现「复制播放地址」按钮 |
| 2 | 管理员登录后打开 `/video/33` | 信息区出现按钮与完整 M3U8 绝对地址文本 |
| 3 | 点击按钮 | 剪贴板为 `https://media.jidan.cool/vod/<文件名>/index.m3u8`，提示「播放地址已复制」 |
| 4 | 粘贴到 VLC / 播放器 | 正常起播（`/vod/` 路径无鉴权） |
| 5 | 打开纯音频文件详情页 | 复制的是 `https://media.jidan.cool/audio/<文件名>` 直链 |
| 6 | HTTP（非安全上下文）环境点击按钮 | 降级复制仍成功 |

## 7. 回归说明与生效条件

- 本次仅新增前端展示与复制逻辑，未改动后端接口、nginx 配置与鉴权逻辑。
- 按钮渲染条件使用既有 `useAuthStore()` 的 `isLoggedIn`，与首页「审核状态」筛选、顶部导航的登录判断一致。
- 前端需重新构建并更新静态资源后生效：`npm run build`（Docker 部署由 `frontend/Dockerfile` 构建阶段完成）。
