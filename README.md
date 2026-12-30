# 相机水印 CameraWatermark

Windows 本地照片水印工具：读取照片里的机身、镜头和拍摄参数，在照片底部自动排成信息卡。

[下载 Windows x64 便携版](https://github.com/StevenHFY/CameraWatermark/releases/latest) · [使用说明](使用说明.md) · [品牌与镜头说明](品牌与镜头说明.md)

## 效果图

以下为软件排版效果示例，视觉由 AI 生成，机身、镜头与曝光参数明确指定，不是对应机身的实拍样张，也不是照片真实 EXIF。示例仅用于说明排版和识别规则，详见 [效果图说明](docs/images/README.md)。

### Canon 佳能

![Canon 水印排版示例](docs/images/canon.png)

### Nikon 尼康

![Nikon 水印排版示例](docs/images/nikon.png)

### Sony 索尼

![Sony 水印排版示例](docs/images/sony.png)

## 可以做什么

- 按照片已有 EXIF 排出机身、镜头、实际焦距、光圈、快门和 ISO。
- 机身和镜头独立判断，支持常见原厂和适马、腾龙等副厂镜头的名称与部分系列细分。
- 区分 Canon EF/RF、L/DO，Sony G/GM/ZA，Nikon F/Z、S-Line 与已核对金圈型号等。缺失或冲突时不猜系列。
- 四种版式的镜头名称完整保持单行，长名称自动适配。
- 先预览，满意后保存当前或全部。默认成片进入系统“文档/当天日期”文件夹，保留原片。
- 本机处理，可离线使用；ZIP 完整解压后运行，无需另外安装 Python。

品牌覆盖不等于所有历史型号都逐台实拍验证。部分标志使用官网来源图形，其余使用中性文字；不表示品牌官方认证或合作。

## 使用便携版

1. 打开 [Releases](https://github.com/StevenHFY/CameraWatermark/releases)，下载 Windows x64 ZIP。
2. 将 ZIP **完整解压**，双击“相机水印.exe”。
3. 选择照片，查看预览，点击“保存当前”或“保存全部”。

请勿直接从 ZIP 预览窗口运行程序。未签名程序可能出现 Windows SmartScreen 提示。

## 从源码运行

需要 Windows、Python 3.11 或更新版本（包含 Tkinter）和 Pillow。项目在 Python 3.11 / Pillow 13.0.0 环境构建。

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe desktop_app.py

命令行批量另存：

    .\.venv\Scripts\python.exe watermark.py photo.jpg --output-dir .\output

标准 EXIF 读取可直接使用。需要 MakerNotes 镜头信息补充时，先获取固定版本的 ExifTool：

    pwsh -NoProfile -File .\fetch-exiftool.ps1

脚本从官方发行来源下载 13.71 Windows x64 ZIP，验证 SHA-256 后解压。ExifTool 未准备时，源码版仍可使用标准 EXIF；缺失信息会按现有降级规则处理。仓库不提交 ExifTool 二进制。

## 本机构建

需要 PowerShell 7 与 Python 3.11+。构建时会创建项目内的隔离环境，并按 requirements-build.txt 安装依赖。

    pwsh -NoProfile -File .\fetch-exiftool.ps1
    pwsh -NoProfile -File .\build-exe.ps1

指定 Python：

    pwsh -NoProfile -File .\build-exe.ps1 -Python "D:\Python\python.exe"

生成 dist/相机水印.exe 与 dist/相机水印-绿色便携版.zip。打包脚本收集依赖许可和来源说明。不要将 dist、构建缓存或自己的照片提交到仓库。

## 检查

    .\.venv\Scripts\python.exe check_badge_recognition.py
    .\.venv\Scripts\python.exe check_output_paths.py

这两项使用命名样例或临时合成图，检查保守系列识别、文档日期目录、只读预览及显式保存。原本地项目的真实照片和依赖它的验收记录未公开，不把这两项说成相机全型号实机验收。

## 输入与输出限制

- 支持 JPEG、PNG、TIFF、WebP；RAW、DNG、HEIC 请先导出 JPEG。
- 识别依赖照片已有信息。社交平台转存图可能已丢失 EXIF，缺失项目不会凭空补齐。
- 极长镜头名称在小图上会缩小，可能较难辨认。
- 成片另存为 JPEG，会重新编码；默认不写入原 EXIF。请保留原文件。
- 四种版式均保留单行镜头名，signature 版式显示品牌与系列标识。

## 许可与第三方

原创程序代码以 [MIT License](LICENSE) 开源。品牌名称、标志图形、官网原始素材、ExifTool、Python 与其他第三方组件 **不因本项目而转为 MIT**。参见 [THIRD_PARTY.md](THIRD_PARTY.md)、[第三方说明.md](第三方说明.md) 及 assets 中的来源记录。来源记录不授予额外商标或版权许可。

本项目与相机品牌没有官方隶属、认证或合作关系。


