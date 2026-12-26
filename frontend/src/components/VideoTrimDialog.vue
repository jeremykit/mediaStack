<template>
  <el-dialog
    v-model="visible"
    width="1180px"
    top="3vh"
    :show-close="false"
    :close-on-click-modal="false"
    :close-on-press-escape="!processing"
    append-to-body
    class="trim-dialog-shell"
  >
    <div class="trim-desk" :data-mode="mode" :class="{ 'is-processing': processing }" role="document">
      <!-- Header -->
      <header class="dlg-head">
        <div class="head-badge" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="6" cy="6" r="2.7"/>
            <circle cx="6" cy="18" r="2.7"/>
            <path d="M8.3 7.6L20 18.2M8.3 16.4L20 5.8"/>
          </svg>
        </div>
        <div class="head-main">
          <div class="head-title-row">
            <h1 class="dlg-title">视频裁剪</h1>
            <span class="head-tag">TRIM DESK</span>
          </div>
          <p class="head-meta">
            <span class="file-name" :title="displayTitle">{{ displayTitle }}</span>
            <span class="sep">·</span>
            <span>原片 <b>{{ fmtShort(duration) || '00:00' }}</b></span>
            <span class="sep res-meta">·</span>
            <span class="res-meta">HLS 预览</span>
          </p>
        </div>
        <button class="icon-btn" type="button" aria-label="关闭裁剪弹窗" title="关闭" :disabled="processing" @click="handleClose">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>
        </button>
      </header>

      <div class="dlg-body">
        <!-- Mode switch: keep range vs remove intervals (multi-segment) -->
        <div class="mode-bar">
          <div class="mode-tabs" role="tablist" aria-label="裁剪模式">
            <button class="mode-tab" :class="{ active: mode === 'keep' }" type="button" role="tab" data-mode="keep" :aria-selected="mode === 'keep'" @click="setMode('keep')">
              <svg class="glyph" viewBox="0 0 44 20" aria-hidden="true">
                <rect x="1.5" y="4" width="41" height="12" rx="3" fill="none" stroke="currentColor" stroke-opacity=".32"/>
                <rect x="9" y="6.5" width="26" height="7" rx="2" fill="currentColor" fill-opacity=".85"/>
              </svg>
              <span class="tab-copy"><b>保留片段</b><small>只留所选范围</small></span>
            </button>
            <button class="mode-tab" :class="{ active: mode === 'remove' }" type="button" role="tab" data-mode="remove" :aria-selected="mode === 'remove'" @click="setMode('remove')">
              <svg class="glyph" viewBox="0 0 44 20" aria-hidden="true">
                <rect x="1.5" y="4" width="41" height="12" rx="3" fill="none" stroke="currentColor" stroke-opacity=".32"/>
                <rect x="4.5" y="6.5" width="11" height="7" rx="2" fill="currentColor" fill-opacity=".85"/>
                <rect x="28.5" y="6.5" width="11" height="7" rx="2" fill="currentColor" fill-opacity=".85"/>
                <path class="cut-x" d="M17.5 6.5l9 7M26.5 6.5l-9 7" stroke-width="1.7" stroke-linecap="round"/>
              </svg>
              <span class="tab-copy"><b>移除片段</b><small>可多段 · 自动拼接</small></span>
            </button>
          </div>
          <p v-if="mode === 'remove'" class="mode-hint"><b>标记要移除的若干段</b>，其余内容按原顺序自动拼接成片（支持多段移除）</p>
          <p v-else class="mode-hint"><b>只保留所选范围</b>，范围外的内容全部裁掉</p>
        </div>

        <!-- Preview monitor + transport -->
        <div class="monitor">
          <div class="stage" :class="{ 'seam-hit': seamHit }" @click="handleTogglePlay">
            <VideoPlayer
              v-if="visible && videoUrl"
              ref="playerRef"
              :src="videoUrl"
              :controls="false"
              @time="onPlayerTime"
              @playing-change="onPlayingChange"
              @skip="onPlayerSkip"
              @clip-end="onClipEnd"
            />
            <div v-else class="stage-empty">预览源加载中…</div>
            <div class="stage-top">
              <span class="stage-chip"><i class="live-dot"></i>PREVIEW <em>· HLS</em></span>
              <span class="stage-chip right">
                <template v-if="mode === 'remove'">成片 <b>{{ fmtShort(derived.kept) }}</b></template>
                <template v-else>保留 <b>{{ fmtShort(derived.kept) }}</b></template>
              </span>
            </div>
            <div class="stage-id">HLS 按需分片 · 仅加载当前位置</div>
            <div class="seam-flash" :class="{ show: seamFlashVisible }" role="status" aria-live="polite">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <circle cx="6" cy="6" r="2.8"/><circle cx="6" cy="18" r="2.8"/><path d="M8.2 7.7L20 18M8.2 16.3L20 6"/>
              </svg>
              <span>{{ seamFlashText }}</span>
            </div>
          </div>
          <div class="transport">
            <div class="transport-progress" aria-hidden="true"><i :style="{ width: progressPct + '%' }"></i></div>
            <button
              class="play-btn"
              :class="{ playing: isPlaying }"
              type="button"
              :aria-label="isPlaying ? '暂停预览' : '播放预览'"
              :disabled="!videoUrl || duration <= 0 || processing"
              @click.stop="handleTogglePlay"
            >
              <svg class="ico-play" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5.2v13.6a1 1 0 0 0 1.53.85l11-6.8a1 1 0 0 0 0-1.7l-11-6.8A1 1 0 0 0 8 5.2z"/></svg>
              <svg class="ico-pause" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="4.5" width="4.2" height="15" rx="1.2"/><rect x="13.8" y="4.5" width="4.2" height="15" rx="1.2"/></svg>
            </button>
            <div class="tc-block">
              <span class="tc-current">{{ fmtTenth(previewTime) }}</span>
              <span class="tc-total">/ {{ fmtShort(duration) }}</span>
              <span class="preview-label" :class="{ active: isPlaying && !!activePreviewAct }">{{ previewLabelText }}</span>
            </div>
            <div class="preview-actions">
              <button
                v-for="item in previewActions"
                :key="item.act"
                class="mini-btn"
                :class="{ seam: item.seam, active: activePreviewAct === item.act }"
                type="button"
                :disabled="item.disabled || !videoUrl || duration <= 0 || processing"
                :title="item.title"
                @click.stop="onPreviewAction(item.act)"
              >
                <svg v-if="item.seam" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <circle cx="6" cy="6" r="2.8"/><circle cx="6" cy="18" r="2.8"/><path d="M8.2 7.7L20 18M8.2 16.3L20 6"/>
                </svg>
                <svg v-else viewBox="0 0 12 12" fill="currentColor" aria-hidden="true"><path d="M3 1.8v8.4a.6.6 0 0 0 .92.5l6.4-4.2a.6.6 0 0 0 0-1l-6.4-4.2A.6.6 0 0 0 3 1.8z"/></svg>
                {{ item.label }}
              </button>
            </div>
          </div>
        </div>

        <!-- Timeline -->
        <div class="timeline">
          <div class="sec-head">
            <div class="sec-label">
              <span class="idx">01</span>
              <h2>剪辑时间轴</h2>
              <span v-if="mode === 'remove'" class="sec-sub">拖 A/B 调整 · 双击空白加段</span>
              <span v-else class="sec-sub">拖动 A / B 切点，或聚焦后按 <kbd>←</kbd> <kbd>→</kbd> 微调 1 秒（<kbd>Shift</kbd> 10 秒）</span>
            </div>
            <div v-if="mode === 'remove'" class="cut-bar">
              <div ref="cutChipsRef" class="cut-chips" :class="{ scrollable: chipsScrollable }" role="group" aria-label="移除切段列表">
                <div
                  v-for="(cut, i) in cuts"
                  :key="cut.id"
                  class="cut-chip"
                  :class="{ active: cut.id === activeCutId }"
                  :data-cut-id="cut.id"
                >
                  <button
                    class="chip-main"
                    type="button"
                    :aria-pressed="cut.id === activeCutId"
                    :title="`选中切段 ${i + 1}：${fmtInput(cut.start)} → ${fmtInput(cut.end)}（${fmtShort(cut.end - cut.start)}）`"
                    @click="selectCut(cut.id)"
                  >
                    <span class="chip-idx">{{ i + 1 }}</span>
                    <span class="chip-range">{{ fmtInputShort(cut.start) }}–{{ fmtInputShort(cut.end) }}</span>
                  </button>
                  <button
                    class="chip-del"
                    type="button"
                    :data-del-cut="cut.id"
                    :aria-label="`删除切段 ${i + 1}`"
                    :title="`删除切段 ${i + 1}`"
                    @click.stop="deleteCut(cut.id)"
                  >
                    <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M2.5 2.5l7 7M9.5 2.5l-7 7"/></svg>
                  </button>
                </div>
              </div>
              <button
                class="add-cut-btn"
                type="button"
                :disabled="!canAddCut || processing"
                :title="canAddCut ? '添加一个新的移除段（也可双击时间轴空白处添加）' : '没有足够空间再添加移除段'"
                @click="onAddCutClick"
              >
                <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M6 1.8v8.4M1.8 6h8.4"/></svg>
                <span class="add-cut-text">添加移除段</span>
              </button>
            </div>
          </div>

          <div class="tl-inner">
            <div
              ref="stripRef"
              class="strip-wrap"
              :title="mode === 'remove' ? '单击切段选中 · 双击空白处添加移除段' : '点击缩略带定位最近的切点'"
              @click="onStripClick"
              @dblclick="onStripDblClick"
            >
              <img v-if="spriteUrl" :src="spriteUrl" class="strip-img" alt="" draggable="false" />
              <div v-else class="strip-placeholder">{{ storyboardLoading ? '缩略带加载中…' : '暂无缩略带（仍可拖动切点）' }}</div>

              <div class="strip-overlay">
                <template v-if="mode === 'keep'">
                  <div class="ov ov-dim-l" :style="{ left: '0%', width: pA + '%' }"></div>
                  <div class="ov ov-dim-r" :style="{ left: pB + '%', right: '0' }"></div>
                  <div class="ov ov-keep" :style="{ left: pA + '%', width: Math.max(0, pB - pA) + '%' }"></div>
                </template>
                <template v-else>
                  <div
                    v-for="seg in keptSegments"
                    :key="`kept-${seg.start}-${seg.end}`"
                    class="ov ov-kept"
                    :style="stripSegStyle(seg)"
                  ></div>
                  <div
                    v-for="(cut, i) in cuts"
                    :key="cut.id"
                    class="cut-zone"
                    :class="{ active: cut.id === activeCutId }"
                    role="button"
                    tabindex="0"
                    :aria-label="`切段 ${i + 1}，${fmtInput(cut.start)} 到 ${fmtInput(cut.end)}，时长 ${fmtShort(cut.end - cut.start)}${cut.id === activeCutId ? '，当前选中' : '，点击选中'}`"
                    :aria-pressed="cut.id === activeCutId"
                    :title="`切段 ${i + 1} · ${fmtInput(cut.start)} → ${fmtInput(cut.end)}（${fmtShort(cut.end - cut.start)}）`"
                    :style="stripCutStyle(cut)"
                    @click.stop="selectCut(cut.id)"
                    @keydown.enter.prevent.stop="selectCut(cut.id)"
                    @keydown.space.prevent.stop="selectCut(cut.id)"
                  >
                    <span class="cz-label">
                      <span class="cz-num">{{ i + 1 }}</span>
                      <span class="cz-text">{{ cut.id === activeCutId ? `跳过 ${fmtShort(cut.end - cut.start)}` : fmtShort(cut.end - cut.start) }}</span>
                    </span>
                  </div>
                  <div v-if="!cuts.length && duration > 0" class="strip-empty">
                    <span><b>双击</b>时间轴空白处添加移除段，或点右上角「添加移除段」</span>
                  </div>
                </template>
              </div>

              <template v-if="showFlags">
                <div class="flag flag-a" :class="{ 'edge-l': flagAEdgeL }" :style="{ left: pA + '%' }">
                  <span>A</span><b>{{ fmtShort(boundaryStart) }}</b>
                </div>
                <div class="flag flag-b" :class="{ 'edge-r': flagBEdgeR, collapsed: flagBCollapsed }" :style="{ left: pB + '%' }">
                  <span>B</span><b>{{ fmtShort(boundaryEnd) }}</b>
                </div>
              </template>
              <div class="preview-head" :style="{ left: previewHeadPct + '%' }"></div>
            </div>

            <div class="ruler" aria-hidden="true">
              <span
                v-for="tick in rulerTicks"
                :key="tick.time"
                class="tick"
                :class="tick.edge ? 'edge-' + tick.edge : ''"
                :style="{ left: tick.percent + '%' }"
              >
                <span class="tick-label">{{ tick.label }}</span>
                <span class="tick-mark"></span>
              </span>
            </div>

            <div ref="sliderRef" class="slider" :class="{ dragging: !!dragState }" @pointerdown="onSliderPointerdown">
              <div class="slider-track" aria-hidden="true">
                <div class="track-segs">
                  <template v-if="mode === 'keep'">
                    <div class="trk-seg kept" :style="{ left: pA + '%', width: Math.max(0, pB - pA) + '%' }"></div>
                  </template>
                  <template v-else>
                    <div
                      v-for="seg in keptSegments"
                      :key="`trk-k-${seg.start}-${seg.end}`"
                      class="trk-seg kept"
                      :style="stripSegStyle(seg)"
                    ></div>
                    <div
                      v-for="cut in cuts"
                      :key="`trk-c-${cut.id}`"
                      class="trk-seg cut"
                      :class="{ active: cut.id === activeCutId }"
                      :style="stripCutStyle(cut)"
                    ></div>
                  </template>
                </div>
              </div>
              <div
                class="handle"
                :class="{ dragging: dragState?.which === 'start', hide: handlesHidden, 'edge-l': pA < 8 }"
                :style="{ left: pA + '%' }"
                role="slider"
                tabindex="0"
                :aria-label="handleALabel"
                :aria-valuemin="0"
                :aria-valuemax="duration"
                :aria-valuenow="boundaryStart"
                :aria-valuetext="fmtInput(boundaryStart)"
                @pointerdown="startHandleDrag('start', $event)"
                @keydown="onHandleKeydown('start', $event)"
              >
                <span class="handle-grip"></span>
                <span class="handle-tip">A · {{ fmtInput(boundaryStart) }}</span>
              </div>
              <div
                class="handle"
                :class="{ dragging: dragState?.which === 'end', hide: handlesHidden, 'edge-r': pB > 92 }"
                :style="{ left: pB + '%' }"
                role="slider"
                tabindex="0"
                :aria-label="handleBLabel"
                :aria-valuemin="0"
                :aria-valuemax="duration"
                :aria-valuenow="boundaryEnd"
                :aria-valuetext="fmtInput(boundaryEnd)"
                @pointerdown="startHandleDrag('end', $event)"
                @keydown="onHandleKeydown('end', $event)"
              >
                <span class="handle-grip"></span>
                <span class="handle-tip">B · {{ fmtInput(boundaryEnd) }}</span>
              </div>
            </div>
          </div>

          <!-- Result ribbon: what the final stitched video looks like -->
          <div class="ribbon-row">
            <span class="rib-title">成片结构</span>
            <div class="ribbon" :class="{ dense: mode === 'remove' && cuts.length >= 6 }" aria-live="polite">
              <template v-if="mode === 'keep'">
                <div class="rib-seg" style="flex-grow: 1">
                  <span class="seg-name">保留片段</span>
                  <span class="seg-range">{{ fmtInputShort(keepRange.start) }} → {{ fmtInputShort(keepRange.end) }}</span>
                  <span class="seg-dur">{{ fmtShort(derived.kept) }}</span>
                </div>
              </template>
              <template v-else>
                <template v-for="block in ribbonBlocks" :key="block.key">
                  <button
                    v-if="block.type === 'seam'"
                    class="rib-seam"
                    type="button"
                    :data-seam-cut="block.cutId"
                    :aria-label="`试播切段 ${block.cutNo} 的接缝，跳过 ${fmtShort(block.dur)}`"
                    :title="`切段 ${block.cutNo} · 接缝：跳过 ${fmtShort(block.dur)}（点击试播）`"
                    @click="onSeamClick(block.cutId)"
                  >
                    <span class="seam-ico">
                      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                        <circle cx="6" cy="6" r="2.8"/><circle cx="6" cy="18" r="2.8"/><path d="M8.2 7.7L20 18M8.2 16.3L20 6"/>
                      </svg>
                    </span>
                  </button>
                  <div
                    v-else
                    class="rib-seg"
                    :style="{ flexGrow: block.dur }"
                    :title="`保留 ${block.index + 1}：${fmtInput(block.start)} → ${fmtInput(block.end)}（${fmtShort(block.dur)}）`"
                  >
                    <span class="seg-name">{{ block.name }}</span>
                    <span class="seg-range">{{ fmtInputShort(block.start) }} → {{ fmtInputShort(block.end) }}</span>
                    <span class="seg-dur">{{ fmtShort(block.dur) }}</span>
                  </div>
                </template>
              </template>
            </div>
            <span class="rib-caption">{{ ribbonCaption }}</span>
          </div>

          <!-- Time inputs + summary -->
          <div class="fields">
            <div class="field">
              <label for="trimInputA">{{ labelA }}</label>
              <div class="input-wrap" :class="{ invalid: inputError?.field === 'start', 'is-disabled': inputsDisabled }">
                <input
                  id="trimInputA"
                  ref="inputARef"
                  class="time-input"
                  type="text"
                  inputmode="numeric"
                  autocomplete="off"
                  spellcheck="false"
                  :disabled="inputsDisabled || processing"
                  :value="inputAStr"
                  :placeholder="inputsDisabled ? '00:00:00' : ''"
                  @input="onInputInput('start', $event)"
                  @focus="onInputFocus"
                  @blur="onInputBlur('start')"
                  @keydown="onInputKeydown('start', $event)"
                />
                <div class="steppers">
                  <button class="step-btn" type="button" data-nudge="start:+1" title="+1 秒（Shift +10 秒）" aria-label="开始时间加 1 秒" :disabled="inputsDisabled || processing" @click="onStepClick('start', 1, $event)">
                    <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 8l4-4 4 4"/></svg>
                  </button>
                  <button class="step-btn" type="button" data-nudge="start:-1" title="-1 秒（Shift -10 秒）" aria-label="开始时间减 1 秒" :disabled="inputsDisabled || processing" @click="onStepClick('start', -1, $event)">
                    <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 4l4 4 4-4"/></svg>
                  </button>
                </div>
              </div>
            </div>
            <div class="field">
              <label for="trimInputB">{{ labelB }}</label>
              <div class="input-wrap" :class="{ invalid: inputError?.field === 'end', 'is-disabled': inputsDisabled }">
                <input
                  id="trimInputB"
                  ref="inputBRef"
                  class="time-input"
                  type="text"
                  inputmode="numeric"
                  autocomplete="off"
                  spellcheck="false"
                  :disabled="inputsDisabled || processing"
                  :value="inputBStr"
                  :placeholder="inputsDisabled ? '00:00:00' : ''"
                  @input="onInputInput('end', $event)"
                  @focus="onInputFocus"
                  @blur="onInputBlur('end')"
                  @keydown="onInputKeydown('end', $event)"
                />
                <div class="steppers">
                  <button class="step-btn" type="button" data-nudge="end:+1" title="+1 秒（Shift +10 秒）" aria-label="结束时间加 1 秒" :disabled="inputsDisabled || processing" @click="onStepClick('end', 1, $event)">
                    <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 8l4-4 4 4"/></svg>
                  </button>
                  <button class="step-btn" type="button" data-nudge="end:-1" title="-1 秒（Shift -10 秒）" aria-label="结束时间减 1 秒" :disabled="inputsDisabled || processing" @click="onStepClick('end', -1, $event)">
                    <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2 4l4 4 4-4"/></svg>
                  </button>
                </div>
              </div>
            </div>
            <div class="summary">
              <div class="summary-label">成片时长</div>
              <div class="summary-main">
                <span id="resultDuration">{{ fmtShort(derived.kept) }}</span>
                <span class="summary-em" :class="{ zero: Math.abs(pctChange) < 0.05 }" title="成片时长相对原片的变化">{{ pctChangeText }}</span>
              </div>
              <div class="summary-sub">{{ resultSub }}</div>
            </div>
          </div>

          <p v-if="inputError" class="field-error" role="alert">
            <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="8" cy="8" r="6"/><path d="M8 5v3.4M8 11v.4" stroke-linecap="round"/></svg>
            <span>{{ inputError.message }}</span>
          </p>
        </div>

        <!-- Task feedback (processing / success / error) -->
        <div v-if="taskBanner" class="task-banner" :class="taskBanner.type" role="status" aria-live="polite">
          <span class="tb-icon">
            <span v-if="taskBanner.type === 'processing'" class="tb-spin"></span>
            <svg v-else-if="taskBanner.type === 'success'" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="8" cy="8" r="6.2"/><path d="M5 8.2l2.1 2.1L11.2 6"/></svg>
            <svg v-else viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="8" cy="8" r="6.2"/><path d="M8 4.6v4M8 11v.4"/></svg>
          </span>
          <span class="tb-text">{{ taskBanner.text }}</span>
          <button class="tb-close" type="button" aria-label="关闭提示" @click="dismissBanner">
            <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M2 2l8 8M10 2L2 10"/></svg>
          </button>
        </div>
      </div>

      <!-- Footer: options + actions -->
      <footer class="dlg-foot">
        <div class="opts">
          <label class="opt">
            <input v-model="trimForm.extract_audio" type="checkbox" :disabled="processing" @change="dismissBannerIfSuccess" />
            <span class="box"><svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2.2 6.4l2.4 2.4 5.2-5.6"/></svg></span>
            提取音频 <em>192kbps MP3</em>
          </label>
          <label class="opt">
            <input v-model="trimForm.keep_original" type="checkbox" :disabled="processing" @change="dismissBannerIfSuccess" />
            <span class="box"><svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2.2 6.4l2.4 2.4 5.2-5.6"/></svg></span>
            保留原文件
          </label>
        </div>
        <div class="actions">
          <button class="btn-ghost" type="button" :disabled="processing" @click="handleClose">取消</button>
          <button
            class="btn-primary"
            :class="{ loading: processing }"
            type="button"
            :disabled="btnDisabled"
            @click="handleSubmit"
          >
            <span>{{ processing ? '正在裁剪…' : btnVerb }}</span>
            <span class="btn-chip">成片 {{ fmtShort(derived.kept) }}</span>
            <span class="btn-spinner" aria-hidden="true"></span>
          </button>
        </div>
      </footer>
    </div>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, reactive, computed, watch, nextTick, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import { videoTrimApi, type TrimVideoRequest } from '../api/videoTrim'
import { framesApi } from '../api/frames'
import VideoPlayer from './VideoPlayer.vue'

interface Props {
  modelValue: boolean
  videoId: number
  videoUrl: string
  duration: number
  videoTitle?: string
}

interface Emits {
  (e: 'update:modelValue', value: boolean): void
  (e: 'success'): void
}

type Mode = 'keep' | 'remove'
type Boundary = 'start' | 'end'

interface Cut {
  id: number
  start: number
  end: number
}

interface Segment {
  start: number
  end: number
}

interface BoundaryError {
  field: Boundary
  message: string
}

interface PreviewAction {
  act: string
  label: string
  seam?: boolean
  disabled: boolean
  title?: string
}

interface RibbonBlock {
  type: 'seg' | 'seam'
  key: string
  index: number
  name: string
  start: number
  end: number
  dur: number
  cutId: number
  cutNo: number
}

interface TaskBanner {
  type: 'processing' | 'success' | 'error'
  text: string
}

interface RulerTick {
  time: number
  percent: number
  label: string
  edge?: 'l' | 'r'
}

const props = withDefaults(defineProps<Props>(), { videoTitle: '' })
const emit = defineEmits<Emits>()

const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value)
})

const MIN_LEN = 1
const MIN_GAP = 1
const DEFAULT_NEW_CUT = 12
const clamp = (value: number, min: number, max: number) => Math.min(Math.max(value, min), max)
const pad2 = (n: number) => String(n).padStart(2, '0')

// ---------- State ----------
const playerRef = ref<InstanceType<typeof VideoPlayer> | null>(null)
const spriteUrl = ref('')
const storyboardLoading = ref(false)
const videoDuration = ref(props.duration || 0)

const mode = ref<Mode>('keep')
const keepRange = reactive({ start: 0, end: 0 })
const cuts = ref<Cut[]>([])
const nextCutId = ref(1)
const activeCutId = ref<number | null>(null)

const previewTime = ref(0)
const isPlaying = ref(false)
const activePreviewAct = ref<string | null>(null)
const seamFlashText = ref('')
const seamFlashVisible = ref(false)
const seamHit = ref(false)

const processing = ref(false)
const taskBanner = ref<TaskBanner | null>(null)

const inputError = ref<BoundaryError | null>(null)
const inputAStr = ref('')
const inputBStr = ref('')

const trimForm = reactive({
  extract_audio: false,
  keep_original: false
})

const dragState = ref<{ which: Boundary; pointerId: number; moved: boolean } | null>(null)
const stripRef = ref<HTMLElement | null>(null)
const sliderRef = ref<HTMLElement | null>(null)
const cutChipsRef = ref<HTMLElement | null>(null)
const inputARef = ref<HTMLInputElement | null>(null)
const inputBRef = ref<HTMLInputElement | null>(null)
const stripWidth = ref(0)
const chipsScrollable = ref(false)

// ---------- Timers / observers ----------
let pollingInterval: number | null = null
let boundaryTimer: number | null = null
let seamTimer: number | null = null
let closeTimer: number | null = null
let stripObserver: ResizeObserver | null = null
let skipBlurField: Boundary | null = null
let pendingSummary: { mode: Mode; kept: number; removed: number; cutCount: number; seams: number } | null = null

// ---------- Formatting ----------
const fmtInput = (sec: number): string => {
  const t = Math.max(0, Math.round(sec))
  const h = Math.floor(t / 3600)
  const m = Math.floor((t % 3600) / 60)
  const s = t % 60
  return `${pad2(h)}:${pad2(m)}:${pad2(s)}`
}
const fmtShort = (sec: number): string => {
  const t = Math.max(0, Math.round(sec))
  const h = Math.floor(t / 3600)
  const m = Math.floor((t % 3600) / 60)
  const s = t % 60
  return h > 0 ? `${h}:${pad2(m)}:${pad2(s)}` : `${pad2(m)}:${pad2(s)}`
}
const fmtInputShort = (sec: number): string => {
  const t = Math.max(0, Math.round(sec))
  return `${pad2(Math.floor(t / 60))}:${pad2(t % 60)}`
}
const fmtTenth = (sec: number): string => {
  const max = duration.value > 0 ? duration.value : Math.max(0, sec)
  const t = clamp(sec, 0, max)
  const m = Math.floor(t / 60)
  const s = Math.floor(t % 60)
  const tenth = Math.floor((t - Math.floor(t)) * 10)
  return `${pad2(m)}:${pad2(s)}.${tenth}`
}
const formatRulerTime = (seconds: number): string => {
  const total = Math.round(seconds)
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  return h > 0 ? `${h}:${pad2(m)}:${pad2(s)}` : `${pad2(m)}:${pad2(s)}`
}
const parseTimeString = (timeStr: string): number | null => {
  const str = timeStr.trim().replace(/：/g, ':')
  if (!str) return null
  if (/^\d+$/.test(str)) return Number(str)
  const parts = str.split(':')
  if (parts.length < 2 || parts.length > 3) return null
  const nums = parts.map((p) => Number(p))
  if (nums.some((n) => !Number.isFinite(n) || n < 0)) return null
  if (parts.length === 3) {
    const [h, m, s] = nums
    if (m >= 60 || s >= 60) return null
    return h * 3600 + m * 60 + s
  }
  const [m, s] = nums
  if (s >= 60) return null
  return m * 60 + s
}

// ---------- Derived data ----------
const duration = computed(() => Math.max(0, Math.floor(videoDuration.value || 0)))
const displayTitle = computed(() => props.videoTitle?.trim() || `视频 #${props.videoId}`)

const activeCut = computed<Cut | null>(() => cuts.value.find((c) => c.id === activeCutId.value) || null)
const activeCutIndex = computed(() => cuts.value.findIndex((c) => c.id === activeCutId.value))
const sumCutsLength = computed(() => cuts.value.reduce((sum, c) => sum + (c.end - c.start), 0))

const keptSegments = computed<Segment[]>(() => {
  const total = duration.value
  if (total <= 0) return []
  const segs: Segment[] = []
  let cursor = 0
  for (const cut of cuts.value) {
    if (cut.start > cursor) segs.push({ start: cursor, end: cut.start })
    cursor = Math.max(cursor, cut.end)
  }
  if (cursor < total) segs.push({ start: cursor, end: total })
  return segs
})

const derived = computed(() => {
  const total = duration.value
  if (mode.value === 'keep') {
    const kept = Math.max(0, keepRange.end - keepRange.start)
    const removed = Math.max(0, total - kept)
    return { mode: 'keep' as const, kept, removed, seams: 0 }
  }
  const removed = sumCutsLength.value
  const kept = Math.max(0, total - removed)
  const segs = keptSegments.value
  return { mode: 'remove' as const, kept, removed, seams: Math.max(0, segs.length - 1) }
})

const boundaryStart = computed(() => (mode.value === 'keep' ? keepRange.start : activeCut.value?.start ?? 0))
const boundaryEnd = computed(() => (mode.value === 'keep' ? keepRange.end : activeCut.value?.end ?? 0))

const inputsDisabled = computed(
  () => duration.value <= 0 || (mode.value === 'remove' && !activeCut.value)
)
const handlesHidden = computed(
  () => duration.value <= 0 || (mode.value === 'remove' && !activeCut.value)
)
const showFlags = computed(() => !handlesHidden.value)
const pA = computed(() =>
  handlesHidden.value || duration.value <= 0 ? 0 : clamp((boundaryStart.value / duration.value) * 100, 0, 100)
)
const pB = computed(() =>
  handlesHidden.value || duration.value <= 0 ? 0 : clamp((boundaryEnd.value / duration.value) * 100, 0, 100)
)
const flagAEdgeL = computed(() => pA.value < 7)
const flagBEdgeR = computed(() => pB.value > 93)
const flagBCollapsed = computed(() => {
  if (!showFlags.value || pA.value < 7 || pB.value > 93) return false
  const distPx = (stripWidth.value * Math.abs(pB.value - pA.value)) / 100
  return distPx < 86
})
const previewHeadPct = computed(() =>
  duration.value > 0 ? clamp((previewTime.value / duration.value) * 100, 0, 100) : 0
)
const progressPct = computed(() => previewHeadPct.value)

const pctChange = computed(() => {
  if (duration.value <= 0) return 0
  return ((derived.value.kept - duration.value) / duration.value) * 100
})
const pctChangeText = computed(() => `${pctChange.value.toFixed(1)}%`)

const labelA = computed(() => {
  if (mode.value === 'keep') return '开始时间'
  return activeCut.value ? `切段 ${activeCutIndex.value + 1} · 开始` : '移除开始'
})
const labelB = computed(() => {
  if (mode.value === 'keep') return '结束时间'
  return activeCut.value ? `切段 ${activeCutIndex.value + 1} · 结束` : '移除结束'
})
const handleALabel = computed(() =>
  mode.value === 'remove' && activeCut.value
    ? `切段 ${activeCutIndex.value + 1} 开始时间`
    : '开始时间'
)
const handleBLabel = computed(() =>
  mode.value === 'remove' && activeCut.value
    ? `切段 ${activeCutIndex.value + 1} 结束时间`
    : '结束时间'
)

const resultSub = computed(() => {
  if (mode.value === 'remove') {
    return cuts.value.length === 0
      ? '尚未添加移除段'
      : `原片 ${fmtShort(duration.value)} · 跳过 ${fmtShort(derived.value.removed)}`
  }
  return `原片 ${fmtShort(duration.value)} · 裁掉 ${fmtShort(derived.value.removed)}`
})

const btnVerb = computed(() => {
  if (mode.value === 'keep') return '开始裁剪'
  return cuts.value.length ? `移除 ${cuts.value.length} 段` : '移除区间'
})

const isValid = computed(() => {
  if (duration.value <= 0) return false
  if (mode.value === 'keep') {
    return (
      keepRange.start >= 0 &&
      keepRange.end <= duration.value &&
      keepRange.end - keepRange.start >= MIN_LEN
    )
  }
  if (!cuts.value.length) return false
  let prevEnd = -Infinity
  for (const cut of cuts.value) {
    if (cut.start < 0 || cut.end > duration.value) return false
    if (cut.end - cut.start < MIN_LEN) return false
    if (cut.start - prevEnd < MIN_GAP) return false
    prevEnd = cut.end
  }
  return derived.value.kept >= MIN_LEN
})
const btnDisabled = computed(() => processing.value || Boolean(inputError.value) || !isValid.value)

// ---------- Timeline ruler (adaptive steps, same rule as before) ----------
const RULER_STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 180, 300, 600, 900, 1800, 3600, 7200]
const RULER_MAX_INTERVALS = 7
const rulerTicks = computed<RulerTick[]>(() => {
  const total = duration.value
  if (!Number.isFinite(total) || total <= 0) return []
  const step = RULER_STEPS.find((s) => total / s <= RULER_MAX_INTERVALS) ?? RULER_STEPS[RULER_STEPS.length - 1]
  const ticks: RulerTick[] = []
  const count = Math.floor(total / step)
  for (let i = 0; i <= count; i++) {
    const t = i * step
    ticks.push({
      time: t,
      percent: Math.min((t / total) * 100, 100),
      label: formatRulerTime(t),
      edge: t <= 0 ? 'l' : t >= total - 0.0001 ? 'r' : undefined
    })
  }
  const last = ticks[ticks.length - 1]
  if (last && total - last.time >= Math.max(step * 0.55, 1)) {
    ticks.push({ time: total, percent: 100, label: formatRulerTime(total), edge: 'r' })
  }
  return ticks
})

// ---------- Free gaps & add-cut availability ----------
const freeGaps = computed(() => {
  const total = duration.value
  const gaps: { lo: number; hi: number; cap: number; center: number }[] = []
  if (total <= 1) return gaps
  for (let i = 0; i <= cuts.value.length; i++) {
    const prev = cuts.value[i - 1]
    const next = cuts.value[i]
    const lo = prev ? prev.end + MIN_GAP : 0
    const hi = next ? next.start - MIN_GAP : total
    const cap = hi - lo
    if (cap >= MIN_LEN) gaps.push({ lo, hi, cap, center: (lo + hi) / 2 })
  }
  return gaps
})
const canAddCut = computed(
  () => duration.value - MIN_LEN - sumCutsLength.value >= MIN_LEN && freeGaps.value.length > 0
)

// ---------- Ribbon blocks ----------
const ribbonBlocks = computed<RibbonBlock[]>(() => {
  if (mode.value !== 'remove') return []
  const segs = keptSegments.value
  const blocks: RibbonBlock[] = []
  segs.forEach((seg, i) => {
    if (i > 0) {
      const cut = cuts.value.find((c) => c.end === seg.start)
      if (cut) {
        blocks.push({
          type: 'seam', key: `seam-${cut.id}`, index: i, name: '', start: 0, end: 0,
          dur: cut.end - cut.start, cutId: cut.id,
          cutNo: cuts.value.findIndex((c) => c.id === cut.id) + 1
        })
      }
    }
    blocks.push({
      type: 'seg', key: `seg-${i}-${seg.start}-${seg.end}`, index: i,
      name: segs.length === 1 ? '保留片段' : `保留 ${i + 1}`,
      start: seg.start, end: seg.end, dur: seg.end - seg.start,
      cutId: 0, cutNo: 0
    })
  })
  return blocks
})
const ribbonCaption = computed(() => {
  if (mode.value === 'keep') return '1 段 · 无拼接'
  if (!cuts.value.length) return '保留全片 · 尚未移除'
  return `保留 ${keptSegments.value.length} 段 · 接缝 ${derived.value.seams} 处 · 跳过 ${fmtShort(derived.value.removed)}`
})

// ---------- Preview actions ----------
const previewActions = computed<PreviewAction[]>(() => {
  if (duration.value <= 0) return []
  if (mode.value === 'keep') {
    return [
      { act: 'start10', label: '起点 · 10s', disabled: false },
      { act: 'end10', label: '终点 · 10s', disabled: false }
    ]
  }
  const ac = activeCut.value
  if (!ac) return []
  const seamable = ac.start > 0 && ac.end < duration.value
  return [
    {
      act: 'before3', label: '切段前 3s', disabled: ac.start <= 0,
      title: ac.start <= 0 ? '切段从片头开始，没有前段可试播' : '试播当前切段开始前 3 秒'
    },
    {
      act: 'after3', label: '切段后 3s', disabled: ac.end >= duration.value,
      title: ac.end >= duration.value ? '切段到片尾结束，没有后段可试播' : '试播当前切段结束后 3 秒'
    },
    {
      act: 'seam', label: '接缝连播', seam: true, disabled: !seamable,
      title: seamable ? '试播当前切段的接缝：跳过该段后前后直接拼接' : '该切段位于片头或片尾，没有接缝可试播'
    }
  ]
})

const previewLabelText = computed(() => {
  if (isPlaying.value && activePreviewAct.value) {
    const labels: Record<string, string> = {
      start10: '试播：起点 10s',
      end10: '试播：终点 10s',
      before3: '试播：切段前 3s',
      after3: '试播：切段后 3s',
      seam: '试播：接缝连播',
      boundary: '试播：边界 1s'
    }
    return labels[activePreviewAct.value] || '预览中'
  }
  return isPlaying.value ? '预览中' : '预览就绪'
})

// ============================================================
// Playback bridge
// ============================================================
function seekPreview(t: number) {
  const max = duration.value > 0 ? duration.value : Math.max(0, t)
  const target = clamp(t, 0, max)
  previewTime.value = target
  playerRef.value?.seek(target)
}

function stopPreview() {
  if (boundaryTimer !== null) {
    window.clearTimeout(boundaryTimer)
    boundaryTimer = null
  }
  playerRef.value?.pause()
  activePreviewAct.value = null
  isPlaying.value = false
}

function playClip(from: number, to: number, act: string, options: { skipFrom?: number; skipTo?: number; cutNumber?: number } = {}) {
  if (!props.videoUrl || duration.value <= 0) return
  const start = clamp(from, 0, duration.value)
  const end = clamp(to, 0, duration.value)
  if (end <= start) return
  activePreviewAct.value = act
  previewTime.value = start
  playerRef.value?.playRange(start, end, options)
}

function onPlayerTime(t: number) {
  const max = duration.value > 0 ? duration.value : Math.max(0, t)
  previewTime.value = clamp(t, 0, max)
}

function onPlayingChange(playing: boolean) {
  isPlaying.value = playing
}

function onClipEnd() {
  activePreviewAct.value = null
  isPlaying.value = false
}

let seamFlashTimer: number | null = null
function onPlayerSkip(payload: { skipped: number; cutNumber?: number }) {
  const prefix = payload.cutNumber ? `切段 ${payload.cutNumber} · ` : ''
  seamFlashText.value = `${prefix}跳过 ${fmtShort(payload.skipped)}，前后直接拼接`
  seamFlashVisible.value = true
  seamHit.value = true
  if (seamFlashTimer !== null) window.clearTimeout(seamFlashTimer)
  seamFlashTimer = window.setTimeout(() => {
    seamFlashVisible.value = false
    seamHit.value = false
  }, 1400)
}

function handleTogglePlay() {
  if (processing.value || !props.videoUrl || duration.value <= 0) return
  if (isPlaying.value) {
    stopPreview()
    return
  }
  activePreviewAct.value = null
  playerRef.value?.togglePlay()
}

function runPreviewAction(act: string) {
  if (!props.videoUrl || duration.value <= 0 || processing.value) return
  if (act === 'start10') {
    playClip(keepRange.start, Math.min(duration.value, keepRange.start + 10), 'start10')
    return
  }
  if (act === 'end10') {
    const from = Math.max(0, keepRange.end - 10)
    playClip(from, keepRange.end, 'end10')
    return
  }
  const ac = activeCut.value
  if (!ac) return
  const cutNumber = activeCutIndex.value + 1
  if (act === 'before3') {
    if (ac.start <= 0) return
    playClip(Math.max(0, ac.start - 3), ac.start, 'before3', { cutNumber })
  } else if (act === 'after3') {
    if (ac.end >= duration.value) return
    playClip(ac.end, Math.min(duration.value, ac.end + 3), 'after3', { cutNumber })
  } else if (act === 'seam') {
    if (ac.start <= 0 || ac.end >= duration.value) return
    playClip(Math.max(0, ac.start - 2.5), Math.min(duration.value, ac.end + 2.5), 'seam', {
      skipFrom: ac.start,
      skipTo: ac.end,
      cutNumber
    })
  }
}

function onPreviewAction(act: string) {
  if (processing.value || !props.videoUrl) return
  if (isPlaying.value && activePreviewAct.value === act) {
    stopPreview()
    return
  }
  runPreviewAction(act)
}

function boundaryPreview(which: Boundary) {
  if (boundaryTimer !== null) window.clearTimeout(boundaryTimer)
  boundaryTimer = window.setTimeout(() => {
    boundaryTimer = null
    if (processing.value || !props.videoUrl || duration.value <= 0) return
    if (mode.value === 'keep') {
      if (which === 'start') {
        playClip(keepRange.start, Math.min(duration.value, keepRange.start + 1), 'boundary')
      } else {
        const from = Math.max(keepRange.start, keepRange.end - 1)
        playClip(from, keepRange.end, 'boundary')
      }
      return
    }
    const ac = activeCut.value
    if (!ac) return
    const cutNumber = activeCutIndex.value + 1
    if (which === 'start') {
      const from = Math.max(0, ac.start - 1)
      if (ac.start - from < 0.2) {
        playClip(0, Math.min(1, duration.value), 'boundary', { cutNumber })
      } else {
        playClip(from, ac.start, 'boundary', { cutNumber })
      }
    } else {
      playClip(ac.end, Math.min(duration.value, ac.end + 1), 'boundary', { cutNumber })
    }
  }, 150)
}

// ============================================================
// Boundary constraints & mutations
// ============================================================
function clampKeepBoundary(which: Boundary, raw: number): number {
  const v = Math.round(raw)
  if (which === 'start') return clamp(v, 0, keepRange.end - MIN_LEN)
  return clamp(v, keepRange.start + MIN_LEN, duration.value)
}

function clampCutBoundary(cut: Cut, which: Boundary, raw: number): number {
  const idx = cuts.value.findIndex((c) => c.id === cut.id)
  const prev = cuts.value[idx - 1]
  const next = cuts.value[idx + 1]
  const others = sumCutsLength.value - (cut.end - cut.start)
  const maxLen = duration.value - MIN_LEN - others
  const v = Math.round(raw)
  if (which === 'start') {
    const lo = Math.max(prev ? prev.end + MIN_GAP : 0, cut.end - maxLen)
    const hi = cut.end - MIN_LEN
    return clamp(v, lo, hi)
  }
  const lo = cut.start + MIN_LEN
  const hi = Math.min(next ? next.start - MIN_GAP : duration.value, cut.start + maxLen)
  return clamp(v, lo, hi)
}

function clampBoundary(which: Boundary, raw: number): number {
  if (mode.value === 'keep') return clampKeepBoundary(which, raw)
  const ac = activeCut.value
  if (!ac) return 0
  return clampCutBoundary(ac, which, raw)
}

function getBoundaryValue(which: Boundary): number {
  return which === 'start' ? boundaryStart.value : boundaryEnd.value
}

function setBoundaryValue(which: Boundary, value: number) {
  if (mode.value === 'keep') {
    if (which === 'start') keepRange.start = value
    else keepRange.end = value
    return
  }
  const ac = activeCut.value
  if (!ac) return
  if (which === 'start') ac.start = value
  else ac.end = value
}

function clearInputError() {
  if (inputError.value) {
    inputError.value = null
    if (mode.value === 'remove' && !activeCut.value) syncInputs()
  }
}

function dismissBanner() {
  taskBanner.value = null
}
function dismissBannerIfSuccess() {
  if (taskBanner.value?.type === 'success') taskBanner.value = null
}

function applyBoundary(
  which: Boundary,
  rawValue: number,
  options: { preview?: boolean; source?: 'drag' | 'nudge' | 'keyboard' | 'strip' | 'commit' } = {}
) {
  const { preview = true, source = 'nudge' } = options
  if (processing.value) return
  if (mode.value === 'remove' && !activeCut.value) return
  clearInputError()
  const prev = getBoundaryValue(which)
  const next = clampBoundary(which, rawValue)
  if (next === prev) return
  setBoundaryValue(which, next)
  dismissBannerIfSuccess()
  if (source === 'drag') previewTime.value = next
  if (preview) boundaryPreview(which)
}

// ============================================================
// Inputs sync / commit
// ============================================================
function syncInputs() {
  if (inputsDisabled.value) {
    inputAStr.value = ''
    inputBStr.value = ''
    return
  }
  if (inputError.value?.field !== 'start') inputAStr.value = fmtInput(boundaryStart.value)
  if (inputError.value?.field !== 'end') inputBStr.value = fmtInput(boundaryEnd.value)
}

watch([boundaryStart, boundaryEnd, mode, activeCutId, inputsDisabled], () => {
  syncInputs()
  nextTick(updateChipView)
})

function onInputInput(which: Boundary, ev: Event) {
  const value = (ev.target as HTMLInputElement).value
  if (which === 'start') inputAStr.value = value
  else inputBStr.value = value
}

function onInputFocus(ev: Event) {
  const el = ev.target as HTMLInputElement
  if (el.disabled) return
  el.select()
}

function onInputBlur(which: Boundary) {
  if (skipBlurField === which) {
    skipBlurField = null
    return
  }
  commitInput(which)
}

function onInputKeydown(which: Boundary, ev: KeyboardEvent) {
  const el = ev.target as HTMLInputElement
  if (el.disabled || processing.value) return
  if (ev.key === 'Enter') {
    ev.preventDefault()
    el.blur()
  } else if (ev.key === 'Escape') {
    ev.preventDefault()
    skipBlurField = which
    inputError.value = null
    syncInputs()
    el.blur()
  } else if (ev.key === 'ArrowUp' || ev.key === 'ArrowDown') {
    ev.preventDefault()
    nudge(which, (ev.key === 'ArrowUp' ? 1 : -1) * (ev.shiftKey ? 10 : 1))
  }
}

function commitInput(which: Boundary) {
  if (processing.value) return
  const isRemove = mode.value === 'remove'
  const ac = activeCut.value
  if (isRemove && !ac) return
  const rawText = which === 'start' ? inputAStr.value : inputBStr.value
  const raw = parseTimeString(rawText)
  const idxNo = isRemove ? activeCutIndex.value + 1 : 0
  const label = isRemove
    ? `切段 ${idxNo}${which === 'start' ? '开始' : '结束'}`
    : which === 'start' ? '开始时间' : '结束时间'
  const fail = (message: string) => {
    inputError.value = { field: which, message }
    nextTick(() => {
      const el = which === 'start' ? inputARef.value : inputBRef.value
      el?.focus()
      el?.select()
    })
  }

  if (raw === null) {
    fail(`${label}格式无效，请输入 HH:MM:SS（例如 00:00:34）`)
    return
  }
  const v = Math.round(raw)
  if (v < 0 || v > duration.value) {
    fail(`${label}需在 00:00:00 至 ${fmtInput(duration.value)} 之间`)
    return
  }

  if (!isRemove) {
    if (which === 'start') {
      if (v > keepRange.end - MIN_LEN) {
        fail('开始时间需早于结束时间至少 1 秒')
        return
      }
    } else if (v < keepRange.start + MIN_LEN) {
      fail('结束时间需晚于开始时间至少 1 秒')
      return
    }
    inputError.value = null
    if (v === getBoundaryValue(which)) {
      syncInputs()
      return
    }
    stopPreview()
    setBoundaryValue(which, v)
    dismissBannerIfSuccess()
    boundaryPreview(which)
    return
  }

  const idx = activeCutIndex.value
  const prevCut = cuts.value[idx - 1]
  const nextCut = cuts.value[idx + 1]
  const others = sumCutsLength.value - (ac!.end - ac!.start)
  if (which === 'start') {
    if (v > ac!.end - MIN_LEN) {
      fail(`切段 ${idxNo} 开始需早于结束至少 1 秒`)
      return
    }
    if (prevCut && v < prevCut.end + MIN_GAP) {
      fail(`切段 ${idxNo} 开始需晚于切段 ${idxNo - 1} 结束至少 ${MIN_GAP} 秒`)
      return
    }
    if (duration.value - (others + (ac!.end - v)) < MIN_LEN) {
      fail('移除后成片至少需要保留 1 秒内容')
      return
    }
  } else {
    if (v < ac!.start + MIN_LEN) {
      fail(`切段 ${idxNo} 结束需晚于开始至少 1 秒`)
      return
    }
    if (nextCut && v > nextCut.start - MIN_GAP) {
      fail(`切段 ${idxNo} 结束需早于切段 ${idxNo + 1} 开始至少 ${MIN_GAP} 秒`)
      return
    }
    if (duration.value - (others + (v - ac!.start)) < MIN_LEN) {
      fail('移除后成片至少需要保留 1 秒内容')
      return
    }
  }

  inputError.value = null
  if (v === getBoundaryValue(which)) {
    syncInputs()
    return
  }
  stopPreview()
  setBoundaryValue(which, v)
  dismissBannerIfSuccess()
  boundaryPreview(which)
}

function nudge(which: Boundary, delta: number) {
  if (processing.value) return
  if (mode.value === 'remove' && !activeCut.value) return
  inputError.value = null
  applyBoundary(which, getBoundaryValue(which) + delta, { preview: true, source: 'nudge' })
}

function onStepClick(which: Boundary, baseDelta: number, ev: MouseEvent) {
  if (processing.value || inputsDisabled.value) return
  nudge(which, baseDelta * (ev.shiftKey ? 10 : 1))
}

// ============================================================
// Cut management
// ============================================================
function selectCut(id: number) {
  if (processing.value) return
  const cut = cuts.value.find((c) => c.id === id)
  if (!cut || activeCutId.value === id) return
  stopPreview()
  inputError.value = null
  dismissBannerIfSuccess()
  activeCutId.value = id
  seekPreview(cut.start)
  nextTick(updateChipView)
}

function addCutAt(time: number, options: { strict?: boolean } = {}): boolean {
  if (processing.value || duration.value <= 0) return false
  const total = duration.value
  const maxNew = total - MIN_LEN - sumCutsLength.value
  if (maxNew < MIN_LEN) return false
  const gaps = freeGaps.value
  if (!gaps.length) return false
  let gap = gaps.find((g) => time >= g.lo && time <= g.hi)
  if (!gap) {
    if (options.strict) return false
    gap = gaps.reduce((a, b) => (b.cap > a.cap ? b : a), gaps[0])
  }
  const len = Math.min(DEFAULT_NEW_CUT, gap.cap, maxNew)
  if (len < MIN_LEN) return false
  const maxStart = gap.hi - len
  const start = Math.round(clamp(clamp(time - len / 2, gap.lo, maxStart), gap.lo, maxStart))
  const end = start + len
  stopPreview()
  inputError.value = null
  dismissBannerIfSuccess()
  const cut: Cut = { id: nextCutId.value++, start, end }
  cuts.value = [...cuts.value, cut].sort((a, b) => a.start - b.start || a.end - b.end)
  activeCutId.value = cut.id
  seekPreview(cut.start)
  nextTick(updateChipView)
  return true
}

function deleteCut(id: number) {
  if (processing.value) return
  const idx = cuts.value.findIndex((c) => c.id === id)
  if (idx < 0) return
  stopPreview()
  inputError.value = null
  dismissBannerIfSuccess()
  const wasActive = activeCutId.value === id
  const nextCuts = cuts.value.filter((c) => c.id !== id)
  cuts.value = nextCuts
  if (wasActive) {
    const next = nextCuts[idx] || nextCuts[idx - 1] || null
    activeCutId.value = next ? next.id : null
    if (next) seekPreview(next.start)
  }
  nextTick(updateChipView)
}

function onAddCutClick() {
  if (processing.value || !canAddCut.value) return
  addCutAt(previewTime.value, { strict: false })
}

function onSeamClick(cutId: number) {
  if (processing.value || duration.value <= 0) return
  if (activeCutId.value !== cutId) selectCut(cutId)
  runPreviewAction('seam')
}

// ---------- chips scroll / overflow ----------
function updateChipView() {
  const el = cutChipsRef.value
  if (!el || mode.value !== 'remove') {
    chipsScrollable.value = false
    return
  }
  const overflow = el.scrollWidth > el.clientWidth + 1
  chipsScrollable.value = overflow
  const activeChip = el.querySelector<HTMLElement>('.cut-chip.active')
  if (activeChip) {
    const wrapRect = el.getBoundingClientRect()
    const chipRect = activeChip.getBoundingClientRect()
    if (chipRect.left < wrapRect.left) el.scrollLeft -= wrapRect.left - chipRect.left + 8
    else if (chipRect.right > wrapRect.right) el.scrollLeft += chipRect.right - wrapRect.right + 8
  }
}

// ---------- timeline hit geometry ----------
function timeFromClientX(clientX: number, el: HTMLElement | null): number {
  if (!el || duration.value <= 0) return 0
  const rect = el.getBoundingClientRect()
  if (!rect.width) return 0
  return clamp(((clientX - rect.left) / rect.width) * duration.value, 0, duration.value)
}
const pctOf = (value: number, span = duration.value) => (span > 0 ? clamp((value / span) * 100, 0, 100) : 0)
const stripSegStyle = (seg: Segment) => ({ left: `${pctOf(seg.start)}%`, width: `${pctOf(seg.end - seg.start)}%` })
const stripCutStyle = (cut: Cut) => ({ left: `${pctOf(cut.start)}%`, width: `${pctOf(cut.end - cut.start)}%` })

// ============================================================
// Pointer interactions (handles, slider track, strip)
// ============================================================
function onWindowPointerMove(ev: PointerEvent) {
  const ds = dragState.value
  if (!ds || ev.pointerId !== ds.pointerId || !sliderRef.value || duration.value <= 0) return
  const rect = sliderRef.value.getBoundingClientRect()
  if (!rect.width) return
  const raw = clamp((ev.clientX - rect.left) / rect.width, 0, 1) * duration.value
  const next = clampBoundary(ds.which, raw)
  const prev = getBoundaryValue(ds.which)
  if (next !== prev) {
    ds.moved = true
    inputError.value = null
    dismissBannerIfSuccess()
    setBoundaryValue(ds.which, next)
    previewTime.value = next
  }
}

function onWindowPointerEnd(ev: PointerEvent) {
  const ds = dragState.value
  if (!ds || ev.pointerId !== ds.pointerId) return
  window.removeEventListener('pointermove', onWindowPointerMove)
  window.removeEventListener('pointerup', onWindowPointerEnd)
  window.removeEventListener('pointercancel', onWindowPointerEnd)
  const { moved, which } = ds
  dragState.value = null
  if (moved) boundaryPreview(which)
}

function startHandleDrag(which: Boundary, ev: PointerEvent) {
  if (processing.value || handlesHidden.value) return
  ev.preventDefault()
  stopPreview()
  inputError.value = null
  dismissBannerIfSuccess()
  dragState.value = { which, pointerId: ev.pointerId, moved: false }
  window.addEventListener('pointermove', onWindowPointerMove)
  window.addEventListener('pointerup', onWindowPointerEnd)
  window.addEventListener('pointercancel', onWindowPointerEnd)
}

function removeDragListeners() {
  window.removeEventListener('pointermove', onWindowPointerMove)
  window.removeEventListener('pointerup', onWindowPointerEnd)
  window.removeEventListener('pointercancel', onWindowPointerEnd)
  dragState.value = null
}

function onSliderPointerdown(ev: PointerEvent) {
  if (processing.value || duration.value <= 0) return
  const target = ev.target as HTMLElement
  if (target.closest('.handle')) return
  const t = timeFromClientX(ev.clientX, sliderRef.value)
  if (mode.value === 'remove') {
    const hit = cuts.value.find((c) => t >= c.start && t <= c.end)
    if (hit) {
      selectCut(hit.id)
      return
    }
  }
  stopPreview()
  seekPreview(t)
}

function onHandleKeydown(which: Boundary, ev: KeyboardEvent) {
  if (processing.value || handlesHidden.value) return
  const step = ev.shiftKey ? 10 : 1
  if (ev.key === 'ArrowLeft' || ev.key === 'ArrowDown') {
    ev.preventDefault()
    applyBoundary(which, getBoundaryValue(which) - step, { preview: true, source: 'keyboard' })
  } else if (ev.key === 'ArrowRight' || ev.key === 'ArrowUp') {
    ev.preventDefault()
    applyBoundary(which, getBoundaryValue(which) + step, { preview: true, source: 'keyboard' })
  } else if (ev.key === 'Home') {
    ev.preventDefault()
    const target = which === 'start' ? 0 : boundaryStart.value + MIN_LEN
    applyBoundary(which, target, { preview: true, source: 'keyboard' })
  } else if (ev.key === 'End') {
    ev.preventDefault()
    const target = which === 'start' ? boundaryEnd.value - MIN_LEN : duration.value
    applyBoundary(which, target, { preview: true, source: 'keyboard' })
  }
}

function onStripClick(ev: MouseEvent) {
  if (processing.value || duration.value <= 0) return
  const target = ev.target as HTMLElement
  if (target.closest('.cut-zone')) return
  const t = timeFromClientX(ev.clientX, stripRef.value)
  if (mode.value === 'remove') {
    stopPreview()
    seekPreview(t)
    return
  }
  stopPreview()
  const distStart = Math.abs(t - keepRange.start)
  const distEnd = Math.abs(t - keepRange.end)
  const which: Boundary = distStart <= distEnd ? 'start' : 'end'
  applyBoundary(which, t, { preview: true, source: 'strip' })
}

function onStripDblClick(ev: MouseEvent) {
  if (processing.value || mode.value !== 'remove' || duration.value <= 0) return
  const target = ev.target as HTMLElement
  if (target.closest('.cut-zone')) return
  ev.preventDefault()
  window.getSelection()?.removeAllRanges?.()
  const t = timeFromClientX(ev.clientX, stripRef.value)
  addCutAt(t, { strict: true })
}

// ============================================================
// Mode switching
// ============================================================
function setMode(next: Mode) {
  if (mode.value === next || processing.value) return
  stopPreview()
  inputError.value = null
  dismissBannerIfSuccess()
  mode.value = next
  if (next === 'remove') {
    if (cuts.value.length && !activeCut.value) activeCutId.value = cuts.value[0].id
    const ac = activeCut.value
    seekPreview(ac ? ac.start : 0)
    nextTick(updateChipView)
  } else {
    seekPreview(keepRange.start)
  }
}

// ============================================================
// Storyboard loading / preview resources
// ============================================================
function revokeSprite() {
  if (spriteUrl.value) {
    URL.revokeObjectURL(spriteUrl.value)
    spriteUrl.value = ''
  }
}

function clearPreviewResource() {
  revokeSprite()
  storyboardLoading.value = false
}

async function loadStoryboard() {
  storyboardLoading.value = true
  try {
    const meta = (await framesApi.getStoryboard(props.videoId)).data
    const newDur = meta.duration > 0 ? Math.floor(meta.duration) : 0
    if (newDur > 0) {
      const oldDur = duration.value
      const wasFull = keepRange.start === 0 && (keepRange.end === oldDur || oldDur === 0)
      videoDuration.value = newDur
      if (wasFull) {
        keepRange.start = 0
        keepRange.end = newDur
      } else {
        keepRange.start = clamp(keepRange.start, 0, Math.max(newDur - MIN_LEN, 0))
        keepRange.end = clamp(keepRange.end, keepRange.start + MIN_LEN, newDur)
      }
      previewTime.value = clamp(previewTime.value, 0, newDur)
    }
    const blob = (await framesApi.getSpriteBlob(props.videoId)).data
    const url = URL.createObjectURL(new Blob([blob], { type: 'image/jpeg' }))
    const old = spriteUrl.value
    spriteUrl.value = url
    if (old) URL.revokeObjectURL(old)
  } catch {
    revokeSprite()
  } finally {
    storyboardLoading.value = false
  }
}

// ============================================================
// Resize observer
// ============================================================
function setupStripObserver() {
  teardownStripObserver()
  if (!stripRef.value) {
    stripWidth.value = 0
    return
  }
  stripWidth.value = stripRef.value.clientWidth
  if ('ResizeObserver' in window) {
    stripObserver = new ResizeObserver(() => {
      stripWidth.value = stripRef.value?.clientWidth || 0
      updateChipView()
    })
    stripObserver.observe(stripRef.value)
  }
}
function teardownStripObserver() {
  stripObserver?.disconnect()
  stripObserver = null
}

// ============================================================
// Polling & submit
// ============================================================
function stopPolling() {
  if (pollingInterval !== null) {
    window.clearInterval(pollingInterval)
    pollingInterval = null
  }
}

function startPolling(taskId: number) {
  stopPolling()
  pollingInterval = window.setInterval(async () => {
    try {
      const res = await videoTrimApi.getTrimTask(taskId)
      const task = res.data
      if (task.status === 'completed' || task.status === 'failed') {
        stopPolling()
        processing.value = false
        if (task.status === 'completed') {
          const summary = pendingSummary
          if (summary && summary.mode === 'remove') {
            taskBanner.value = {
              type: 'success',
              text: `裁剪完成 · 已生成成片 ${fmtShort(summary.kept)}，已移除 ${summary.cutCount} 段（${fmtShort(summary.removed)}）并拼接完成`
            }
          } else if (summary) {
            taskBanner.value = {
              type: 'success',
              text: `裁剪完成 · 已生成成片 ${fmtShort(summary.kept)}`
            }
          } else {
            taskBanner.value = { type: 'success', text: '裁剪完成' }
          }
          ElMessage.success('视频裁剪完成！')
          if (closeTimer !== null) window.clearTimeout(closeTimer)
          closeTimer = window.setTimeout(() => {
            closeTimer = null
            emit('success')
            handleClose()
          }, 2000)
        } else {
          const msg = task.error_message || '未知错误'
          taskBanner.value = { type: 'error', text: `视频裁剪失败：${msg}` }
          ElMessage.error('视频裁剪失败：' + msg)
        }
      }
    } catch (error) {
      console.error('Failed to poll task status:', error)
    }
  }, 1500)
}

async function handleSubmit() {
  if (processing.value || inputError.value || !isValid.value) {
    if (!isValid.value) ElMessage.warning(mode.value === 'remove' ? '请添加有效的移除区间' : '请选择有效的裁剪范围')
    return
  }
  stopPreview()
  clearInputError()
  taskBanner.value = null

  const snapshot = {
    mode: mode.value,
    kept: derived.value.kept,
    removed: derived.value.removed,
    cutCount: cuts.value.length,
    seams: derived.value.seams
  }
  pendingSummary = snapshot

  const payload: TrimVideoRequest = {
    mode: mode.value,
    start_time: mode.value === 'keep' ? keepRange.start : 0,
    end_time: mode.value === 'keep' ? keepRange.end : duration.value,
    extract_audio: trimForm.extract_audio,
    keep_original: trimForm.keep_original
  }
  if (mode.value === 'remove') {
    payload.remove_segments = cuts.value.map((c) => ({ start: c.start, end: c.end }))
  }

  processing.value = true
  taskBanner.value = {
    type: 'processing',
    text: mode.value === 'remove'
      ? `正在生成成片 · 移除 ${snapshot.cutCount} 段 / 拼接 ${snapshot.seams} 处`
      : `正在裁剪视频 · 保留 ${fmtShort(snapshot.kept)}`
  }
  try {
    const res = await videoTrimApi.trimVideo(props.videoId, payload)
    const task = res.data
    startPolling(task.id)
  } catch (error: any) {
    processing.value = false
    pendingSummary = null
    taskBanner.value = null
    const msg = error?.response?.data?.detail || '创建裁剪任务失败'
    ElMessage.error(msg)
  }
}

// ============================================================
// Open / close lifecycle
// ============================================================
function clearTimers() {
  if (boundaryTimer !== null) { window.clearTimeout(boundaryTimer); boundaryTimer = null }
  if (seamTimer !== null) { window.clearTimeout(seamTimer); seamTimer = null }
  if (seamFlashTimer !== null) { window.clearTimeout(seamFlashTimer); seamFlashTimer = null }
  if (closeTimer !== null) { window.clearTimeout(closeTimer); closeTimer = null }
}

function resetForOpen() {
  mode.value = 'keep'
  keepRange.start = 0
  keepRange.end = duration.value
  cuts.value = []
  nextCutId.value = 1
  activeCutId.value = null
  previewTime.value = 0
  isPlaying.value = false
  activePreviewAct.value = null
  seamFlashText.value = ''
  seamFlashVisible.value = false
  seamHit.value = false
  processing.value = false
  taskBanner.value = null
  inputError.value = null
  trimForm.extract_audio = false
  trimForm.keep_original = false
  dragState.value = null
  skipBlurField = null
  pendingSummary = null
  chipsScrollable.value = false
  syncInputs()
}

function handleClose() {
  if (processing.value) return
  stopPreview()
  visible.value = false
}

watch(visible, (open) => {
  if (open) {
    stopPolling()
    stopPreview()
    clearTimers()
    clearPreviewResource()
    removeDragListeners()
    videoDuration.value = props.duration || 0
    resetForOpen()
    nextTick(() => {
      setupStripObserver()
      updateChipView()
      loadStoryboard()
    })
  } else {
    stopPolling()
    stopPreview()
    clearPreviewResource()
    clearTimers()
    teardownStripObserver()
    removeDragListeners()
  }
})

onUnmounted(() => {
  stopPolling()
  stopPreview()
  clearPreviewResource()
  clearTimers()
  teardownStripObserver()
  removeDragListeners()
})
</script>

<style scoped>

  /* ============================================================
     Design tokens — MediaStack "TRIM DESK" 精密剪辑台
     方向：工业实用 / 高密度仪表感，锁定现有产品深蓝 + 绯红 + 紫罗兰
     记忆点：rubylith 式红膜遮罩 + "成片结构" 拼缝带
     ============================================================ */
  .trim-desk {
    --bg-0: #060912;
    --bg-1: #0a0f1c;
    --surface-0: #0d1322;
    --surface-1: #11192b;
    --surface-2: #17213a;
    --line-1: rgba(255, 255, 255, 0.07);
    --line-2: rgba(255, 255, 255, 0.12);
    --line-3: rgba(255, 255, 255, 0.2);

    --text-1: #f2f5fa;
    --text-2: #b9c4d7;
    --text-3: #8b97ad;

    --crimson: #e94560;
    --crimson-hi: #ff6b82;
    --crimson-soft: #ffd0d8;
    --violet: #8b5cf6;
    --violet-hi: #a78bfa;
    --violet-soft: #ede9fe;
    --green: #34d399;
    --green-soft: #a7f3d0;
    --grad-action: linear-gradient(135deg, #c92c4c 0%, #7c3aed 100%);

    --radius-sm: 6px;
    --radius-md: 9px;
    --radius-lg: 14px;
    --radius-xl: 18px;

    --space-1: 4px;
    --space-2: 8px;
    --space-3: 12px;
    --space-4: 16px;
    --space-5: 20px;
    --space-6: 24px;

    --shadow-1: 0 2px 8px rgba(0, 0, 0, 0.28);
    --shadow-2: 0 12px 32px rgba(0, 0, 0, 0.4);
    --shadow-3: 0 36px 90px rgba(0, 0, 0, 0.62), 0 0 0 1px rgba(0, 0, 0, 0.45);

    --font-display: 'Bahnschrift', 'DIN Alternate', 'Microsoft YaHei UI', sans-serif;
    --font-mono: 'Consolas', 'Cascadia Mono', 'SF Mono', 'Menlo', monospace;
    --font-zh: 'Microsoft YaHei UI', 'PingFang SC', 'Noto Sans CJK SC', 'Segoe UI', sans-serif;

    --ease-out: cubic-bezier(0.16, 1, 0.3, 1);
    --dur-fast: 160ms;
    --dur-base: 300ms;
    --dur-slow: 640ms;
  }

  * { box-sizing: border-box; }

  html, body { min-height: 100%; }

  body {
    margin: 0;
    color: var(--text-1);
    font-family: var(--font-zh);
    font-size: 14px;
    line-height: 1.5;
    background:
      radial-gradient(920px 560px at 8% -12%, rgba(233, 69, 96, 0.22), transparent 62%),
      radial-gradient(820px 640px at 98% 4%, rgba(139, 92, 246, 0.2), transparent 60%),
      radial-gradient(1000px 700px at 50% 118%, rgba(59, 130, 246, 0.11), transparent 64%),
      var(--bg-0);
    overflow-x: hidden;
  }

  /* Atmosphere: engineering grid + film grain */
  body::before {
    content: "";
    position: fixed;
    inset: 0;
    pointer-events: none;
    z-index: 0;
    background-image:
      linear-gradient(rgba(233, 69, 96, 0.045) 1px, transparent 1px),
      linear-gradient(90deg, rgba(139, 92, 246, 0.045) 1px, transparent 1px);
    background-size: 64px 64px;
    mask-image: radial-gradient(ellipse 78% 62% at 50% 42%, black 25%, transparent 100%);
    -webkit-mask-image: radial-gradient(ellipse 78% 62% at 50% 42%, black 25%, transparent 100%);
  }

  body::after {
    content: "";
    position: fixed;
    inset: 0;
    pointer-events: none;
    z-index: 0;
    opacity: 0.035;
    mix-blend-mode: overlay;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E");
  }




  /* ============================================================
     Dialog shell
     ============================================================ */
  /* root .trim-desk rules are defined in the component section below */

  .trim-desk::before {
    content: "";
    position: absolute;
    top: 0; left: 24px; right: 24px;
    height: 1px;
    background: linear-gradient(90deg, transparent, rgba(255, 107, 130, 0.75) 22%, rgba(167, 139, 250, 0.7) 62%, transparent);
    pointer-events: none;
    z-index: 2;
  }

  /* 模式驱动的语义强调色：保留=紫罗兰，移除=绯红 */
  .trim-desk[data-mode="keep"] { --mode-accent: var(--violet-hi); --mode-accent-rgb: 167, 139, 250; }
  .trim-desk[data-mode="remove"] { --mode-accent: var(--crimson-hi); --mode-accent-rgb: 255, 107, 130; }

  /* Header */
  .dlg-head {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 20px 24px 16px;
    flex-shrink: 0;
  }

  .head-badge {
    width: 44px; height: 44px;
    flex-shrink: 0;
    display: grid;
    place-items: center;
    border-radius: 12px;
    color: var(--crimson-hi);
    background:
      linear-gradient(180deg, rgba(233, 69, 96, 0.2), rgba(233, 69, 96, 0.06));
    border: 1px solid rgba(255, 107, 130, 0.34);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.1), 0 8px 20px rgba(233, 69, 96, 0.16);
  }
  .head-badge svg { width: 22px; height: 22px; }

  .head-main { flex: 1; min-width: 0; }
  .head-title-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .dlg-title {
    margin: 0;
    font-size: 21px;
    font-weight: 700;
    letter-spacing: 0.01em;
    line-height: 1.2;
    color: #fff;
  }
  .head-tag {
    font-family: var(--font-mono);
    font-size: 9.5px;
    letter-spacing: 0.16em;
    color: var(--text-3);
    border: 1px solid var(--line-2);
    border-radius: 999px;
    padding: 2px 7px;
  }
  .head-meta {
    margin: 4px 0 0;
    display: flex;
    align-items: center;
    gap: 7px;
    flex-wrap: wrap;
    font-size: 12px;
    color: var(--text-3);
  }
  .head-meta .file-name {
    font-family: var(--font-mono);
    font-size: 12px;
    color: var(--text-2);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 34ch;
  }
  .head-meta b { color: var(--text-1); font-weight: 600; font-variant-numeric: tabular-nums; }
  .head-meta .sep { opacity: 0.45; }

  .icon-btn {
    width: 40px; height: 40px;
    flex-shrink: 0;
    display: grid;
    place-items: center;
    border-radius: 10px;
    border: 1px solid transparent;
    background: transparent;
    color: var(--text-3);
    cursor: pointer;
    transition: background var(--dur-fast), color var(--dur-fast), border-color var(--dur-fast);
  }
  .icon-btn:hover { background: rgba(255, 255, 255, 0.06); color: #fff; border-color: var(--line-1); }
  .icon-btn svg { width: 17px; height: 17px; }
  .icon-btn:focus-visible { outline: 2px solid var(--violet-hi); outline-offset: 2px; }

  .dlg-body {
    padding: 0 24px 16px;
    overflow-y: auto;
    overscroll-behavior: contain;
    flex: 1;
    min-height: 0;
    scrollbar-width: thin;
    scrollbar-color: rgba(255, 255, 255, 0.16) transparent;
  }
  .dlg-body::-webkit-scrollbar { width: 8px; }
  .dlg-body::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, 0.14); border-radius: 8px; border: 2px solid transparent; background-clip: content-box; }

  /* ============================================================
     Mode bar
     ============================================================ */
  .mode-bar {
    display: flex;
    align-items: center;
    gap: 14px;
    margin-bottom: 12px;
  }

  .mode-tabs {
    display: flex;
    gap: 8px;
    padding: 4px;
    border-radius: 13px;
    background: rgba(6, 9, 18, 0.55);
    border: 1px solid var(--line-1);
  }

  .mode-tab {
    display: flex;
    align-items: center;
    gap: 9px;
    min-height: 42px;
    padding: 5px 13px 5px 10px;
    border-radius: 9px;
    border: 1px solid transparent;
    background: transparent;
    color: var(--text-3);
    cursor: pointer;
    text-align: left;
    transition: background var(--dur-fast), border-color var(--dur-fast), color var(--dur-fast), box-shadow var(--dur-fast);
  }
  .mode-tab:hover { color: var(--text-2); background: rgba(255, 255, 255, 0.035); }
  .mode-tab:focus-visible { outline: 2px solid var(--violet-hi); outline-offset: 2px; }
  .mode-tab .glyph { width: 34px; height: 20px; flex-shrink: 0; }
  .mode-tab .tab-copy { display: flex; flex-direction: column; line-height: 1.2; }
  .mode-tab .tab-copy b { font-size: 13px; font-weight: 600; letter-spacing: 0.01em; }
  .mode-tab .tab-copy small { font-size: 10.5px; color: var(--text-3); margin-top: 2px; white-space: nowrap; }
  .mode-tab.active { color: #fff; }
  .mode-tab[data-mode="keep"].active {
    background: linear-gradient(180deg, rgba(139, 92, 246, 0.22), rgba(139, 92, 246, 0.08));
    border-color: rgba(167, 139, 250, 0.45);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08);
  }
  .mode-tab[data-mode="keep"].active .glyph { color: var(--violet-hi); }
  .mode-tab[data-mode="remove"].active {
    background: linear-gradient(180deg, rgba(233, 69, 96, 0.22), rgba(233, 69, 96, 0.07));
    border-color: rgba(255, 107, 130, 0.45);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08);
  }
  .mode-tab[data-mode="remove"].active .glyph { color: var(--crimson-hi); }
  .mode-tab[data-mode="remove"] .glyph .cut-x { stroke: #ff6b82; stroke-opacity: 0.55; }
  .mode-tab[data-mode="remove"].active .glyph .cut-x { stroke-opacity: 1; }

  .mode-hint {
    margin: 0;
    flex: 1;
    font-size: 12px;
    color: var(--text-3);
    line-height: 1.45;
  }
  .mode-hint b { color: var(--text-2); font-weight: 500; }

  /* ============================================================
     Monitor (preview + transport deck)
     ============================================================ */
  .monitor {
    border-radius: var(--radius-lg);
    border: 1px solid var(--line-1);
    background: rgba(8, 12, 22, 0.66);
    overflow: hidden;
    box-shadow: var(--shadow-1);
  }

  .stage {
    position: relative;
    height: clamp(158px, 25vh, 226px);
    background: #05070d;
    overflow: hidden;
  }
  #stageCanvas { display: block; width: 100%; height: 100%; }

  .stage-top {
    position: absolute;
    top: 10px; left: 12px; right: 12px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    pointer-events: none;
  }
  .stage-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 3px 8px;
    border-radius: 999px;
    background: rgba(5, 8, 15, 0.62);
    border: 1px solid rgba(255, 255, 255, 0.12);
    backdrop-filter: blur(8px);
    font-family: var(--font-mono);
    font-size: 10px;
    letter-spacing: 0.08em;
    color: var(--text-2);
    white-space: nowrap;
  }
  .stage-chip em { font-style: normal; color: var(--text-3); }
  .stage-chip .live-dot {
    width: 6px; height: 6px; border-radius: 50%;
    background: var(--crimson-hi);
    box-shadow: 0 0 8px rgba(255, 107, 130, 0.9);
    animation: pulse 2s ease-in-out infinite;
  }
  .stage-chip.right { color: var(--text-1); border-color: rgba(var(--mode-accent-rgb), 0.36); }
  .stage-chip.right b { font-weight: 700; color: var(--mode-accent); }

  .stage-id {
    position: absolute;
    right: 16px;
    bottom: 12px;
    font-family: var(--font-mono);
    font-size: 10.5px;
    letter-spacing: 0.12em;
    color: rgba(255, 255, 255, 0.5);
    text-shadow: 0 1px 4px rgba(0, 0, 0, 0.7);
    pointer-events: none;
  }

  .seam-flash {
    position: absolute;
    left: 50%;
    top: 50%;
    transform: translate(-50%, -50%) scale(0.94);
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 8px 14px;
    border-radius: 10px;
    background: rgba(10, 8, 20, 0.86);
    border: 1px solid rgba(255, 107, 130, 0.55);
    box-shadow: 0 12px 34px rgba(0, 0, 0, 0.55), 0 0 0 4px rgba(233, 69, 96, 0.1);
    color: #ffe3e8;
    font-size: 12.5px;
    font-weight: 600;
    white-space: nowrap;
    opacity: 0;
    visibility: hidden;
    pointer-events: none;
    transition: opacity 220ms ease, transform 260ms var(--ease-out);
    backdrop-filter: blur(10px);
    z-index: 3;
  }
  .seam-flash.show { opacity: 1; visibility: visible; transform: translate(-50%, -50%) scale(1); }
  .seam-flash svg { width: 15px; height: 15px; color: var(--crimson-hi); }
  .seam-flash b { color: #fff; font-family: var(--font-mono); font-weight: 700; }

  .stage.seam-hit #stageCanvas { animation: seamPulse 380ms ease-out; }
  @keyframes seamPulse {
    0% { filter: brightness(1); }
    35% { filter: brightness(1.5) saturate(1.2); }
    100% { filter: brightness(1); }
  }
  @keyframes pulse {
    0%, 100% { opacity: 1; transform: scale(1); }
    50% { opacity: 0.45; transform: scale(0.82); }
  }

  /* Transport deck */
  .transport {
    position: relative;
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 10px 12px;
    border-top: 1px solid var(--line-1);
    background: linear-gradient(180deg, rgba(13, 19, 34, 0.96), rgba(10, 15, 27, 0.96));
    flex-wrap: wrap;
    row-gap: 8px;
  }
  .transport-progress {
    position: absolute;
    left: 0; right: 0; top: 0;
    height: 2px;
    background: rgba(255, 255, 255, 0.06);
    overflow: hidden;
  }
  .transport-progress i {
    display: block; height: 100%; width: 0%;
    background: linear-gradient(90deg, var(--crimson-hi), var(--violet-hi));
    box-shadow: 0 0 10px rgba(255, 107, 130, 0.6);
  }

  .play-btn {
    width: 44px; height: 44px;
    flex-shrink: 0;
    display: grid;
    place-items: center;
    border-radius: 50%;
    border: 1px solid rgba(255, 255, 255, 0.18);
    background: linear-gradient(145deg, rgba(233, 69, 96, 0.95), rgba(139, 92, 246, 0.95));
    color: #fff;
    cursor: pointer;
    box-shadow: 0 6px 18px rgba(233, 69, 96, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.28);
    transition: transform var(--dur-fast), box-shadow var(--dur-fast), filter var(--dur-fast);
  }
  .play-btn:hover { transform: scale(1.04); filter: brightness(1.08); }
  .play-btn:active { transform: scale(0.97); }
  .play-btn:focus-visible { outline: 2px solid #fff; outline-offset: 3px; }
  .play-btn svg { width: 16px; height: 16px; }
  .play-btn .ico-pause { display: none; }
  .play-btn.playing .ico-play { display: none; }
  .play-btn.playing .ico-pause { display: block; }

  .tc-block { display: flex; align-items: baseline; gap: 8px; min-width: 0; flex-wrap: wrap; }
  .tc-current {
    font-family: var(--font-display);
    font-size: 21px;
    font-weight: 600;
    letter-spacing: 0.02em;
    color: #fff;
    font-variant-numeric: tabular-nums;
    line-height: 1;
  }
  .tc-total {
    font-family: var(--font-mono);
    font-size: 11.5px;
    color: var(--text-3);
    font-variant-numeric: tabular-nums;
  }
  .preview-label {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    margin-left: 2px;
    font-size: 10.5px;
    color: var(--text-3);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 16ch;
  }
  .preview-label.active { color: var(--mode-accent); }

  .preview-actions {
    margin-left: auto;
    display: flex;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
  }

  .mini-btn {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    height: 34px;
    padding: 0 10px;
    border-radius: 8px;
    border: 1px solid var(--line-2);
    background: rgba(255, 255, 255, 0.025);
    color: var(--text-2);
    font-family: var(--font-zh);
    font-size: 11.5px;
    font-weight: 500;
    white-space: nowrap;
    cursor: pointer;
    transition: background var(--dur-fast), border-color var(--dur-fast), color var(--dur-fast), transform var(--dur-fast);
  }
  .mini-btn svg { width: 11px; height: 11px; opacity: 0.8; }
  .mini-btn:hover:not(:disabled) { background: rgba(255, 255, 255, 0.06); color: #fff; border-color: var(--line-3); }
  .mini-btn:active:not(:disabled) { transform: translateY(1px); }
  .mini-btn:focus-visible { outline: 2px solid var(--violet-hi); outline-offset: 2px; }
  .mini-btn:disabled { opacity: 0.36; cursor: not-allowed; }
  .mini-btn.seam {
    border-color: rgba(167, 139, 250, 0.42);
    background: rgba(139, 92, 246, 0.13);
    color: var(--violet-soft);
  }
  .mini-btn.seam:hover { background: rgba(139, 92, 246, 0.22); border-color: rgba(167, 139, 250, 0.7); color: #fff; }
  .mini-btn.active { border-color: rgba(var(--mode-accent-rgb), 0.6); color: #fff; background: rgba(var(--mode-accent-rgb), 0.15); }

  /* ============================================================
     Timeline
     ============================================================ */
  .timeline {
    margin-top: 14px;
    padding: 13px 14px 12px;
    border-radius: var(--radius-lg);
    border: 1px solid var(--line-1);
    background: rgba(8, 12, 22, 0.5);
  }

  .sec-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 8px;
  }
  .sec-label { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .sec-label .idx {
    font-family: var(--font-mono);
    font-size: 9.5px;
    color: var(--text-3);
    border: 1px solid var(--line-2);
    border-radius: 4px;
    padding: 1px 5px;
    letter-spacing: 0.08em;
  }
  .sec-label h2 {
    margin: 0;
    font-size: 12.5px;
    font-weight: 600;
    letter-spacing: 0.03em;
    color: var(--text-1);
    white-space: nowrap;
  }
  .sec-sub {
    font-size: 11px;
    color: var(--text-3);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .sec-sub kbd {
    font-family: var(--font-mono);
    font-size: 10px;
    color: var(--text-2);
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid var(--line-2);
    border-radius: 4px;
    padding: 0 4px;
  }

  .tl-inner { padding: 0 11px; }

  .strip-wrap {
    position: relative;
    height: 58px;
    border-radius: 9px;
    overflow: hidden;
    border: 1px solid var(--line-2);
    background: #060910;
    cursor: crosshair;
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04);
  }
  #stripCanvas { display: block; width: 100%; height: 100%; }

  .strip-overlay {
    position: absolute;
    inset: 0;
    pointer-events: none;
  }
  .ov {
    position: absolute;
    top: 0; bottom: 0;
    pointer-events: none;
  }
  .ov-dim-l, .ov-dim-r { background: rgba(4, 7, 13, 0.72); }
  .ov-keep {
    box-shadow: inset 0 0 0 1px rgba(167, 139, 250, 0.85);
    border-radius: 5px;
    background: linear-gradient(180deg, rgba(139, 92, 246, 0.12), rgba(139, 92, 246, 0.02));
  }
  .ov-kept {
    background: linear-gradient(180deg, rgba(139, 92, 246, 0.15) 0%, rgba(139, 92, 246, 0.02) 55%);
    box-shadow: inset 0 -3px 0 0 var(--violet-hi);
  }

  /* 多段移除切块：可点击选中，当前切段高亮，编号徽标贴底居中 */
  .cut-zone {
    position: absolute;
    top: 0; bottom: 0;
    pointer-events: auto;
    cursor: pointer;
    display: flex;
    align-items: flex-end;
    justify-content: center;
    padding-bottom: 5px;
    overflow: hidden;
    background:
      repeating-linear-gradient(135deg, rgba(233, 69, 96, 0.26) 0 2px, rgba(233, 69, 96, 0.05) 2px 8px),
      rgba(8, 6, 14, 0.58);
    box-shadow: inset 0 0 0 1px rgba(255, 107, 130, 0.5);
    filter: saturate(0.82);
    transition: filter var(--dur-fast), box-shadow var(--dur-fast), background var(--dur-fast);
  }
  .cut-zone:hover { filter: saturate(1) brightness(1.12); z-index: 2; }
  .cut-zone:focus-visible { outline: 2px solid #fff; outline-offset: -2px; z-index: 3; }
  .cut-zone.active {
    filter: none;
    z-index: 2;
    background:
      repeating-linear-gradient(135deg, rgba(233, 69, 96, 0.34) 0 2px, rgba(233, 69, 96, 0.08) 2px 8px),
      rgba(10, 6, 14, 0.5);
    box-shadow:
      inset 0 0 0 1.5px rgba(255, 107, 130, 0.95),
      inset 0 0 22px rgba(233, 69, 96, 0.26),
      0 0 0 1px rgba(255, 107, 130, 0.35);
  }
  .cz-label {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 20px;
    padding: 0 7px 0 3px;
    border-radius: 999px;
    background: rgba(11, 9, 16, 0.9);
    border: 1px solid rgba(255, 107, 130, 0.52);
    color: #ffe0e5;
    white-space: nowrap;
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.45);
    max-width: 100%;
  }
  .cut-zone:not(.active) .cz-label {
    background: rgba(10, 8, 14, 0.76);
    border-color: rgba(255, 107, 130, 0.3);
    color: #e9b7c0;
  }
  .cz-num {
    display: inline-grid;
    place-items: center;
    width: 14px; height: 14px;
    flex-shrink: 0;
    border-radius: 50%;
    background: var(--crimson-hi);
    color: #1c0a10;
    font-family: var(--font-mono);
    font-size: 9px;
    font-weight: 700;
    line-height: 1;
  }
  .cut-zone:not(.active) .cz-num { background: rgba(255, 107, 130, 0.24); color: #ffb3c0; }
  .cz-text {
    font-family: var(--font-mono);
    font-size: 10px;
    line-height: 1;
    letter-spacing: 0.01em;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .cut-zone.compact .cz-text { display: none; }
  .cut-zone.compact .cz-label { padding: 0 3px; }
  .cut-zone.tiny .cz-label { display: none; }

  .strip-empty {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    font-size: 11.5px;
    color: var(--text-2);
    pointer-events: none;
    background: repeating-linear-gradient(135deg, rgba(255, 255, 255, 0.025) 0 2px, transparent 2px 10px);
  }
  .strip-empty b { color: #ffd0d8; font-weight: 600; }

  /* 多段切块列表 + 添加按钮（位于时间轴标题栏右侧） */
  .cut-bar {
    display: none;
    align-items: center;
    justify-content: flex-end;
    gap: 7px;
    flex: 1;
    min-width: 0;
  }
  .trim-desk[data-mode="remove"] .cut-bar { display: flex; }
  .cut-chips {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    overflow-x: auto;
    padding: 2px 1px;
    scrollbar-width: none;
  }
  .cut-chips::-webkit-scrollbar { display: none; }
  .cut-chips.scrollable {
    -webkit-mask-image: linear-gradient(90deg, transparent 0, #000 10px, #000 calc(100% - 10px), transparent 100%);
    mask-image: linear-gradient(90deg, transparent 0, #000 10px, #000 calc(100% - 10px), transparent 100%);
  }
  .cut-chip {
    display: inline-flex;
    align-items: stretch;
    flex: 0 0 auto;
    height: 30px;
    border-radius: 8px;
    border: 1px solid var(--line-2);
    background: rgba(255, 255, 255, 0.025);
    overflow: hidden;
    transition: border-color var(--dur-fast), background var(--dur-fast), box-shadow var(--dur-fast);
  }
  .cut-chip:hover { border-color: rgba(255, 107, 130, 0.42); background: rgba(233, 69, 96, 0.06); }
  .cut-chip.active {
    border-color: rgba(255, 107, 130, 0.68);
    background: rgba(233, 69, 96, 0.14);
    box-shadow: 0 0 0 2px rgba(233, 69, 96, 0.12);
  }
  .chip-main {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    height: 100%;
    padding: 0 2px 0 4px;
    border: 0;
    background: transparent;
    color: var(--text-2);
    font-family: var(--font-mono);
    font-size: 11px;
    white-space: nowrap;
    cursor: pointer;
    font-variant-numeric: tabular-nums;
  }
  .chip-main:hover { color: #fff; }
  .cut-chip.active .chip-main { color: #fff; }
  .chip-main:focus-visible { outline: 2px solid var(--violet-hi); outline-offset: -2px; }
  .chip-idx {
    display: inline-grid;
    place-items: center;
    width: 16px; height: 16px;
    border-radius: 50%;
    background: rgba(255, 107, 130, 0.16);
    color: #ffb3c0;
    font-size: 9.5px;
    font-weight: 700;
    line-height: 1;
  }
  .cut-chip.active .chip-idx { background: var(--crimson-hi); color: #1c0a10; }
  .chip-del {
    display: grid;
    place-items: center;
    width: 25px;
    padding: 0;
    border: 0;
    border-left: 1px solid var(--line-1);
    background: transparent;
    color: var(--text-3);
    cursor: pointer;
    transition: background var(--dur-fast), color var(--dur-fast);
  }
  .chip-del:hover { background: rgba(233, 69, 96, 0.24); color: #fff; }
  .chip-del:focus-visible { outline: 2px solid var(--violet-hi); outline-offset: -2px; }
  .chip-del svg { width: 9px; height: 9px; }

  .add-cut-btn {
    flex: 0 0 auto;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    height: 30px;
    padding: 0 10px;
    border-radius: 8px;
    border: 1px dashed rgba(255, 107, 130, 0.52);
    background: rgba(233, 69, 96, 0.07);
    color: #ffb3c0;
    font-family: var(--font-zh);
    font-size: 11.5px;
    font-weight: 600;
    white-space: nowrap;
    cursor: pointer;
    transition: background var(--dur-fast), border-color var(--dur-fast), color var(--dur-fast);
  }
  .add-cut-btn svg { width: 9px; height: 9px; }
  .add-cut-btn:hover:not(:disabled) {
    background: rgba(233, 69, 96, 0.16);
    border-color: rgba(255, 107, 130, 0.85);
    color: #fff;
  }
  .add-cut-btn:active:not(:disabled) { transform: translateY(1px); }
  .add-cut-btn:focus-visible { outline: 2px solid var(--violet-hi); outline-offset: 2px; }
  .add-cut-btn:disabled { opacity: 0.38; cursor: not-allowed; }

  /* A / B boundary flags pinned to the strip */
  .flag {
    position: absolute;
    top: 4px;
    transform: translateX(-50%);
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 20px;
    padding: 0 6px 0 3px;
    border-radius: 5px;
    background: rgba(7, 10, 18, 0.9);
    border: 1px solid rgba(var(--mode-accent-rgb), 0.55);
    color: #fff;
    font-family: var(--font-mono);
    font-size: 10px;
    line-height: 1;
    white-space: nowrap;
    pointer-events: none;
    z-index: 4;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.45);
    transition: opacity 180ms ease;
  }
  .flag span {
    display: inline-grid;
    place-items: center;
    width: 14px; height: 14px;
    border-radius: 3px;
    background: rgba(var(--mode-accent-rgb), 0.22);
    color: var(--mode-accent);
    font-size: 9px;
    font-weight: 700;
  }
  .flag b { font-weight: 600; font-variant-numeric: tabular-nums; letter-spacing: 0.02em; }
  .flag.edge-l { transform: none; }
  .flag.edge-r { transform: translateX(-100%); }
  .flag.collapsed { opacity: 0; }

  .preview-head {
    position: absolute;
    top: 0; bottom: 0;
    width: 1px;
    background: rgba(255, 255, 255, 0.78);
    box-shadow: 0 0 8px rgba(255, 255, 255, 0.55);
    pointer-events: none;
    z-index: 3;
  }
  .preview-head::before {
    content: "";
    position: absolute;
    top: 0; left: -3px;
    border-left: 3.5px solid transparent;
    border-right: 3.5px solid transparent;
    border-top: 5px solid rgba(255, 255, 255, 0.85);
  }

  /* Ruler */
  .ruler {
    position: relative;
    height: 22px;
    margin-top: 7px;
    font-family: var(--font-mono);
    font-size: 9.5px;
    color: var(--text-3);
    user-select: none;
  }
  .tick { position: absolute; bottom: 0; transform: translateX(-50%); display: flex; flex-direction: column; align-items: center; gap: 2px; }
  .tick .tick-label { white-space: nowrap; font-variant-numeric: tabular-nums; letter-spacing: 0.02em; }
  .tick .tick-mark { width: 1px; height: 5px; background: rgba(255, 255, 255, 0.22); }
  .tick.edge-l { transform: none; align-items: flex-start; }
  .tick.edge-r { transform: translateX(-100%); align-items: flex-end; }

  /* Dual handle slider */
  .slider {
    position: relative;
    height: 42px;
    touch-action: none;
    user-select: none;
    z-index: 5;
  }
  .slider-track {
    position: absolute;
    left: 0; right: 0;
    top: 50%;
    height: 10px;
    transform: translateY(-50%);
    border-radius: 999px;
    background: #131b2e;
    box-shadow: inset 0 1px 3px rgba(0, 0, 0, 0.65), 0 0 0 1px rgba(255, 255, 255, 0.035);
    overflow: hidden;
  }
  .track-segs {
    position: absolute;
    inset: 0;
  }
  .trk-seg {
    position: absolute;
    top: 0; bottom: 0;
    transition: background-color 180ms ease, opacity 180ms ease, box-shadow 180ms ease;
  }
  .trk-seg.kept {
    background: linear-gradient(180deg, #8b76e8, #6d55d4);
    box-shadow: 0 0 10px rgba(139, 92, 246, 0.35);
  }
  .trk-seg.cut {
    background:
      repeating-linear-gradient(135deg, rgba(255, 255, 255, 0.16) 0 1px, transparent 1px 6px),
      linear-gradient(90deg, #c62f4a, #f25770);
    box-shadow: inset 0 0 0 1px rgba(255, 170, 184, 0.25);
  }
  .trk-seg.cut.active {
    background:
      repeating-linear-gradient(135deg, rgba(255, 255, 255, 0.24) 0 1px, transparent 1px 6px),
      linear-gradient(90deg, #ff5a78, #ff8a9b);
    box-shadow: 0 0 14px rgba(233, 69, 96, 0.65), inset 0 0 0 1px rgba(255, 220, 226, 0.4);
    z-index: 1;
  }

  .handle {
    position: absolute;
    top: 50%;
    width: 22px;
    height: 22px;
    transform: translate(-50%, -50%);
    border-radius: 50%;
    background: #0d1424;
    border: 2px solid var(--mode-accent);
    box-shadow:
      0 0 0 4px rgba(var(--mode-accent-rgb), 0.16),
      0 3px 10px rgba(0, 0, 0, 0.55);
    cursor: grab;
    z-index: 6;
    display: grid;
    place-items: center;
    transition: box-shadow var(--dur-fast), transform var(--dur-fast), border-color 220ms ease;
  }
  .handle.hide { display: none; }
  .handle::before {
    content: "";
    position: absolute;
    inset: -12px;
    border-radius: 50%;
  }
  .handle-grip {
    width: 6px;
    height: 8px;
    background: linear-gradient(90deg, var(--mode-accent) 0 2px, transparent 2px 4px, var(--mode-accent) 4px 6px);
    border-radius: 1px;
    opacity: 0.9;
  }
  .handle:hover { transform: translate(-50%, -50%) scale(1.08); }
  .handle.dragging { cursor: grabbing; transform: translate(-50%, -50%) scale(1.12); box-shadow: 0 0 0 6px rgba(var(--mode-accent-rgb), 0.22), 0 6px 16px rgba(0, 0, 0, 0.6); }
  .handle:focus-visible { outline: 2px solid #fff; outline-offset: 3px; }

  .handle-tip {
    position: absolute;
    left: 50%;
    bottom: calc(100% + 9px);
    transform: translateX(-50%) translateY(4px);
    padding: 3px 7px;
    border-radius: 6px;
    background: #0a0f1c;
    border: 1px solid var(--line-3);
    box-shadow: 0 6px 18px rgba(0, 0, 0, 0.5);
    color: #fff;
    font-family: var(--font-mono);
    font-size: 10.5px;
    letter-spacing: 0.02em;
    white-space: nowrap;
    opacity: 0;
    visibility: hidden;
    pointer-events: none;
    transition: opacity var(--dur-fast), transform var(--dur-fast);
    z-index: 8;
  }
  .handle:hover .handle-tip,
  .handle:focus-visible .handle-tip,
  .handle.dragging .handle-tip { opacity: 1; visibility: visible; transform: translateX(-50%) translateY(0); }
  .handle.edge-l .handle-tip { left: 8px; transform: translateX(0) translateY(4px); }
  .handle.edge-l:hover .handle-tip,
  .handle.edge-l:focus-visible .handle-tip,
  .handle.edge-l.dragging .handle-tip { transform: translateX(0) translateY(0); }
  .handle.edge-r .handle-tip { left: auto; right: 8px; transform: translateX(0) translateY(4px); }
  .handle.edge-r:hover .handle-tip,
  .handle.edge-r:focus-visible .handle-tip,
  .handle.edge-r.dragging .handle-tip { transform: translateX(0) translateY(0); }

  /* Result ribbon — 成片结构 */
  .ribbon-row {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-top: 8px;
    min-width: 0;
  }
  .rib-title {
    flex-shrink: 0;
    font-size: 11px;
    color: var(--text-3);
    letter-spacing: 0.06em;
    white-space: nowrap;
  }
  .ribbon {
    flex: 1;
    min-width: 0;
    height: 32px;
    display: flex;
    align-items: stretch;
    border-radius: 8px;
  }
  .rib-seg {
    min-width: 0;
    flex-basis: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    padding: 0 8px;
    border-radius: 7px;
    border: 1px solid rgba(167, 139, 250, 0.42);
    background: linear-gradient(180deg, rgba(139, 92, 246, 0.3), rgba(139, 92, 246, 0.12));
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.09);
    color: var(--violet-soft);
    font-family: var(--font-mono);
    font-size: 10.5px;
    line-height: 1;
    white-space: nowrap;
    overflow: hidden;
    transition: flex-grow 160ms ease-out;
  }
  .rib-seg .seg-name {
    font-family: var(--font-zh);
    font-size: 10.5px;
    font-weight: 600;
    color: #fff;
    letter-spacing: 0.02em;
  }
  .rib-seg .seg-range { color: rgba(237, 233, 254, 0.82); font-variant-numeric: tabular-nums; }
  .rib-seg .seg-dur { display: none; font-weight: 700; color: #fff; font-variant-numeric: tabular-nums; }
  .rib-seg.compact { padding: 0 6px; gap: 4px; }
  .rib-seg.compact .seg-range { display: none; }
  .rib-seg.compact .seg-dur { display: inline; }
  .rib-seg.tiny { padding: 0 4px; gap: 0; }
  .rib-seg.tiny .seg-name { display: none; }
  .rib-seg.micro .seg-dur { display: none; }

  .rib-seam {
    flex: 0 0 28px;
    position: relative;
    display: grid;
    place-items: center;
    border: 0;
    background: transparent;
    padding: 0;
    cursor: pointer;
    border-radius: 6px;
  }
  .rib-seam::before {
    content: "";
    position: absolute;
    top: 1px; bottom: 1px;
    left: 50%;
    width: 1px;
    background: repeating-linear-gradient(to bottom, rgba(255, 255, 255, 0.5) 0 3px, transparent 3px 6px);
  }
  .rib-seam:focus-visible { outline: 2px solid var(--violet-hi); outline-offset: 2px; }
  .seam-ico {
    position: relative;
    z-index: 1;
    width: 20px; height: 20px;
    display: grid;
    place-items: center;
    border-radius: 50%;
    background: #121029;
    border: 1px solid rgba(255, 107, 130, 0.72);
    color: var(--crimson-hi);
    box-shadow: 0 0 0 3px rgba(11, 15, 27, 1), 0 0 12px rgba(233, 69, 96, 0.35);
    transition: transform var(--dur-fast), box-shadow var(--dur-fast), border-color var(--dur-fast);
  }
  .rib-seam:hover .seam-ico {
    transform: scale(1.12);
    border-color: var(--crimson-hi);
    box-shadow: 0 0 0 3px rgba(11, 15, 27, 1), 0 0 16px rgba(233, 69, 96, 0.65);
  }
  .rib-seam:active .seam-ico { transform: scale(0.98); }
  .seam-ico svg { width: 10px; height: 10px; }

  /* 切段较多时结构带进入高密度模式：收窄接缝并只保留时长 */
  .ribbon.dense .rib-seam { flex-basis: 18px; }
  .ribbon.dense .seam-ico { width: 14px; height: 14px; box-shadow: 0 0 0 2px rgba(11, 15, 27, 1), 0 0 8px rgba(233, 69, 96, 0.3); }
  .ribbon.dense .seam-ico svg { width: 7px; height: 7px; }
  .ribbon.dense .rib-seg { padding: 0 3px; font-size: 9.5px; gap: 0; }
  .ribbon.dense .rib-seg .seg-name,
  .ribbon.dense .rib-seg .seg-range { display: none; }
  .ribbon.dense .rib-seg .seg-dur { display: inline; }

  .rib-caption {
    flex-shrink: 0;
    font-family: var(--font-mono);
    font-size: 10.5px;
    color: var(--text-3);
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }
  .rib-caption b { color: var(--text-2); font-weight: 600; }

  /* Inputs + result summary */
  .fields {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) minmax(188px, 0.92fr);
    gap: 14px;
    align-items: end;
    margin-top: 14px;
  }
  .field { min-width: 0; }
  .field > label {
    display: block;
    margin-bottom: 6px;
    font-size: 11.5px;
    color: var(--text-2);
    letter-spacing: 0.01em;
  }
  .input-wrap {
    display: flex;
    align-items: stretch;
    height: 44px;
    border-radius: var(--radius-md);
    border: 1px solid var(--line-2);
    background: rgba(6, 10, 18, 0.62);
    transition: border-color var(--dur-fast), box-shadow var(--dur-fast);
  }
  .input-wrap:focus-within { border-color: var(--mode-accent); box-shadow: 0 0 0 3px rgba(var(--mode-accent-rgb), 0.16); }
  .input-wrap.invalid { border-color: var(--crimson-hi); box-shadow: 0 0 0 3px rgba(233, 69, 96, 0.16); }
  .input-wrap.is-disabled { opacity: 0.45; }
  .time-input:disabled { cursor: not-allowed; }

  .time-input {
    flex: 1;
    min-width: 0;
    width: 100%;
    border: 0;
    outline: 0;
    background: transparent;
    padding: 0 4px 0 12px;
    color: #fff;
    font-family: var(--font-mono);
    font-size: 15px;
    font-weight: 600;
    letter-spacing: 0.04em;
    font-variant-numeric: tabular-nums;
  }
  .time-input::selection { background: rgba(139, 92, 246, 0.4); }

  .steppers {
    display: flex;
    flex-direction: column;
    width: 32px;
    flex-shrink: 0;
    border-left: 1px solid var(--line-1);
  }
  .step-btn {
    flex: 1;
    border: 0;
    background: transparent;
    color: var(--text-3);
    cursor: pointer;
    display: grid;
    place-items: center;
    padding: 0;
    transition: background var(--dur-fast), color var(--dur-fast);
  }
  .step-btn + .step-btn { border-top: 1px solid var(--line-1); }
  .step-btn:hover { background: rgba(255, 255, 255, 0.07); color: #fff; }
  .step-btn:active { background: rgba(255, 255, 255, 0.11); }
  .step-btn:focus-visible { outline: 2px solid var(--mode-accent); outline-offset: -2px; }
  .step-btn svg { width: 11px; height: 11px; }

  .summary {
    min-width: 0;
    padding-left: 14px;
    border-left: 1px solid var(--line-1);
  }
  .summary-label { font-size: 11.5px; color: var(--text-2); margin-bottom: 2px; }
  .summary-main { display: flex; align-items: baseline; gap: 8px; min-width: 0; }
  #resultDuration {
    font-family: var(--font-display);
    font-size: 29px;
    font-weight: 700;
    line-height: 1.05;
    letter-spacing: 0.01em;
    color: #fff;
    font-variant-numeric: tabular-nums;
  }
  .summary-em {
    font-family: var(--font-mono);
    font-size: 10.5px;
    font-weight: 700;
    padding: 2px 5px;
    border-radius: 4px;
    color: var(--crimson-soft);
    background: rgba(233, 69, 96, 0.12);
    border: 1px solid rgba(233, 69, 96, 0.26);
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }
  .summary-em.zero { color: var(--text-3); background: rgba(255, 255, 255, 0.04); border-color: var(--line-2); }
  .summary-sub {
    margin-top: 3px;
    font-family: var(--font-mono);
    font-size: 10.5px;
    color: var(--text-3);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    font-variant-numeric: tabular-nums;
  }

  .field-error {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 9px 0 0;
    font-size: 12px;
    color: #ffb3c0;
  }
  .field-error[hidden] { display: none; }
  .field-error svg { width: 13px; height: 13px; flex-shrink: 0; }

  /* Task banner (processing + success states) */
  .task-banner {
    display: flex;
    align-items: center;
    gap: 9px;
    margin-top: 12px;
    padding: 9px 12px;
    border-radius: 10px;
    border: 1px solid rgba(167, 139, 250, 0.34);
    background: rgba(139, 92, 246, 0.1);
    color: var(--violet-soft);
    font-size: 12px;
    line-height: 1.4;
  }
  .task-banner[hidden] { display: none; }
  .task-banner.success {
    border-color: rgba(52, 211, 153, 0.32);
    background: rgba(52, 211, 153, 0.08);
    color: var(--green-soft);
  }
  .task-banner .tb-icon { width: 15px; height: 15px; flex-shrink: 0; display: grid; place-items: center; }
  .task-banner .tb-icon svg { width: 15px; height: 15px; }
  .task-banner .tb-spin {
    width: 13px; height: 13px;
    border: 2px solid rgba(167, 139, 250, 0.3);
    border-top-color: var(--violet-hi);
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  .task-banner .tb-text { flex: 1; min-width: 0; }
  .task-banner .tb-text b { color: #fff; font-family: var(--font-mono); font-weight: 700; }
  .tb-close {
    border: 0; background: transparent; color: inherit; opacity: 0.65;
    cursor: pointer; padding: 4px; display: grid; place-items: center; border-radius: 5px;
  }
  .tb-close:hover { opacity: 1; background: rgba(255, 255, 255, 0.08); }
  .tb-close svg { width: 12px; height: 12px; }
  @keyframes spin { to { transform: rotate(360deg); } }

  /* ============================================================
     Footer: output options + actions
     ============================================================ */
  .dlg-foot {
    flex-shrink: 0;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    padding: 13px 24px 15px;
    border-top: 1px solid var(--line-1);
    background: rgba(6, 9, 17, 0.55);
  }

  .opts { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-width: 0; }
  .opt {
    position: relative;
    display: inline-flex;
    align-items: center;
    gap: 8px;
    height: 38px;
    padding: 0 11px;
    border-radius: 9px;
    border: 1px solid var(--line-1);
    background: rgba(255, 255, 255, 0.02);
    color: var(--text-2);
    font-size: 12px;
    cursor: pointer;
    user-select: none;
    white-space: nowrap;
    transition: border-color var(--dur-fast), background var(--dur-fast), color var(--dur-fast);
  }
  .opt:hover { border-color: var(--line-2); color: #fff; background: rgba(255, 255, 255, 0.035); }
  .opt input { position: absolute; opacity: 0; width: 1px; height: 1px; }
  .opt .box {
    width: 15px; height: 15px;
    flex-shrink: 0;
    border-radius: 4px;
    border: 1.5px solid rgba(255, 255, 255, 0.28);
    display: grid;
    place-items: center;
    transition: background var(--dur-fast), border-color var(--dur-fast);
  }
  .opt .box svg { width: 10px; height: 10px; opacity: 0; transform: scale(0.6); transition: opacity var(--dur-fast), transform var(--dur-fast); color: #fff; }
  .opt input:checked + .box { background: var(--violet); border-color: var(--violet-hi); }
  .opt input:checked + .box svg { opacity: 1; transform: scale(1); }
  .opt input:focus-visible + .box { outline: 2px solid var(--violet-hi); outline-offset: 2px; }
  .opt:has(input:checked) { border-color: rgba(167, 139, 250, 0.36); color: #fff; background: rgba(139, 92, 246, 0.1); }
  .opt em { font-style: normal; font-family: var(--font-mono); font-size: 10px; color: var(--text-3); }

  .actions { display: flex; align-items: center; gap: 9px; flex-shrink: 0; }
  .btn-ghost {
    height: 44px;
    padding: 0 18px;
    border-radius: 10px;
    border: 1px solid var(--line-2);
    background: transparent;
    color: var(--text-2);
    font-family: var(--font-zh);
    font-size: 13px;
    font-weight: 500;
    cursor: pointer;
    transition: background var(--dur-fast), color var(--dur-fast), border-color var(--dur-fast);
  }
  .btn-ghost:hover { background: rgba(255, 255, 255, 0.055); color: #fff; border-color: var(--line-3); }
  .btn-ghost:focus-visible { outline: 2px solid var(--violet-hi); outline-offset: 2px; }

  .btn-primary {
    height: 44px;
    padding: 0 8px 0 17px;
    display: inline-flex;
    align-items: center;
    gap: 10px;
    border-radius: 10px;
    border: 1px solid rgba(255, 255, 255, 0.16);
    background: var(--grad-action);
    color: #fff;
    font-family: var(--font-zh);
    font-size: 13.5px;
    font-weight: 600;
    letter-spacing: 0.01em;
    cursor: pointer;
    box-shadow: 0 8px 22px rgba(233, 69, 96, 0.24), inset 0 1px 0 rgba(255, 255, 255, 0.2);
    transition: transform var(--dur-fast), box-shadow var(--dur-fast), filter var(--dur-fast), opacity var(--dur-fast);
  }
  .btn-primary:hover { transform: translateY(-1px); filter: brightness(1.09); box-shadow: 0 12px 28px rgba(233, 69, 96, 0.32), inset 0 1px 0 rgba(255, 255, 255, 0.22); }
  .btn-primary:active { transform: translateY(0); }
  .btn-primary:focus-visible { outline: 2px solid #fff; outline-offset: 3px; }
  .btn-primary:disabled { opacity: 0.45; filter: saturate(0.55); cursor: not-allowed; transform: none; box-shadow: none; }
  .btn-chip {
    display: inline-flex;
    align-items: center;
    height: 26px;
    padding: 0 8px;
    border-radius: 6px;
    background: rgba(6, 9, 18, 0.42);
    border: 1px solid rgba(255, 255, 255, 0.16);
    font-family: var(--font-mono);
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.02em;
    color: #fff;
    font-variant-numeric: tabular-nums;
  }
  .btn-spinner {
    display: none;
    width: 26px; height: 26px;
    place-items: center;
  }
  .btn-spinner::before {
    content: "";
    width: 13px; height: 13px;
    border: 2px solid rgba(255, 255, 255, 0.32);
    border-top-color: #fff;
    border-radius: 50%;
    animation: spin 0.75s linear infinite;
  }
  .btn-primary.loading .btn-chip { display: none; }
  .btn-primary.loading .btn-spinner { display: grid; }

  /* Processing dims interactive areas */
  .is-processing .mode-bar,
  .is-processing .monitor,
  .is-processing .timeline .tl-inner,
  .is-processing .timeline .ribbon-row,
  .is-processing .timeline .fields,
  .is-processing .opts {
    opacity: 0.55;
    pointer-events: none;
  }
  .is-processing .mode-bar,
  .is-processing .monitor,
  .is-processing .timeline,
  .is-processing .opts { transition: opacity 200ms ease; }

  /* ============================================================
     Motion: one orchestrated entrance sequence
     ============================================================ */
  @media (prefers-reduced-motion: no-preference) {
    .mode-bar { animation: riseIn 520ms var(--ease-out) 120ms both; }
    .monitor { animation: riseIn 560ms var(--ease-out) 190ms both; }
    .timeline { animation: riseIn 560ms var(--ease-out) 260ms both; }
    .dlg-foot { animation: riseIn 520ms var(--ease-out) 330ms both; }
  }
  @keyframes dialogIn {
    from { opacity: 0; transform: translateY(22px) scale(0.985); }
    to { opacity: 1; transform: none; }
  }
  @keyframes riseIn {
    from { opacity: 0; transform: translateY(14px); }
    to { opacity: 1; transform: none; }
  }
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after { animation-duration: 0.001ms !important; animation-delay: 0ms !important; transition-duration: 0.001ms !important; }
  }

  /* ============================================================
     Responsive — 单栏紧凑布局，桌面 / 平板 / 手机三档
     ============================================================ */
  @media (max-height: 800px) {
    .trim-desk { max-height: calc(100vh - 24px); }
  }

  @media (max-width: 860px) {
    .mode-hint { display: none; }
    .rib-caption { display: none; }
  }

  @media (max-width: 720px) {
    .trim-desk { max-width: 100%; max-height: calc(100vh - 20px); border-radius: 16px; }
    .dlg-head { padding: 15px 16px 12px; gap: 11px; }
    .head-badge { width: 38px; height: 38px; border-radius: 10px; }
    .dlg-title { font-size: 18px; }
    .head-tag { display: none; }
    .head-meta .file-name { max-width: 22ch; }
    .res-meta { display: none; }
    .dlg-body { padding: 0 14px 12px; }
    .mode-bar { margin-bottom: 10px; }
    .mode-tabs { width: 100%; }
    .mode-tab { flex: 1; min-height: 44px; padding: 4px 8px; justify-content: center; }
    .mode-tab .glyph { width: 28px; }
    .mode-tab .tab-copy small { display: none; }
    .stage { height: 170px; }
    .transport { padding: 8px 10px; gap: 8px 10px; }
    .tc-current { font-size: 17px; }
    .preview-label { display: none; }
    .preview-actions { margin-left: 0; width: 100%; overflow-x: auto; padding-bottom: 2px; }
    .mini-btn { flex: 1; justify-content: center; min-height: 40px; }
    .timeline { padding: 11px 10px 10px; }
    .sec-sub { display: none; }
    .sec-head { flex-wrap: wrap; gap: 6px 10px; }
    .sec-label { width: 100%; }
    .cut-bar { flex: 1 1 100%; justify-content: flex-start; }
    .cut-chip { height: 36px; }
    .chip-main { padding: 0 4px 0 6px; font-size: 11.5px; gap: 5px; }
    .chip-idx { width: 17px; height: 17px; }
    .chip-del { width: 34px; }
    .add-cut-btn { height: 36px; width: 40px; padding: 0; justify-content: center; flex: 0 0 40px; }
    .add-cut-text { display: none; }
    .tl-inner { padding: 0 11px; }
    .strip-wrap { height: 50px; }
    .ribbon-row { flex-wrap: wrap; gap: 6px 10px; }
    .rib-title { width: 100%; }
    .ribbon { flex: 1 1 100%; }
    .fields { grid-template-columns: 1fr; gap: 11px; margin-top: 12px; }
    .summary { padding-left: 0; padding-top: 9px; border-left: 0; border-top: 1px solid var(--line-1); }
    .steppers { flex-direction: row; width: auto; border-left: 1px solid var(--line-1); }
    .step-btn { width: 44px; height: 42px; }
    .step-btn + .step-btn { border-top: 0; border-left: 1px solid var(--line-1); }
    .input-wrap { height: 42px; }
    .dlg-foot { padding: 10px 14px 12px; flex-direction: column; align-items: stretch; gap: 10px; }
    .opts { justify-content: space-between; }
    .opt { flex: 1; height: 42px; justify-content: center; }
    .actions { width: 100%; }
    .btn-ghost { flex: 0 0 auto; min-height: 44px; }
    .btn-primary { flex: 1; justify-content: center; min-height: 46px; }
    .flag { font-size: 9.5px; }
  }
  /* ==================== Production / Vue shell & additions ==================== */
  .trim-desk {
    width: 100%;
    max-width: 100%;
    max-height: calc(97vh - 16px);
    display: flex;
    flex-direction: column;
    overflow: hidden;
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: var(--radius-xl);
    background:
      radial-gradient(700px 300px at 85% -10%, rgba(139, 92, 246, 0.14), transparent 70%),
      radial-gradient(600px 260px at 6% 0%, rgba(233, 69, 96, 0.12), transparent 70%),
      linear-gradient(180deg, #101728 0%, #0c1220 58%, #0b101d 100%);
    box-shadow: var(--shadow-3), inset 0 1px 0 rgba(255, 255, 255, 0.07);
    color: var(--text-1);
    font-family: var(--font-zh);
    font-size: 14px;
    line-height: 1.5;
    position: relative;
    color-scheme: dark;
  }

  .stage {
    background:
      radial-gradient(420px 200px at 50% 45%, rgba(139, 92, 246, 0.13), transparent 70%),
      linear-gradient(rgba(233, 69, 96, 0.035) 1px, transparent 1px),
      linear-gradient(90deg, rgba(139, 92, 246, 0.035) 1px, transparent 1px),
      #05070d;
    background-size: auto, 44px 44px, 44px 44px, auto;
    cursor: pointer;
  }
  .stage-empty {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    font-size: 12.5px;
    color: var(--text-3);
  }
  .stage :deep(.video-player) {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    background: transparent;
    border-radius: 0;
    overflow: hidden;
  }
  .stage :deep(.video-player .player) {
    width: 100%;
    height: 100%;
    aspect-ratio: auto;
    object-fit: contain;
    background: transparent;
  }
  .stage :deep(.video-player .error) {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    padding: 20px;
    background: rgba(5, 7, 13, 0.78);
    color: #ff9aae;
    font-size: 13px;
  }
  @media (min-width: 861px) {
    .stage {
      height: clamp(190px, 29vh, 270px);
    }
  }

  .strip-img {
    display: block;
    width: 100%;
    height: 100%;
    object-fit: cover;
    pointer-events: none;
    user-select: none;
    -webkit-user-drag: none;
  }
  .strip-placeholder {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    font-size: 11.5px;
    color: var(--text-3);
    background: linear-gradient(110deg, #0b1020, #10182c 55%, #0a0f1d);
    pointer-events: none;
  }

  .task-banner.error {
    border-color: rgba(255, 107, 130, 0.42);
    background: rgba(233, 69, 96, 0.1);
    color: #ffd0d8;
  }
  .icon-btn:disabled,
  .play-btn:disabled,
  .btn-ghost:disabled {
    opacity: 0.42;
    cursor: not-allowed;
  }
  .play-btn:disabled:hover,
  .icon-btn:disabled:hover {
    transform: none;
    filter: none;
  }

  /* 加宽弹窗后进一步放大时间点相关字符，提升可读性 */
  .ruler { font-size: 10.5px; }
  .flag { font-size: 10.5px; }
  .cz-text { font-size: 10.5px; }
  .chip-main { font-size: 11.5px; }
  .rib-seg { font-size: 11px; }
  .sec-label h2 { font-size: 13px; }

  /* 按自身宽度自适应折叠（替代 JS 像素测量，适配任意弹窗宽度） */
  .cut-zone { container-type: inline-size; }
  @container (max-width: 82px) {
    .cut-zone .cz-text { display: none; }
    .cut-zone .cz-label { padding: 0 3px; }
  }
  @container (max-width: 24px) {
    .cut-zone .cz-label { display: none; }
  }
  .rib-seg { container-type: inline-size; }
  @container (max-width: 132px) {
    .rib-seg .seg-range { display: none; }
    .rib-seg .seg-dur { display: inline; }
  }
  @container (max-width: 70px) {
    .rib-seg .seg-name { display: none; }
  }
  @container (max-width: 38px) {
    .rib-seg .seg-dur { display: none; }
  }

  /* Element Plus dialog shell: 透明外壳 + 自定义头部/底部，PC 宽 1180px */
  :global(.trim-dialog-shell) {
    --el-dialog-padding-primary: 0;
    padding: 0 !important;
    background: transparent !important;
    box-shadow: none !important;
    border-radius: 18px;
    max-width: calc(100vw - 24px);
    margin-bottom: 0 !important;
    overflow: visible;
  }
  :global(.trim-dialog-shell .el-dialog__header) { display: none; }
  :global(.trim-dialog-shell .el-dialog__body) { padding: 0 !important; }
  :global(.trim-dialog-shell .el-dialog__footer) { display: none; }

  @media (max-width: 720px) {
    :global(.trim-dialog-shell) { max-width: calc(100vw - 16px); }
    .trim-desk { max-height: calc(97vh - 12px); border-radius: 16px; }
  }


  /* 移动端：admin-theme 对 .el-dialog / .el-dialog__body 有 !important 限高，
     用更高优先级把外壳恢复成自适应高度，内部滚动交给 .dlg-body */
  @media (max-width: 768px) {
    :global(.el-dialog.trim-dialog-shell[style]) {
      width: 100vw !important;
      max-width: 100vw !important;
      max-height: 94dvh !important;
      height: auto !important;
      margin: 3dvh 0 !important;
      padding: 0 !important;
      border-radius: 16px !important;
      background: transparent !important;
      box-shadow: none !important;
      overflow: hidden !important;
    }
    :global(.el-dialog.trim-dialog-shell[style]::before) { display: none !important; }
    :global(.el-dialog.trim-dialog-shell[style] .el-dialog__body) {
      padding: 0 !important;
      max-height: none !important;
      overflow: hidden !important;
      display: flex !important;
      flex-direction: column !important;
      flex: 1 1 auto !important;
      min-height: 0 !important;
    }
    .trim-desk {
      max-height: 94dvh;
      border-radius: 16px;
    }
  }

</style>
