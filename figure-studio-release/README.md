# 科研绘图助手 · Figure Studio

用 AI 推荐科研图表，在桌面编辑器中调整字段和样式，定稿后同时导出图表与可复绘的 Python 源码。

## 能做什么

- **浏览模板**：按图名、研究问题或类别筛选 50 张示例图。
- **管理数据**：导入数据文件或文件夹，选择参与绘图的表，核对字段类型。
- **辅助选图**：输入研究问题，让模型根据表结构推荐图表，也可以手动选择模板和数据表。
- **编辑与导出**：调整字段映射、标题、坐标轴和配色，预览结果后导出 PNG、PDF 或 SVG，以及配套的 Python 脚本。

## 快速开始

已在 Windows 与 Python 3.12 下验证。克隆仓库后，在 PowerShell 中运行：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe studio.pyw
```

首次使用可从「模板图库」选择任一模板，再点「用示例编辑」。浏览模板、手动编辑及本地导出可离线使用。需要 AI 辅助时，在「模型接口」填写兼容 API 地址、服务商提供的模型名称和本次会话的 API Key。

## 数据与隐私

- AI 请求会发送研究问题、字段名和字段类型等表结构信息。原始数据记录和本地文件路径在本机处理。输入研究问题前，请移除其中的敏感信息。
- 模型地址和名称可以保存为本地 `settings.json`，在界面填写的 API Key 仅用于当前会话。DeepSeek 也可读取当前进程的 `DEEPSEEK_API_KEY` 环境变量。
- 使用真实数据导出的 Python 脚本可能包含数据源路径。公开分享脚本前，请先检查并替换本地路径。

## 开发与验证

```powershell
New-Item -ItemType Directory -Force cache\temp | Out-Null
.\.venv\Scripts\python.exe verify_gallery.py
.\.venv\Scripts\python.exe verify_library.py
```

图库预览由内置合成示例生成。离线验证使用临时表和固定模型响应。
