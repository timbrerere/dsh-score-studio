# Changelog

## 0.3.0 — 2026-12-14

- 打印成 PDF 的谱：合并路径拆分、低音谱号识别、路径调号、整小节休止、临时升降号、小节末尾补休止
- 新增 `engine/self_test.py`：在本地样例上回归检查低音谱号/休止/临时升降号/小节时值，调号读数作为信息项

## 0.2.0 — 2026-12-13

前端重做（只改 `client.js`，功能与接口不变）。

- **退不出去**：关闭按钮移到左上角并带文字（Windows 的原生窗口按钮盖住右上角，旧版只有右上角一个 ×），新增 Esc 关闭；侧边栏入口改成开关式并显示激活态；面板改成 `position: absolute` 填满 frame 内容区，不再盖住标题栏。
- **页头**：统一样式（关闭 / 作品 / 标题 / 视图切换 / 导出），窄窗口自动换行，标题过长省略。
- **首页**：拖放区改成虚线 hero，作品卡片重做状态徽标与元信息，补「正在读取 / 正在处理」状态，切作品时重置页码。
- **主题**：主按钮文字改用 `--dsw-alias-label-primary-foreground`（深色主题下品牌色接近白色，写死白字会看不见）；卡片、分隔线改用 `color-mix` 与 `border-l3`，浅色主题下不再全是白底。
- Esc 不再在编辑输入框时关闭面板；重复挂载不会再往侧栏塞第二个入口。
- **AI 跟唱**：新增 `score_studio_sing_voice` 与 `python engine/cli.py sing`，用本机克隆音色逐字合成、变调、拉伸后按谱面拼接，带预备拍与可选钢琴引导。
- 音色档案改为 `config.voiceProfiles`（refAudio / promptText / language），发布版不内置任何参考音；未配置时给出明确错误。
- 新增 `config.voiceEngineUrl`（默认 `http://127.0.0.1:9880`）。

## 0.1.0 — 2026-12-12

首个公开版本 / First public release.

- PDF / PNG / JPG / JPEG / WEBP 导入，多页矢量识谱（谱号、调号、拍号、音符、休止、附点、歌词、力度、速度、声部名称）
- 统一乐谱模型 → MusicXML 4.0 / MIDI format 1
- 侧边栏「乐谱工作室」：钢琴卷帘 / 原谱 / 歌词三视图，音符级校对
- 多声部播放：独奏、静音、音量、改名、换乐器、30%–150% 变速不变调、小节循环、从当前小节播放
- 合唱练习预设与钢琴按谱表分轨
- 单声部导出：MIDI / MP3 / WAV（含「第 1/2 层」）
- 六个 Agent 工具：`score_studio_status` / `import` / `recognize` / `tracks` / `export` / `export_voice`
- `/score/api` HTTP 面，走 Harness 浏览器会话鉴权
- 已知限制见 README「已知限制」：OMR 不是 100%，AI 歌声、麦克风反馈、SoundFont 未接入
