# 视频生成工具

基于 FastAPI 的即梦视频生成服务，包含两条工作流：

- `/`：单次文生图 / 图生视频
- `/novel`：小说上传后按章节串行处理的漫剧工作流

## 当前小说工作流

上传小说文件或粘贴小说文本后，系统会先完成章节解析，然后按章节依次执行：

1. 生成当前章节分镜
2. 用专门的 AI 提示词优化每个分镜的图像提示词和视频提示词
3. 对每个分镜先生成图片
4. 再基于该图片生成视频
5. 合成当前章节视频
6. 继续处理下一章

这个流程的目标是保证章节内的分镜、图像和视频是一条串行链路，而不是先全量分镜、再全量出图、再全量出视频。

## 目录结构

```text
video/
├── app/
│   ├── main.py
│   ├── config.py
│   ├── api/
│   │   ├── jimeng.py
│   │   └── routes.py
│   ├── models/
│   │   └── database.py
│   ├── services/
│   │   ├── claude_service.py
│   │   ├── novel_parser.py
│   │   ├── storyboard.py
│   │   ├── video_composer.py
│   │   └── workflow.py
│   └── utils/
│       └── storage.py
├── static/
│   ├── index.html
│   ├── novel.html
│   ├── script.js
│   ├── novel.js
│   └── style.css
├── data/
├── uploads/
├── results/
├── tests/
├── config.yaml
├── requirements.txt
├── Dockerfile
└── docker-compose.yml
```

## 本地启动

安装依赖：

```bash
python3 -m pip install -r requirements.txt
```

启动服务：

```bash
python3 -m uvicorn app.main:app --reload
```

访问地址：

- 首页：[http://localhost:8000](http://localhost:8000)
- 小说工作流页：[http://localhost:8000/novel](http://localhost:8000/novel)

## 配置

默认读取顺序：

- `config.local.yaml`
- `config.yaml`

建议把真实密钥放在 `config.local.yaml`，仓库中的 `config.yaml` 保持模板。

在配置文件中需要提供：

- 即梦 AK/SK
- Claude 兼容接口地址、模型和 API Key
- 上传目录、结果目录

建议不要把真实密钥提交到仓库。

## 核心模块

- [app/main.py](/Users/eva/ai/projects/video/app/main.py)：应用入口和静态资源挂载
- [app/api/routes.py](/Users/eva/ai/projects/video/app/api/routes.py)：HTTP 接口
- [app/services/workflow.py](/Users/eva/ai/projects/video/app/services/workflow.py)：小说工作流编排
- [app/services/storyboard.py](/Users/eva/ai/projects/video/app/services/storyboard.py)：章节分镜生成与优化
- [app/services/claude_service.py](/Users/eva/ai/projects/video/app/services/claude_service.py)：Claude 兼容接口与提示词优化
- [app/services/video_composer.py](/Users/eva/ai/projects/video/app/services/video_composer.py)：FFmpeg 章节合成

## 测试

运行测试：

```bash
python3 -m pytest -q
```

当前测试覆盖：

- 配置加载
- 即梦 API 基础结构
- 文件存储初始化
- 章节串行工作流顺序

## 容器运行

```bash
docker compose up --build
```
