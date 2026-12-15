# Word & World · Speaking Studio V5.0 Cloud

这是「以词入境」V4.4 的云端迁移版。原学习台、跟读及字幕校正工作台保留；66 条课程、65 个核心词索引和 28 份原图迁入独立资源库。录音与学习进度留在当前浏览器的 IndexedDB，不上传公开仓库。

## 学习入口

部署后访问 https://lovemoganna.github.io/en_studio/ 。资源库在 resources.html。无需安装本地 Python；语音未发布时不会降级为系统机械音。

## 资源生产

在 Actions > Word & World Cloud > Run workflow 中选择 main，设置 audio_limit（0–60）、voice 和 image_limit（0–10）。默认图片数量 0，不产生付费请求。语音由 Edge-TTS-Studio 固定提交 e475d91f973e3b6d15f5d085cf7c8b7421c0dcfa 的音频检查代码核验。主分支更新尝试补齐 9 条 Ava 语音，每日批次最多 30 条；不同角色通过手动批次补充。实际成功数量以资源库为准。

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
自动生成的候选可以在资源库查看并下载绑定确切字节的验收 JSON，提交到 content/approvals/ 后重新发布。未验收图片不得作为正式课程图；原有作品不会被自动覆盖。

## 发布与验证

工作流先运行契约测试、资源构建和 JS 语法检查，再部署。生产写入 cloud-output/ 后直接构建并发布，不依赖 GITHUB_TOKEN 推送触发新工作流。所有文件通过相对路径加载，适用于 /en_studio/ 子路径。

如首次配置 Pages，打开 Settings > Pages，将 Source 设为 GitHub Actions。资源数据和媒体是公开学习资产；不要上传私人内容。当前以静态网页为边界：任意新文本的云端语音仍使用原跟读工作台的 Edge-TTS-Studio 合成入口；私人记录不跨设备自动同步；实时 AI 对话未接入。已发布 MP3 支持浏览器缓存与下载，完整站点离线运行不是当前承诺。

## 目录

- index.html：原学习与校正工作台，静态语音索引。
- resources.html：缺失资源、任务导出、候选验收。
- content/seed.json、content/image-seed/：迁移原始资产；部署时无损解码。
- content/lessons/、content/imported-images/、content/approvals/：增量课程和人工验收。
- content/cloud-output/：持久化生成文件及任务状态。
- scripts/cloud_assets.py：资源生产、去重、验证、构建。
- scripts/test_cloud_assets.py：回归检查。
