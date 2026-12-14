# Universal Score Studio · 通用乐谱工作室

[English](README.en.md) | 中文

> **状态：0.3.0，仍在开发中。**

面向所有音乐学习者、演奏者、教师和合唱团成员的 DeepSeek Harness 插件：上传五线谱 PDF/图片，自动识谱，校对，生成 MusicXML/MIDI，并按声部/乐器分轨播放与练习。

> 这个插件把「通用识谱引擎」和「按声部分轨播放」分开实现。数据结构里没有写死 SATB，也没有写死钢琴或 Bass；合唱模式只是根据识别出的声部自动出现的一种界面状态。

## 1. 安装

### 方式 A：从 GitHub 安装（推荐）

**插件 → 添加插件**，填：

```
github:timbrerere/dsh-score-studio
```

或命令行：

```sh
dsh plugin --profile <profile> add github:timbrerere/dsh-score-studio
```

安装后重启 Harness 或刷新页面。侧边栏会出现 **乐谱工作室**，聊天里也可以直接让 Agent 调用 `score_studio_*` 工具。

### 方式 B：从本地目录安装

**插件 → 添加插件 → 选择本地目录**，指向本目录；或用 `plugin_manager action=install_bundle target=<本目录绝对路径>`。

### 依赖

- Python 3.10+，`pymupdf`（PyMuPDF）、`numpy`、`Pillow`
- 默认依次寻找：`config.pythonPath` → `DSH_PYTHON` → Harness 自带运行时 Python（`~/.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/python.exe`）→ `PATH` 上的 `python`。
- MP3 单声部导出需要 `ffmpeg`：依次寻找 `config.ffmpegPath` → `DSH_FFMPEG` → 内置 ffmpeg-static → `PATH`。

## 2. 使用

1. 侧边栏点击 **乐谱工作室**。
2. 拖入 PDF/PNG/JPG，或点「上传乐谱」。
3. 自动识别后进入工作区：
   - 左侧：声部/轨道列表（改名、换乐器、静音 M、独奏 S、音量）
   - 中间：钢琴卷帘 / 原谱 / 歌词三个视图
   - 右侧：音符校对（改音高、时值、歌词、删除）
   - 底部：播放/暂停/停止、速度 30%–150%（变速不变调）、小节循环、从当前小节播放
4. 合唱作品会出现「只听所选 / 全体 / 突出 / 静音跟唱」练习预设；钢琴作品按声部（左右手所在谱表）分轨。
5. 右上角导出 **MusicXML** 或 **MIDI**。

## 2.1 只导出某一个声部（例如 B1）

1. 打开作品，在左侧点选声部（例如 **Bass**）。
2. 面板底部出现「导出所选声部」。如果这个声部有分声部（第 1/2 层），先点 **第1层（B1）** 或 **第2层**。
3. 点 **MIDI** / **MP3** / **WAV** 即可下载单声部文件。

- MP3 用内置合成器（钢琴音色）离线渲染，导出前会自动剪掉该声部进入前的静音；需要完整时间轴时用 WAV 并配合 `--no-trim`（命令行）。
- Agent 侧对应工具：`score_studio_export_voice`，参数 `workId`、`part`（Bass / p4 / S…）、`voice`（1/2，可选）、`format`（midi / mp3 / wav）。
- 命令行：

```powershell
python engine/cli.py render --score <score.json> --part Bass --voice 1 --out B1.mp3 --ffmpeg <ffmpeg.exe>
python engine/cli.py export --score <score.json> --format midi --part Bass --voice 1 --out B1.mid
```

## 2.2 跟唱版（人声旋律 + 预备拍 + 慢速）

在「导出所选声部」里还可以选：
- **人声音色 / 钢琴音色**
- **100% / 75% / 60%** 速度
- **预备拍 2 拍**（点两下直接进旋律，不保留前面的长静音）
- **跟唱叠钢琴**（人声下垫一层轻钢琴，音高更容易跟）

推荐用法：选 Bass → 第1层（B1）→ 人声音色 + 跟唱叠钢琴 + 75% + 预备拍 2 拍 → MP3。练熟后再导 100%。

## 2.3 AI 跟唱（用你的克隆音色强行唱）

除了合成器“啊”音色，插件还能调用本机 GPT-SoVITS 克隆音色，把歌词逐字唱出来：

1. 先确保本机语音引擎在线（侧栏「本机语音」或 `voice_engine start`）。
2. 在「导出所选声部」里点 **AI 跟唱**（首次很慢，逐字合成；相同字会缓存，之后快）。
3. 引擎对每个音节做：TTS → 测基频 → rubberband 变到目标音符频率（保留共振峰）→ 拉伸到音符时值 → 按小节拼接，并带 2 拍预备拍。

- Agent 工具：`score_studio_sing_voice(workId, part, voice, profile, tempo, count_in)`
- 命令行：

```powershell
python engine/cli.py sing --score <score.json> --part Bass --voice 1 --profile zh-c --tempo 1 --count-in 2 --out B1_AI.mp3 --ffmpeg <ffmpeg.exe>
```

AI 跟唱需要在本机配置音色档案（发布版不内置任何样本）。在 profile 的 `cordis.patch.yml` 里给 `score-studio` 加：

```yaml
- id: score-studio
  config:
    voiceEngineUrl: 'http://127.0.0.1:9880'
    voiceProfiles:
      zh-c:
        refAudio: 'C:\path\to\reference.wav'
        promptText: '参考音里说的那句话，逐字一致'
        language: zh
```

`refAudio` 是你自己录的 3–10 秒参考音，`promptText` 必须与录音逐字一致；档案格式与 `dsh-local-voice` 相同。没有配置时，AI 跟唱会明确报「音色档案没有配置」，不会悄悄用别人的声音。

> 这是“强行唱”：TTS 的说话语气还在，长音会拉伸、音高由谱面强制，听感会机械甚至怪；它不是 OpenUtau 那种真正的歌声模型。优点是确实用了你的音色，而且每个字对得上音符。

## 3. 识谱引擎

`engine/omr_vector.py` 直接读取 PDF 的矢量几何，而不是先把整页栅格化再猜：

- 五线谱检测：水平线的五连分组（间距一致、x 范围一致）
- 系统/小节：按「共享小节线」分组谱表；小节线按每行谱表投票，过滤符干
- 谱号：SMuFL 码位（MuseScore）→ Sibelius Opus 码位表 → 矢量路径形状回退
- 调号/拍号：系统起点临时记号计数；SMuFL 拍号数字、Opus 数字或文本数字
- 音符：SMuFL 码位 / Sibelius Opus 表 / 打印 PDF 的实心/空心符头路径
- 节奏：符头类型 + 符尾/符杠 + 附点；小节内按 x 顺序与拍号对齐，缺拍/多拍会记警告
- 歌词：按谱表下方文本块与音符 x 对齐（中文逐字、西文按音节）
- 多声部：优先按符干方向分层（上层符干向上、下层向下），否则按中线两侧
- 声部/乐器：页眉名称块、谱表左侧名称、按谱号+谱表数量的几何推断；大谱表自动合并为钢琴

输出统一模型（`engine/score_model.py`）：作品 → 系统 → 谱表 → 声部 → 小节 → 音符/休止/和弦，时间以四分音符为单位，附歌词、力度、置信度、来源页/坐标与告警。导出器在 `engine/exporters.py`（MusicXML 4.0、SMF format 1）。

### 打印成 PDF 的谱（0.3.0）

打印导出的 PDF 没有音乐字体文本，0.3.0 针对这类谱修了几处：

- 合并成一条路径的符头/休止先拆回子路径再判断；
- 低音谱号按宽度与高度区分（之前被当成高音谱号，整条男声高 12 个音级）；
- 调号从路径形状读，不再整片漏掉；
- 整小节休止条不再被当成符头；
- 小节末尾漏认的休止写成休止，不再延长前一个音。

`python engine/self_test.py` 会在 `score-studio-data/works/*/source.pdf` 上跑这五类回归检查。

## 4. Agent 工具

| 工具 | 作用 |
| --- | --- |
| `score_studio_status` | 引擎状态、Python 路径、作品数 |
| `score_studio_import` | 导入本地 PDF/图片，返回 workId |
| `score_studio_recognize` | 识别并生成 score.json |
| `score_studio_tracks` | 列出声部/轨道与统计 |
| `score_studio_export` | 导出 musicxml / midi / json |
| `score_studio_export_voice` | 导出单个声部/分声部为 midi / mp3 / wav |
| `score_studio_sing_voice` | 用本机克隆音色生成 AI 跟唱 mp3（需配置 voiceProfiles） |

HTTP 面：`/score/api/*`（与 Web 面板共用同一套操作，浏览器会话鉴权）。

## 5. 三项实测（本机，2026-12-12）

| 乐谱 | 页数 | 耗时 | 声部 | 小节 | 音符 | 结果 |
| --- | --- | --- | --- | --- | --- | --- |
| 测试 A（MuseScore 4） | 11 | ~2s | SATB + 钢琴 | 130 | 1173 | 可用于播放/校对；歌词基本齐全 |
| 测试 B（Sibelius 24） | 8 | ~3s | SATB | 72 | 967 | 可用于播放/校对；已写入用户指定 16/17 小节男声歌词更正 |
| 测试 C（Print to PDF） | 31 | ~9s | SATB + Piano | 453 | 4541 | 音符位置可用，但小节切分与 S/A/T/B 分离不可靠，需人工校对 |

导出的 MusicXML 用独立解析器回读校验：part 数、小节数、和弦、歌词、调号/拍号均正确；MIDI 头为 format 1、division 480，note-on 数与模型音符数一致（测试 A 1173）。可用 `python engine/cli.py export` 重新生成。

## 6. 已知限制（不粉饰）

- **OMR 不是 100% 准确**。节奏由符头/符杠和小节内 x 位置推断，复杂连音、跨谱表连线、装饰音、反复跳房子会漏或错；结果带 confidence 与 `issues`，请在右侧「校对」里改。
- **「打印成 PDF」的测试谱**没有音乐字体文本，谱号/调号/休止符只能从路径形状推断，S/A/T/B 分层与 453 小节切分明显偏多；它目前是「可播放草图」，不是可交付的精确谱。
- **Sibelius Opus 码位表**目前覆盖了实测谱中出现的谱号、音符、休止、升降号；其他 Sibelius 字体变体可能落到形状回退，准确率下降。
- **AI 歌声合成未实现**：当前合唱声部用 Web Audio 的「合唱‘啊’」音色（共振峰合成），不是 OpenUtau/人声模型。插件里没有把 MIDI 音色和 AI 人声混为一谈。后续接入需要本地歌声引擎与声库授权。
- **演奏反馈（麦克风音高/节奏检测）未实现**（P2）。
- **SoundFont/FluidSynth 未接入**：播放器是浏览器内置合成器；导出 MIDI 后可用于任何 SoundFont 播放器。
- Audiveris 5.11 已下载并试跑（单页 ~95–110 秒，输出 MusicXML 但无歌词、测试 C 只识别出 181 个音符），未接入插件；插件不会假装调用它。

## 7. 目录

```
engine/            Python 识谱、模型、导出、CLI
index.js           Host：/score/api、6 个 Agent 工具、工作区存储
client.js          Web：侧边栏入口 + 全屏工作台（React，无构建步骤）
locale/            zh/en 文案
docs/              插件详情页与预览图
```

数据默认写入 `~/.dsh/dsh-score-studio/works/<workId>/`（`source.*`、`score.json`、`pages/`、`exports/`），可用 `cordis.patch.yml` 的 `config.dataDir` 改到别处。

## 8. 开发

```powershell
# 命令行识谱与导出
python engine/cli.py recognize --input <score.pdf> --outdir <out>
python engine/cli.py export --score <out/score.json> --format midi --out <out/score.mid>
python engine/cli.py render --score <out/score.json> --part Bass --voice 1 --out B1.mp3 --ffmpeg <ffmpeg.exe>
python engine/self_test.py
```

## License

MIT，见 [LICENSE](LICENSE)。
