# 小说工作流实现说明

## 本次实现范围

本次改动聚焦在小说转视频链路，目标是把流程改成真正的章节串行处理，并同步更新前端和文档。

## 已完成改动

### 1. 上传后立即解析章节

- `create_workflow` 不再只保存原文
- 上传文件或文本后，会先完成章节解析并把章节列表写入工作流状态
- `upload` / `upload-file` 接口直接返回章节数据

相关文件：

- [app/services/workflow.py](/Users/eva/ai/projects/video/app/services/workflow.py)
- [app/api/routes.py](/Users/eva/ai/projects/video/app/api/routes.py)

### 2. 工作流改成章节串行流水线

新的处理顺序：

1. 取第 N 章
2. 生成该章分镜
3. 优化该章每个分镜的图像提示词和视频提示词
4. 对该章每个分镜先生成图片
5. 再基于图片生成视频
6. 合成该章视频
7. 章节完成后继续下一章

不再执行旧版的：

- 全量章节先分镜
- 全量分镜再批量出图
- 全量图片再批量出视频

相关文件：

- [app/services/workflow.py](/Users/eva/ai/projects/video/app/services/workflow.py)

### 3. 新增分镜专用提示词优化

为每个分镜新增专用 AI 优化，输出：

- `optimized_image_prompt`
- `optimized_motion_prompt`

这样分镜生成阶段产出的结果可以更直接喂给后面的图片和视频模型。

相关文件：

- [app/services/claude_service.py](/Users/eva/ai/projects/video/app/services/claude_service.py)
- [app/services/storyboard.py](/Users/eva/ai/projects/video/app/services/storyboard.py)

### 4. 前端改成真实上传 + 真实状态展示

前端不再只读取本地文件内容填文本框，而是：

- 文件上传后直接请求后端解析章节
- 章节状态会跟随后端工作流实时刷新
- 分镜区会逐章显示
- 预览区会实时显示图片和视频产物

相关文件：

- [static/novel.js](/Users/eva/ai/projects/video/static/novel.js)
- [static/novel.html](/Users/eva/ai/projects/video/static/novel.html)

### 5. 清理与补强

- 修复 `JimengAPI` 缺失 `base_url` 属性导致的测试失败
- 去掉重复的 `httpx` 依赖项
- 新增工作流测试，固定“逐章、逐镜头串行”的处理顺序

相关文件：

- [app/api/jimeng.py](/Users/eva/ai/projects/video/app/api/jimeng.py)
- [requirements.txt](/Users/eva/ai/projects/video/requirements.txt)
- [tests/test_workflow.py](/Users/eva/ai/projects/video/tests/test_workflow.py)

## 验证方式

运行：

```bash
python3 -m pytest -q
python3 -m py_compile app/api/routes.py app/services/workflow.py app/services/storyboard.py app/services/claude_service.py app/api/jimeng.py
node --check static/novel.js
```

## 后续扩展建议

如果继续往下做，优先级建议如下：

1. 为失败分镜增加重试和跳过能力
2. 支持章节级暂停 / 重跑
3. 把章节状态和分镜状态落到数据库，而不是只落 JSON
4. 给分镜优化增加可编辑入口，允许人工微调后继续生成
