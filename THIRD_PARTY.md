# Third-party notices / 第三方说明

## MIT 的范围

LICENSE 仅授予本项目原创代码和原创说明文档的 MIT 许可，不重新授权以下品牌图形、第三方软件或字体。

## 品牌与镜头图形

assets/g.png、gm.png、zeiss.png、assets/brands/ 及 assets/sources/、assets/brands/sources/ 中的官网图形属于各权利人。来源、处理步骤和校验值记录在：

- assets/sony-source.json
- assets/zeiss-source.json
- assets/brand-sources.json
- assets/lens-series.json

这些文件用于按照片信息标识实际器材，不表示官方认证或合作。官网来源不等于开放使用许可，来源记录不授予商标或版权许可。需要重新分发或用于其他产品时，应自行核对相应权利与条款。

Windows 字体由运行环境提供，本仓库及便携 ZIP 不分发字体文件。

## ExifTool

本仓库不提交 ExifTool 二进制。fetch-exiftool.ps1 按 assets/exiftool-source.json 获取固定版本的官方 Windows x64 发行包并校验 SHA-256；原发行包的 ExifTool、Strawberry Perl、Oliver Betz 启动器各保留其原条款。

官方项目：https://exiftool.org/
源码：https://github.com/exiftool/exiftool
Windows 包说明：https://oliverbetz.de/pages/Artikel/ExifTool-for-Windows

获取后保留发行包内 readme_windows.txt、LICENSE、Licenses_Strawberry_Perl.zip 等文件。package-portable.ps1 会将许可说明随便携包提供。

## 其他运行和构建组件

Python、Pillow、Tcl/Tk、PyInstaller 及其依赖以各自条款提供。本仓库的 requirements 文件仅标记版本，不改变其许可。便携发行包通过 package-portable.ps1 附带对应许可文本。

## 示例图片

docs/images 中的图片用于展示排版。若图中写有“排版示例/视觉示例”，其机身、镜头和拍摄参数不是实拍证据。示例不代表厂家背书；不要据此推断所有型号的实拍验证。

