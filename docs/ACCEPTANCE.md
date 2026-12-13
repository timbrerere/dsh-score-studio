# Universal Score Studio · 交付验收报告

日期：2026-12-12
环境：Windows · DeepSeek Harness Desktop 0.2（profile: desktop）· Python 3.12（Harness 自带运行时）· PyMuPDF

## 一、安装与加载

- 插件目录：`plugins/dsh-score-studio`
- 安装：`plugin_manager install_bundle` → `stage: install, enabled: true`
- 行状态：`include:score-studio` → `application: applied`（首轮因工具缺 output schema 失败，补齐后重新启用成功）
- 侧边栏入口「乐谱工作室」已在 Web GUI 出现（DOM 断言：`[aria-label="通用乐谱工作室"]` 存在）
- 客户端模块加载 URL：`/plugins/??...dsh-score-studio/client.js`（页面资源列表可见）
- 五个 Agent 工具已注册：`score_studio_status / import / recognize / tracks / export`

## 二、三项乐谱实测

| 乐谱 | 来源软件 | 页数 | 识别耗时 | 声部 | 小节 | 事件 | 音符 | 结果 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 测试 A | MuseScore 4.6.5 | 11 | ~2 s | SATB + 钢琴 | 130 | 1333 | 1173 | 可用 |
| 测试 B | Sibelius 24.6.1 | 8 | ~3 s | SATB | 72 | 1510 | 967 | 可用（歌词已按用户要求修正 16/17 小节） |
| 测试 C | Microsoft Print to PDF | 31 | ~9 s | 5 个声部容器 | 453 | 3516 | 4541 | 音符位置可参考；小节切分与 SATB 分层不可靠 |

### 测试 A

- 调号：3 个降号（Eb），拍号 2/4，速度 96，标题取自首页大字号文本。
- 声部：Soprano / Alto / Tenor / Bass / 钢琴；钢琴大谱表自动合并。
- 歌词：216 / 263 / 229 / 204 条（S/A/T/B），以单字/双字音节为主。
- 问题：1 个小节问题（第 103 小节无音符，实际为整小节休止未被识别）。
- 导出：MusicXML 494 KB、MIDI 11.8 KB；独立解析器回读：5 个 part、130 小节；MIDI format 1 / 480 division / 1173 note-on。

### 测试 B

- 拍号 12/8（第 1 系统识别为 12/8，后续系统沿用）；调号 C（谱面无调号）。
- 声部：S/A/T/B；页眉 6 行名称块（Body Percussion、Soprano、Alto、Alto、Tenor、Bass）中的 Body Percussion 被识别为非五线谱并跳过。
- 用户指定修正：第 16、17 小节 Tenor、Bass 的歌词按指定内容修正（歌词原文不在开源仓库重复），已在 `score.json` 与导出的 MusicXML 中核对（P3/P4，measure 16/17）。
- 某小节的录音读音：歌词参考 PDF 中没有对应转写，且没有录音可核对，**未擅自填写**，保留原识别结果，可在「歌词」视图逐字修改。
- 问题：1 个小节问题（第 0 小节为弱起，部分声部无音符）。
- 导出：MusicXML 408 KB、MIDI 9.6 KB。

### 测试 C

- 31 页，4541 个音符位置；5 个声部容器（S/A/T/B/Piano）。
- 显著问题：
  - 小节数 453，明显多于实际（小节线过检）。
  - 打印 PDF 没有音乐字体文本，谱号/调号靠路径推断；S/A/T/B 的符干分层不完整，出现 Bass 声部音高高于 Tenor 的情况。
  - 无休止符识别（0 个 rest），播放时以音符间隙处理。
- 结论：可作为“可播放草图/校对起点”，不能作为精确谱直接使用；需要人工校对或用其他 OMR 引擎。

## 三、功能验证（浏览器内断言）

| 功能 | 断言 / 证据 | 结果 |
| --- | --- | --- |
| 侧边栏入口 | DOM 存在 `[aria-label="通用乐谱工作室"]` | 通过 |
| 首页作品列表 | 3 个作品卡，状态“已识别” | 通过 |
| 工作区声部面板 | 5 个声部（S/A/T/B/钢琴），可改名（Soprano→女高音，API 回读持久化） | 通过 |
| 播放 | AudioContext `running`；2.2 s 后位置 3.14 拍（96 BPM 预期 ~3.5） | 通过 |
| 变速不变调 | tempo 1.0→0.6；1.5 s 内前进 1.48 拍（预期 ~1.44） | 通过 |
| 独奏 | Soprano solo 后增益 p1=1.0，其余 0.12 | 通过 |
| 小节循环 | 开启后 loop `{start:0,end:8,a:1,b:4}` | 通过 |
| 音符校对 | 点击和弦显示 `G#3 + E3`；♯ +1 后 API 返回 midi 58→59、拼写 B♭3→B3 | 通过 |
| 歌词编辑 | 测试 B 第 16 小节 Tenor/Bass 的歌词按指定内容显示；导出的 MusicXML 对应小节一致 | 通过 |
| 原谱视图 | 页面 PNG 200，1240×? 正常显示 | 通过 |
| 导出 | MusicXML/MIDI 独立解析通过 | 通过 |

### 单声部 / B1 导出（2026-12-12 追加）

- 测试 A Bass 声部第 1 层（B1）：`测试 A_B1.mid`、`测试 A_B1.mp3`、`测试 A_B1.wav`
- 整个 Bass 声部：`测试 A_Bass.mid/.mp3/.wav`
- MP3：单声道 44.1 kHz、192 kbps、约 129.5 秒，已裁掉 Bass 进入前的 ~26 秒静音；峰值 -1.5 dBFS，无削波（analyze_audio：clipped_samples=0）
- 插件界面断言：选中 Bass 后出现「第1层（B1）/第2层」，导出链接为 `format=mp3&part=p4&voice=1`；页面 fetch 返回 200 / audio/mpeg / 3110287 字节

测试截图（同目录）：`screenshots/score-home-final.png`、`score-workspace.png`、`score-playing.png`、`score-page-view.png`、`test-b-lyrics.png`、`score-b1-export.png`。

### B1 跟唱版（2026-12-13 追加）

- 人声音色（formant "啊"）+ 轻钢琴叠层 + 2 拍预备拍；预备拍后立即进入 B1，前面 26 秒静音不再保留。
- 文件：`测试 A_B1_跟唱_原速.mp3`（131.2s）、`测试 A_B1_跟唱_慢速75.mp3`（174.5s）、`测试 A_B1_跟唱_带节拍.mp3`、`测试 A_B1_纯人声_原速.mp3`。
- 波形检查：0s / 0.62s 两次点击（预备拍），约 1.25s 进入 B1；峰值 0.74、无削波。
- 插件界面断言：MP3 链接包含 `format=mp3&part=p4&timbre=voice&tempo=1&countIn=2&double=1`；HTTP 200 / audio/mpeg / 3,150,411 字节。
- 限制：这是合成器“啊”音色，不是 AI 歌词演唱；音高来自识谱结果，若发现错音需在卷帘校对后重新导出。
### AI 跟唱（2026-12-13 追加）

- 用本机 GPT-SoVITS 克隆音色（zh-c）逐字合成，基频测量后 rubberband 变调到目标音高（formant=preserved），再按音符时值拉伸；2 拍预备拍后进入旋律。
- 文件：`测试 A_B1_AI跟唱_zh-c.mp3`（131.2s）、`测试 A_B1_AI跟唱_慢速75.mp3`（174.5s）。
- 断言：223 个音符全部合成；峰值约 0.70、无削波；相同音节缓存，重复导出约 9 秒。
- 限制：这是“强行唱”，TTS 语气与辅音会在变调/拉伸后失真，长音机械；ASR 无法作为清晰度判据。它确实使用了用户克隆音色，但不是 OpenUtau 级歌声合成。
## 四、已完成 / 未完成 / 未验证

### 已完成

- P0：PDF/图片导入、矢量识谱、统一数据模型、MusicXML/MIDI 导出、多轨播放、独奏/静音/音量、变速、小节循环、从当前小节播放、原谱/卷帘/歌词视图、音符级校对。
- P1：合唱声部选择与练习预设（只听/全体/突出/静音跟唱）、钢琴声部（按谱表）分轨、歌词编辑与显示、多作品管理、按乐谱类型动态界面（合唱/钢琴/合奏）。
- 用户指定的 测试 B 16/17 小节男声歌词修正。
- 7 个 Agent 工具 + `/score/api` HTTP 面。
- 插件安装与 Web 加载、截图验证。

### 未完成

- P2：AI 歌声合成（OpenUtau 等）未接入；当前合唱为合成器“合唱‘啊’”音色。
- 麦克风演奏/演唱反馈、进度记录。
- SoundFont/FluidSynth 音源（播放器为 Web Audio 内置合成器）。
- Audiveris 集成（已试跑，未接入）。
- 用户提到的第 33 小节读音（缺录音/转写依据，未改）。
- 测试 C 的精确小节切分与 SATB 分层。
- 联音线/延音线合并、反复记号展开、装饰音、跨谱表连线。

### 未验证

- 真实听觉验收：自动化环境只能确认 AudioContext running、调度器推进与增益值，无法代替人耳判断音色与混音；请在本机实际播放确认。
- 其他 Sibelius 字体变体 / Finale / LilyPond / 手写谱 / 扫描图片的识谱准确率（本次只测了 3 份矢量 PDF）。
- 插件在全新 profile / 其他机器上的安装（依赖 Python 路径自动探测）。

## 五、复现命令

```powershell
# 安装
plugin_manager action=install_bundle target=<插件目录>

# 命令行识谱
python plugins/dsh-score-studio/engine/cli.py recognize --input <score.pdf> --outdir <out>

# 导出
python plugins/dsh-score-studio/engine/cli.py export --score <out/score.json> --format midi --out <out/score.mid>
```

数据目录：`score-studio-data/works/<workId>/`。



