# Word & World · Speaking Studio V5.0 Cloud

这是「以词入境」V4.4 的云端迁移版。原学习台、跟读及字幕校正工作台保留；66 条原始课程、65 个核心词索引和 28 份原图迁入独立资源库，后续课程增量导入；当前实时资源数量以资源库为准。录音与学习进度留在当前浏览器的 IndexedDB，不上传公开仓库。

## 学习入口

部署后访问 https://lovemoganna.github.io/en_studio/ 。资源库在 resources.html。无需安装本地 Python；语音未发布时不会降级为系统机械音。

## 资源生产

在 Actions > Word & World Cloud > Run workflow 中选择 main，设置 audio_limit（0–60）、voice 和 image_limit（0–10）。默认图片数量 0，不产生付费请求。语音由 Edge-TTS-Studio 固定提交 e475d91f973e3b6d15f5d085cf7c8b7421c0dcfa 的音频检查代码核验。普通主分支更新只验证、构建和发布已持久化资源；定时任务每两小时补充基础音色，每批最多 60 条，基础音色齐全后停止自动生成。其他音色由手动批次补充。带有明确 `[story-audio]` 标记的所有者提交仅补充九个基础连续情境朗读。实际成功数量以资源库为准。

生成图片前在仓库 Actions Secrets 配置 OPENAI_API_KEY，并由仓库所有者手动运行正数 image_limit。使用 gpt-image-1.5 生成候选，可能产生 API 费用。每次付费请求之前提交持久化 reservation；不明确结果不自动重试。候选需人工确认语义和质量后才进入学习台。密钥绝不能写入公开仓库或网页。

## 增量导入

在 content/lessons/ 增加 JSON 文件，例如：
```json
{"assets":[{"id":"unique-example-01","word":"word","pattern":"English pattern","meaning":"Simple English meaning","sentence":"Complete original English sentence.","cue":"Natural English question?","transfer":"New English situation and task.","visual_contract":"Exact semantic relationship to illustrate.","focus":"English pattern"}]}
```
ID 不可复用；不同内容使用新 ID。原课程和学习记录依 ID 关联。资源库可下载任务和导入模板。

外部图片以 `content/imported-images/<id>.png`（或 jpg / webp）上传，验收记录 `content/approvals/<id>.json`：
```json
{"id":"unique-example-01","image_key":"<资源库任务给出的 image_key>","source":"import","filename":"unique-example-01.png","sha256":"<图片文件 SHA-256>","approved":true}
```
免费确定性语义图与付费候选均在资源库待验收区显示，不自动进入课程。资源库先读取图片字节并核对 SHA-256，再允许逐张人工验收。可以单独下载 JSON 到 `content/approvals/`，也可以逐图勾选后一次下载批量清单，提交到 `content/approval-batches/`：

```json
{"schema":1,"approvals":[{"id":"unique-example-01","image_key":"<资源库任务给出的 image_key>","source":"candidate","sha256":"<候选图片文件 SHA-256>","approved":true}]}
```

同一个场景的单图和批量审批不得重复；审批记录的 ID、语义提示身份、文件摘要与批准状态均须一致，否则构建失败。未验收图片不得作为正式课程图，既有作品不会自动覆盖。候选可用、正式图音完整和语言掌握是三个不同的指标。

## 发布与验证

工作流先运行契约测试、资源构建和 JS 语法检查，再部署。构建门禁要求 65 个核心词各有至少一个正式配图及三类可听语音场景，并以实际构建数据验证所有首选音色下的首次进入逻辑。生产写入 cloud-output/ 后直接构建并发布，不依赖 GITHUB_TOKEN 推送触发新工作流。所有文件通过相对路径加载，适用于 /en_studio/ 子路径。

如首次配置 Pages，打开 Settings > Pages，将 Source 设为 GitHub Actions。资源数据和媒体是公开学习资产；不要上传私人内容。当前以静态网页为边界：任意新文本的云端语音仍使用原跟读工作台的 Edge-TTS-Studio 合成入口；私人记录不跨设备自动同步；实时 AI 对话未接入。已发布 MP3 支持浏览器缓存与下载，完整站点离线运行不是当前承诺。

## 目录

- index.html：原学习与校正工作台，静态语音索引。
- resources.html：缺失资源、任务导出、候选验收。
- content/seed.json、content/image-seed/：迁移原始资产；部署时无损解码。
- content/lessons/、content/imported-images/、content/approvals/、content/approval-batches/：增量课程与单图/批量验收。
- content/cloud-output/：持久化生成文件及任务状态。
- scripts/cloud_assets.py：资源生产、去重、验证、构建。
- scripts/test_cloud_assets.py：回归检查。
