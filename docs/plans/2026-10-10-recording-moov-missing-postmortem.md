# 录制失败（MP4 缺 moov）事件分析与处理方案

- 日期：2026-10-10
- 现象：录制任务状态 = **失败**，录制出的 MP4 无法播放，ffmpeg/播放器报 `moov atom not found` / `Invalid data found when processing input`
- 涉及文件：`record_20261010_080823.mp4`（857 MB，约 70.5 分钟，H.264 Constrained Baseline 1920x1080 + AAC LC 48kHz）
- 临时处置：已用 `untrunc` + 同款录制器参考文件重建 moov → `record_20261010_080823_fixed.mp4`（862 MB）

## 1. 结论（根因链）

1. 录制命令是 `ffmpeg -y -i <url> -c copy -f mp4 -movflags +faststart <out>`（`backend/app/services/recorder.py:55-59`）。
   普通（非分片）MP4 的 `moov` 索引**只在 FFmpeg 退出时写入**：先补 `mdat` 长度，再写 `moov`，最后（`+faststart`）把 `moov` 搬到文件头。
   在收尾完成之前，文件一直处于「`ftyp` + `free` + `mdat(size=0)`，无 `moov`」的状态——**任何播放器此时都无法解析**。
2. 本次录制在收尾完成前进程被**强行杀死**（SIGKILL / TerminateProcess，不是优雅退出），所以文件停在上述状态；`mdat` 里的码流是完整的，只是没有索引。
3. 状态被写成「失败」而不是「已中断」，说明 FFmpeg 的退出码既不是 `0` 也不是 `255`：
   - 优雅停止（SIGTERM，FFmpeg 会自己写完 trailer）→ 退出码 `255` → 代码判定 `interrupted`（`recorder.py:78-79`）；
   - 被强杀（SIGKILL）→ 退出码 `-9` → 落到 `else` 分支 → 判定 `failed`（`recorder.py:80-82`）。
   即：**本次是"强杀"路径，不是优雅停止路径**。
4. 强杀的最可能来源有两处，见第 3 节；无论哪一处，本仓库当前的实现都存在这条必然缺陷：
   - `stop_recording()` 只等 **5 秒**就 `process.kill()` 强杀（`recorder.py:130-135`）；
   - 录制进程是 API 进程（uvicorn）的子进程、且不在任何优雅关停逻辑里（`recorder.py:44`、`main.py:70-73`），因此 `docker compose down` / 容器重启 / 宿主重启时 FFmpeg 会被直接掐断；`docker-compose.yml:19-37` 也没有设置 `stop_grace_period`。
5. 次生问题：即使录制失败，代码只要文件存在就会创建 `VideoFile`（`recorder.py:86-109`），且发布接口不校验文件可用性（`backend/app/api/videos.py:372-392`），所以坏文件会进入 VOD 列表并被 nginx-vod 转 HLS，表现为"能点开、播不了"。

## 2. 本地复现实验（已在本机 ffmpeg 8.1.2 完成验证）

用与本项目相同的 `-c copy -f mp4 -movflags +faststart` 录制 600 MB 测试流，并在录制中途 `TerminateProcess`（等价 SIGKILL）：

| 场景 | 输出文件头 | ffprobe 结果 |
| --- | --- | --- |
| 正常结束 | `ftyp(32) + moov(...) + ...`（moov 已在文件头） | 正常 |
| **中途强杀** | `ftyp(32) + free(8) + mdat(size=0)`，全文无 `moov` | `moov atom not found` / `Invalid data found when processing input` |

中途强杀的文件结构与线上坏文件**逐字节一致**（`ftyp` 32 字节、`free` 8 字节、`mdat size=0`、其后直到 EOF），确认机制成立。

同一测试流改用分片 MP4：

```
ffmpeg -nostdin -y -re -i src.mp4 -c copy -f mp4 \
  -movflags +frag_keyframe+empty_moov+default_base_moof -frag_duration 4000000 out.mp4
```

运行 25 秒后强杀：文件 24.9 MB，`ffprobe` 正常输出 `h264 1920x1080` / `aac`，`duration=25.02`，全片解码仅**最后一个未写完的分片**报 `partial file`。即：损失从「整段 70 分钟」降到「最后 ≤4 秒」。

复现产物保留在 `E:\tmp\recorder-repro\`（`live_sim.mp4`、`frag2.mp4` 及各 `.log`）。

## 3. 触发点候选与现场取证

两个候选都能产生"mdat 有数据、无 moov、退出码非 0/255"的结果，需要用现场证据区分：

| 候选 | 特征 | 取证方法 |
| --- | --- | --- |
| A. 人工/接口停止时被 5 秒强杀（`recorder.py:132-135`） | `record_tasks.error_message` 尾部是 FFmpeg 进度行或 `Starting second pass: moving the moov atom to the beginning of the file`；`ended_at` 距用户点停止约 5 秒；返回码 -9 | 查下面 SQL + `docker compose logs` 中对应时间点的 uvicorn 日志 |
| B. 收尾时写盘失败（磁盘写满/IO 错误） | `error_message` 含 `No space left on device` / `Input/output error`；退出码 1 | 同上，并检查录制期间磁盘剩余空间曲线 |

取证 SQL（宿主机 `./data/db/mediastack.db`）：

```sql
SELECT id, source_id, status, started_at, ended_at, file_path, file_size, duration,
       substr(error_message, -500) AS err_tail
FROM record_tasks
WHERE file_path LIKE '%record_20261010_080823%';
```

> 说明：若是"容器被 down / 宿主重启 / OOM"，任务状态一般会**停留在 `recording`**（进程直接消失，代码没机会写状态），与本例"失败"不符，可作为次要方向。

## 3.1 补充：推流已停止（后段无内容）对录制结果的影响

结论：**直播断流本身不会导致 moov 缺失**。用与本项目相同的收尾方式实测：

| 输入情形 | FFmpeg 行为 | 输出文件 |
| --- | --- | --- |
| 输入流中途意外结束（读到未写完的数据：`corrupt input packet` / `partial file`） | 退出码 0，仍然执行 trailer 写入 + faststart 二次搬家 | 15.03s，`h264`+`aac`，可正常 ffprobe / 播放 |
| 输入正常结束（EOF） | 同上，仍然写 trailer | 可播放 |
| **收尾完成前进程被强杀** | 没有 trailer | `ftyp+free+mdat(0)`，无 moov，不可播 |

所以"推流停止"是**诱因/背景**，不是直接原因，它的影响链条是：

1. 推流停止后 FFmpeg 可能既不报错也不退出（服务端未关闭连接、只是不再投递数据）→ 文件不再增长、任务一直停在"录制中"空转，这正是"后面没有录制内容"的现象；
2. 空转期间现场通常有人点"停止录制"（或恰好赶上容器重启/部署），于是走到"收尾完成前被强杀"这条路径 → 坏文件 + 状态"失败"；
3. 断流处最后一个 packet 不完整，也解释了修复后"最末尾一帧不完整"（这部分损失不可避免）。

可验证空转的取证点：`ended_at - started_at`（墙钟时长）应明显大于视频实际时长（约 70.5 分钟），差值就是"推流已停但录制仍在运行"的时间。

对应的改进（并入第 5 节）：

- 给输入加超时，让"推流停止"尽快以 EOF/读错误收场，而不是无限空等：
  `-rw_timeout 15000000`（RTMP/HTTP，单位微秒；15s）；RTSP 用 `-timeout 15000000`，必要时再加 `-stimeout`。
- 录制看门狗：解析 `-progress pipe:1`，若连续 30~60 秒文件无增长 → 自动优雅停止，并把任务置为 `completed` / `interrupted`（原因写"上游断流"），避免人工停止踩到强杀路径。
- 状态语义区分：把"上游断流后正常收尾（文件可播）"与"进程被强杀（文件需修复）"分开记录，便于自动甄别是否需要修复。
## 3.2 容器选择：mkv / mpegts / 分片 mp4 实测对比

"MKV 比 MP4 稳"这个说法成立，原因是 **Matroska / MPEG-TS 是追加式容器**，不需要在退出时回填索引；而普通（非分片）MP4 必须靠退出时写 `moov` 才能播。但"稳" ≠ "可直接交付"，同一码流 `-c copy` 运行 15~25 秒后强杀（SIGKILL）的实测结果：

| 容器 | 强杀后 ffprobe | 时长 | 全片解码 | 索引/拖动 | 修复代价 |
| --- | --- | --- | --- | --- | --- |
| 普通 mp4（现状，`+faststart`） | 失败：`moov atom not found` | — | 不可播 | — | 必须 untrunc + 同款参考文件重建索引（本次做法） |
| **分片 mp4（fMP4）** | 正常 `h264` + `aac` | 25.02s（正确） | 正常（仅末尾未写完分片告警） | 好（每个 `moof` 自带索引） | `ffmpeg -i x.mp4 -c copy -movflags +faststart y.mp4` 即可，**不需要参考文件/untrunc** |
| matroska（`.mkv`） | 能读出 `h264` + `aac` | **N/A**（缺 `cues`、segment 长度未回填） | 正常 | 需线性扫描，拖动不可靠 | 仍需转封装，且时长先丢失 |
| mpegts（`.ts`） | 正常 | 15.09s（按码率推算） | 正常 | 无索引 | 仍需转封装 |

补充实测：把"被强杀的分片 mp4"用 `ffmpeg -c copy -movflags +faststart` 转封装，得到 24.95s 的正常 MP4，双轨齐全，只报一次"末尾分片不完整"——即分片方案的**录后归档/修复成本≈0**。

因此容器选择的结论：

1. 首选 **分片 mp4**：抗中断能力与 mkv/ts 等同（都无需收尾），但扩展名不变、下游（nginx-vod / 封面 / 裁剪 / 音频提取 / 下载 / URL）零改动，且中断后仍带时长与索引。
2. 若现有的 `alfg/nginx-vod-module` 版本对分片 mp4 兼容性验证不通过，才退化为 **mkv（或 mpegts）录制 + 停止后自动转封装为 faststart mp4 入库**；此时源文件保留、转封装可重试。
3. 换成 mkv 还需要改动下游一堆假设（文件名与扩展、vod 输入、下载、封面、裁剪、音频提取），而它并不能免掉转封装——所以不建议直接把 `.mp4` 改成 `.mkv`。
4. 顺带说明：`-c copy` 时容器只是外壳，换容器不改变码流，画质与兼容性不受影响；`+faststart` 对本地 `vod_mode local` 的 nginx-vod 也没有收益，只是多一次全文件重写（实测 600 MB 约 0.6s，857 MB 且磁盘繁忙时可达数秒~数十秒，正是 5 秒超时被打中的位置）。
## 4. 立即处理方案（把已修复文件接回线上）

推荐做法：**用修复文件覆盖原文件名**，这样 DB 记录、下载链接、VOD URL 全部不变。

1. 备份坏文件（保留证据，勿删）
   - 宿主机上 `./data/videos/record_20261010_080823.mp4` → 改名 `record_20261010_080823.mp4.broken`
2. 把 `record_20261010_080823_fixed.mp4` 以**原名** `record_20261010_080823.mp4` 放入 `./data/videos/`
3. 校验（容器内或宿主机有 ffmpeg 均可）
   - `ffprobe -v error -show_entries format=duration -show_entries stream=codec_name,codec_type,width,height,duration <file>`
   - `ffmpeg -v error -i <file> -f null -` 全片解码，确认无持续报错
4. 回填 DB
   ```sql
   UPDATE record_tasks
      SET status='completed',
          file_size=<新字节数>, duration=<新时长秒>,
          error_message='手工修复：untrunc 重建 moov（原文件缺 moov，强杀导致）'
    WHERE file_path LIKE '%record_20261010_080823.mp4';

   UPDATE video_files
      SET file_size=<新字节数>, duration=<新时长秒>
    WHERE file_path LIKE '%record_20261010_080823.mp4';
   ```
   - 若封面为空或错帧，重新截取封面（后台"截取封面"功能）。
   - 发布状态保持 `pending`/`offline`，人工确认播放正常后再发布。
5. 清 VOD 缓存并验证
   - 重启 nginx 容器（`vod_response_cache` / `metadata_cache` / `open_file_cache` 都在内存）：`docker compose restart mediastack`
   - 用播放页验证 `/vod/record_20261010_080823.mp4/index.m3u8`：能起播、时长正确、可拖动、音视频同步、末尾无异常卡死
6. 音视频 6 秒偏差（untrunc 猜测帧时长导致，0.15%）：不影响播放，可接受。若必须对齐，以音频为准裁掉多余视频后重新写 moov：
   ```
   ffmpeg -nostdin -y -i fixed.mp4 -map 0 -c copy -shortest -movflags +faststart aligned.mp4
   ```
   （该命令是"录制完成后"的正常封装，不涉及第 1 节的风险窗口。）

## 5. 代码层修复方案

### P0-1 录制容器改为抗中断的分片 MP4

`backend/app/services/recorder.py:55-59`：

```python
cmd = [
    "ffmpeg", "-nostdin", "-y",
    "-i", url,
    "-c", "copy",
    "-f", "mp4",
    "-movflags", "+frag_keyframe+empty_moov+default_base_moof",
    "-frag_duration", "4000000",
    "-min_frag_duration", "500000",
    str(output_path),
]
```

- 去掉 `-movflags +faststart`：对本地 `vod_mode local` 的 nginx-vod 没有收益，只是多一次全文件重写，反而扩大风险窗口。
- 分片后**不再依赖退出时写索引**：强杀也能播，最多丢最后一个分片（≤4 秒）。
- 兼容性验证（上线前必做）：用真实分片文件跑一遍 nginx-vod HLS（起播/拖动/时长）、封面截取、音频提取、裁剪、下载。
- 备选方案（若 vod 模块对分片 MP4 有兼容问题）：录到 MPEG-TS（`-f mpegts`，天然抗中断），停止后再 `ffmpeg -i rec.ts -c copy -movflags +faststart rec.mp4` 转封装；源 TS 保留，转换可重试。

### P0-2 停止流程：优雅停止 + 长超时，禁止 5 秒强杀

`backend/app/services/recorder.py:128-137`：

```python
process = cls._processes.get(task_id)
if process:
    try:
        process.terminate()                  # SIGTERM：FFmpeg 会自行写完 trailer
        await asyncio.wait_for(process.wait(), timeout=settings.record_stop_timeout)  # 默认 120s
    except asyncio.TimeoutError:
        logger.warning("record task %s: ffmpeg not exiting in %ss, killing", task_id, settings.record_stop_timeout)
        process.kill()
        await process.wait()
    except ProcessLookupError:
        pass
```

- 大文件收尾（写 moov + faststart 二次搬家）可能耗时数十秒，5 秒超时必须放宽到 60~120 秒并做成配置项。
- 超时强杀时把原因写入 `task.error_message`，便于事后区分。

### P0-3 让录制跟随应用优雅关停

- `backend/app/main.py:70-73` 的 shutdown 分支增加 `await RecorderService.shutdown_all()`（terminate + 等待，最长 N 秒），确保 `docker compose stop/restart` 时先收尾。
- `docker-compose.yml` 的 `mediastack-server` 增加 `stop_grace_period: 3m`（默认 10 秒不够）；uvicorn 启动参数加 `--timeout-graceful-shutdown 180`。
- `deploy.bat` / `deploy.sh` 在 `docker compose down` 之前检查是否存在 `recording` 任务：有则先调用停止接口或提示人工确认，避免"部署即毁录制"。

### P1-1 启动对账，清理僵尸任务

应用启动时（`main.py` lifespan 内）扫描 `status IN ('pending','recording')` 的任务：

- 进程已不存在 → 置 `interrupted`（或 `failed`）并写原因；
- 体检文件头：读前 64 字节判断是否存在 `moov`/`moof`，缺失则标记"需修复"；
- 否则会出现「任务永远停在录制中，该源再也无法开始新录制」（`recorder.py:17-24` 会直接拒绝）。

### P1-2 只有校验通过才登记视频

`recorder.py:86-109`：把"文件存在"改成"`ffprobe` 能读出时长且含 video 轨"才创建 `VideoFile`；未通过则不登记（或登记为不可发布），并在任务列表暴露"损坏/待修复"标记；`videos.py` 的发布/播放接口前置一次可用性校验（结果可缓存）。

### P1-3 录制日志与监控

- 每个任务把 FFmpeg 完整 stderr 落盘到 `data/logs/record_<task_id>.log`（当前只存 DB 最后 500 字节，恰好会丢关键信息）。
- 录制中周期检查"文件是否在增长 + 进程是否存活 + 磁盘剩余空间"，异常写状态/日志，必要时告警。
- 启动录制前做磁盘水位检查（例如剩余 < 2 GB 拒绝开始）。

### P2 交付侧与工具

- 新增 `backend/scripts/repair_moov.py`：封装 `untrunc`（参考文件 + 损坏文件 → 修复文件），修复后自动 `ffprobe` 校验并回填 DB；UI 上给失败/中断任务一个"尝试修复"入口。
- 为每个 source 保留一份"参考录制"（同编码参数的最近成功文件），使自动修复可用（untrunc 需要同款参考）。
- 定时巡检 `data/videos/*.mp4` 是否缺索引，形成修复清单。
- 长期：改为 HLS 分片落盘（`-f hls`）或独立录制 worker（进程/容器与 API 生命周期解耦），从结构上消除该故障类别。

## 6. 验证清单

- [x] 强杀 FFmpeg（`kill -9`）后新录制文件仍可正常播放（分片方案，本机 ffmpeg 8.1.2 已验证，全片解码 0 错误）
- [~] 被 nginx-vod 转 HLS 未验证（依赖真实环境，见第 8 节「仍未完成」）
- [~] 非常规停止（容器重启、`docker compose down`、部署）后的文件可播性与状态一致性：启动对账已由测试覆盖，容器内实际演练未做
- [ ] 正常停止：时长、音视频同步、封面、音频提取、裁剪、下载均正常
- [x] 失败任务不再产生可发布的坏视频（`probe()` 校验后才登记 + 发布前校验）；启动对账清理僵尸任务（测试覆盖）
- [ ] 线上坏文件按第 4 节流程恢复并播放验证通过

## 7. 风险与回滚

- 改为分片 MP4 后，文件体积略增（每分片 moof 开销），极老播放器兼容性下降；若 nginx-vod 验证不通过，回到"TS 录制 + 停止后转封装 mp4"方案。
- 停止超时从 5 秒放宽到 120 秒，会让"停止"按钮的响应变慢（建议接口立即返回"停止中"，前端轮询任务状态）。
- 第 4 节的 DB 回填只针对本次事件；如需通用化，纳入 P2 的修复脚本。
## 8. 实施记录（2026-10-10）

已按 P0 完成以下改动：

| 文件 | 改动 |
| --- | --- |
| `backend/app/config.py` | 新增录制配置：`RECORD_FRAGMENTED_MP4`（默认 true）、`RECORD_FRAGMENT_DURATION_US`、`RECORD_IO_TIMEOUT_US`、`RECORD_STOP_TIMEOUT`（默认 120s）、`RECORD_LOG_DIR` |
| `backend/app/services/recorder.py` | 录制改为分片 MP4（去掉 `+faststart`）；增加 `-nostdin` 与输入读超时；停止改为 SIGTERM + 后台等待（超时才 SIGKILL）；新增 `_finalize_stop()` / `shutdown_all()`；每个任务的 FFmpeg 完整 stderr 落盘 |
| `backend/app/main.py` | 启动时创建录制日志目录；应用关停时先 `RecorderService.shutdown_all()` 收尾录制 |
| `docker-compose.yml` | `mediastack-server` 增加 `init: true`、`stop_grace_period: 3m`，uvicorn 加 `--timeout-graceful-shutdown 180` |
| `deploy.sh` / `deploy.bat` | 停止容器前检查是否有录制中任务，有则中止部署并提示优雅停止命令 |
| `backend/scripts/active_recordings.py` | 新增：列出/优雅停止正在进行的录制（供部署脚本与运维使用） |
| `frontend/src/views/admin/{Tasks,Sources}.vue` | 停止提示文案改为"已请求停止录制，正在收尾"（停止接口改为快速返回） |
| `CLAUDE.md`、`backend/.env.example` | 同步命令、配置与运维说明 |

录制命令（由 `RecorderService._build_command()` 实测输出）：

```
ffmpeg -hide_banner -nostdin -y -loglevel info -rw_timeout 15000000 -i <url> -c copy -f mp4 \
  -movflags +frag_keyframe+empty_moov+default_base_moof -frag_duration 4000000 -min_frag_duration 2000000 <out>.mp4
```

验证（本机 ffmpeg 8.1.2）：

- 用真实代码路径（stub 依赖后加载 `recorder.py`）打印命令并断言：分片 flags 存在、无 `+faststart`、旧模式开关仍可回退；`active_recordings.py` 只命中录制进程（音频提取/截图命令不误判）。
- 用该命令录制测试流 20 秒后 SIGKILL（最坏情况）：文件 19.9 MB，`ffprobe` 正常（h264 1920x1080 + aac，duration 20.03s），全片解码 0 错误；再 `ffmpeg -c copy -movflags +faststart` 转封装成功（视频 17.0s / 音频 16.0s，即丢掉最后未写完的分片 ≈3~4 秒，占 70 分钟录制的 0.1%）。

回滚：把 `RECORD_FRAGMENTED_MP4` 设为 `false` 即回到旧的 `+faststart` 收尾模式，无需改代码。

### P1（校验与对账）

| 文件 | 改动 |
| --- | --- |
| `backend/app/services/media_probe.py` | 新增：`has_index()` 廉价索引探测（读头部 1 MB / 尾部 8 MB 找 `moov`/`moof`）+ `probe()` ffprobe 校验（时长、video/audio 轨、失败原因） |
| `backend/app/services/reconciler.py` | 新增：启动对账。把上个进程遗留的 `pending`/`recording` 任务置为 `interrupted`，用 `probe()` 体检输出文件，不可播放的视频置为 `offline`（从 VOD 目录移除） |
| `backend/app/main.py` | lifespan 启动阶段执行 `reconcile_recordings(db)` |
| `backend/app/services/recorder.py` | 只有 `probe()` 通过才创建 `VideoFile`；不通过只写 `error_message` 并保留文件待修复。新增磁盘水位检查 `ensure_free_space()`、断流看门狗 `_watch_progress()` |
| `backend/app/api/videos.py` | 发布前 `probe()` 校验（不可播放返回 400 并提示先修复）；批量发布用 `has_index()` 过滤 |

### P2（修复工具与交付侧）

| 文件 | 改动 |
| --- | --- |
| `backend/app/services/repair_service.py` | 新增：`find_untrunc()` / `choose_reference()` / `repair_file()` / `repair_task()`。用 untrunc + 同源参考录制重建 moov，输出 `<name>_fixed.mp4`，**原始文件不改动**，修复后 `probe()` 校验通过才回填 DB（任务 → `completed`，视频 `offline` → `pending`） |
| `backend/scripts/repair_moov.py` | 新增 CLI：`--task-id` 走数据库，或 `--broken` + `--reference` 纯文件模式 |
| `backend/app/api/tasks.py` | 新增 `POST /api/tasks/{id}/repair`：后台执行；录制中 / 文件不存在 / 未配置 untrunc / 重复发起均明确拒绝 |
| `frontend/src/views/admin/Tasks.vue`、`frontend/src/api/tasks.ts` | 任务列表新增「错误信息」列（桌面表格 + 移动卡片），失败/中断任务加「修复 / 尝试修复」按钮 |

### 新增配置（默认值即安全值）

| 配置 | 默认 | 说明 |
| --- | --- | --- |
| `RECORD_FRAGMENTED_MP4` | `true` | 分片 MP4；`false` 回退旧的 `+faststart` 收尾模式 |
| `RECORD_FRAGMENT_DURATION_US` | `4000000` | 目标分片时长，决定强杀时的最大损失 |
| `RECORD_IO_TIMEOUT_US` | `15000000` | 输入读超时；0 关闭 |
| `RECORD_STOP_TIMEOUT` | `120` | 停止 / 关停时等待 FFmpeg 收尾的秒数 |
| `RECORD_IDLE_TIMEOUT` | `120` | 输出连续多久不增长就自动停止（对应「推流已停止」场景）；0 关闭 |
| `RECORD_IDLE_CHECK_INTERVAL` | `15` | 看门狗检查间隔 |
| `RECORD_MIN_FREE_MB` | `2048` | 低于该剩余空间拒绝开始录制；0 关闭 |
| `RECORD_LOG_DIR` | `./data/logs` | 每个任务的 FFmpeg 完整 stderr 日志目录 |
| `UNTRUNC_BIN` | 空 | untrunc 可执行文件路径；空则查 `PATH`，都找不到则关闭修复功能 |
| `UNTRUNC_ARGS` | 空 | 额外 untrunc 参数，例如 `-sv` |

### untrunc 的安装（修复功能的前置条件）

镜像里没有 untrunc（`backend/Dockerfile` 只装了 ffmpeg），需要：

1. 在宿主机 `./data/tools/` 放入 Linux 版 untrunc（`./data` 已挂载到容器的 `/app/data`，无需改 `docker-compose.yml`）；
2. 配置 `UNTRUNC_BIN=/app/data/tools/untrunc` 后 `docker compose up -d`。

未配置时「修复」接口会返回明确错误（不会静默失败）：

```
未配置 untrunc：设置 UNTRUNC_BIN 或将 untrunc 放入容器 PATH
```

### 验证记录

| 项目 | 方式 | 结果 |
| --- | --- | --- |
| 录制命令 | `backend/tests/test_recorder_command.py`（加载真实 `recorder.py`） | 分片 flags 存在、无 `+faststart`、`-rw_timeout` 可开关、回退开关可用、磁盘水位拦截、看门狗在文件停止增长时 terminate、关闭时不误杀 |
| 索引探测与启动对账 | `backend/tests/test_recording_recovery.py`（真实 ffmpeg + 内存库） | `has_index` 对 faststart / 分片 / 截断三种样本判断正确；`probe` 正确；对账把僵尸任务置 `interrupted`、坏文件视频置 `offline`、好文件保持 `pending` |
| 最坏情况（强杀） | 用 `_build_command()` 的真实输出录制 20 秒后 SIGKILL（本机 ffmpeg 8.1.2） | 文件仍可 `ffprobe`（h264 + aac，duration 20.03s），全片解码 0 错误，只丢最后未写完的分片 |
| 前端 | `npm run build`（`vue-tsc` + `vite build`） | 通过 |
| nginx-vod 对分片 MP4 的 HLS 起播 / 拖动 / 时长 | 需要真实环境 | **未验证（上线前必做）** |

顺带修复（与本次事故无关，但会挡住部署）：

- `frontend/vite.config.ts` 缺失 `@` 别名：`tsconfig.json` 声明了 `paths: {"@/*": ["./src/*"]}`，但 Vite 侧从未实现，`Dashboard.vue` 等使用 `@/...` 的文件导致 `npm run build` 在干净 HEAD 上就失败（`vue-tsc` 因为读 tsconfig 能过，Rollup 解析不了）。已补 `resolve.alias`，`npm run build` 恢复通过。
- `backend/requirements.txt` 补 `greenlet`：SQLAlchemy 2.1 起 `greenlet` 只属于 `asyncio` extra，而 `sqlalchemy.ext.asyncio` 导入时强依赖它；`sqlalchemy>=2.0.0` 无上界，重建镜像会装到 2.1.x 并让后端在 import 阶段直接崩。

### 仍未完成

- nginx-vod 对分片 MP4 的 HLS 起播 / 拖动 / 时长验证。若不兼容：设 `RECORD_FRAGMENTED_MP4=false` 回滚，或改走「录制到 MPEG-TS + 停止后转封装 mp4」。
- 第 4 节的线上恢复流程（把 `_fixed.mp4` 接回原文件名、更新 `record_tasks`/`video_files`、重启 nginx 清 VOD 缓存）尚未执行。
- 参考录制的可靠性：`choose_reference()` 取该源最近一个**可播放**的录制；若该源从没有成功录制过，需要人工指定 `--reference`。
- 定时巡检 `data/videos/*.mp4` 是否缺索引（目前只在启动对账和发布时检查）。
- 长期方案（未做）：录制落到 HLS 分片，或把录制拆成独立 worker，从结构上让录制与 API 生命周期解耦。
