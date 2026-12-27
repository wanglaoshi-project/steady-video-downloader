# 稳下 Steady 的第三方组件

Steady 自有代码采用 [GPL-3.0-or-later](LICENSE)。发布包里的第三方组件保留各自的版权和许可。构建脚本把许可原文、FFmpeg 源码及版本记录放到 Windows 和 Linux 的 `_internal/notices/`，macOS 的 `Steady.app/Contents/Resources/notices/`。其中 `versions.json` 包含构建工具，实际交付内容以发布包为准。

| 组件 | 用途与上游来源 | 随包说明 |
| --- | --- | --- |
| [CPython](https://www.python.org/downloads/source/) | Python 3.12 运行时 | PSF 许可及附带声明见 `Python-LICENSE.txt`。 |
| [Qt 6.10.3](https://download.qt.io/archive/qt/6.10/6.10.3/submodules/) 与 [PySide6、Shiboken](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.10.3-src/) | 桌面界面与系统集成 | 采用 LGPLv3 选项，动态库保持独立，允许替换兼容版本并为调试这些更改进行逆向工程。见 `Qt-LGPL-3.0.txt` 和 `LICENSE`。 |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) 与 [yt-dlp-ejs](https://github.com/yt-dlp/ejs) | 网页解析和配套脚本 | 使用 Python 包，保留其 Unlicense 及第三方声明。版本见 requirements.txt。 |
| [Deno 2.9.10](https://github.com/denoland/deno/tree/v2.9.10) | JavaScript 运行时 | MIT 许可，保留 Deno 作者声明。采用上游发布的独立程序。 |
| [FFmpeg 8.1.2](https://ffmpeg.org/releases/ffmpeg-8.1.2.tar.xz) 与 FFprobe | 本地合并、音视频检查 | 随包提供原版 FFmpeg 源码。Windows 选用 [GyanD Essentials](https://github.com/GyanD/codexffmpeg/releases/tag/8.1.2) 的 GPLv3 构建，附上游 README 和许可证。macOS 与 Linux 从源码构建，不启用外部编解码库，采用 LGPLv2.1 或后续版本。 |
| [PyInstaller](https://github.com/pyinstaller/pyinstaller) | 程序引导器及构建工具 | 保留包含引导器例外的许可文本。 |

Python 网络、媒体及元数据依赖的许可证按包名整理。可在 [PyPI](https://pypi.org/) 按 `versions.json` 的项目名和版本找到对应源码及作者信息。原生工具的下载地址、校验值及编译参数见 [tools/runtime.py](tools/runtime.py)。Windows 的 FFmpeg 构建另附上游的构建信息及源代码版本，可通过 `ffmpeg -buildconf` 查看配置。

发布前需核对随包的实际二进制版本、许可与完整对应源码，特别是 Windows FFmpeg 构建中各外部库的来源。保留发布标签、源码和对应构建资料，供使用者获取和重建。
