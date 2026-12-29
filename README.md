# 稳下 Steady · 开源批量视频下载器

**一条卡住，其他照下。** 复制抖音分享文字，或一次粘贴多条视频链接。稳下会自动识别剪贴板里的链接，为每条视频单独保存进度，断流后自动重试，支持断点续传。

**一件商品，一个文件夹。** 粘贴淘宝、天猫、1688 或阿里巴巴国际站商品链接，按需保存主图、详情图、规格图和商品视频。[查看商品素材用法和限制](#商品图片与视频)

Steady is a free, open-source video downloader for Windows, macOS and Linux. Download Douyin videos in batches and resume interrupted transfers. [English guide →](README.en.md)

**[下载完整版](#开始使用)**　·　[商品图片与视频](#商品图片与视频)　·　[抖音视频下载](#抖音链接)　·　[支持范围](#支持范围与隐私)　·　[实测记录](docs/verification.md)　·　[反馈问题](https://github.com/wanglaoshi-project/steady-video-downloader/issues)

> **10 条任务，1 条卡在 70%。** 在 Windows 模拟断流测试中，其余 9 条先后完成。卡住的那条约 31 秒后从原位置续传，最终 10 份文件都与源文件逐字节一致。[查看复测方法](docs/verification.md#复测)

![稳下桌面端的批量下载和断点恢复界面，任务为演示数据](docs/queue.png)

## 开始使用

选择你的系统，点击文件名下载 [v0.1.0-rc.5 预发布版](https://github.com/wanglaoshi-project/steady-video-downloader/releases/tag/v0.1.0-rc.5)，再完整解压到可写目录。无需另装 Python、yt-dlp 或 FFmpeg。GitHub 的 **Source code** 只包含源码。

| 系统 | 文件名 | 启动方式 |
| --- | --- | --- |
| Windows x64 | [Steady-windows-x64.zip](https://github.com/wanglaoshi-project/steady-video-downloader/releases/download/v0.1.0-rc.5/Steady-windows-x64.zip) | 打开 Steady 文件夹，双击 `Steady.exe`，保留旁边的 `_internal` 文件夹。 |
| macOS Apple 芯片 | [Steady-macos-arm64.zip](https://github.com/wanglaoshi-project/steady-video-downloader/releases/download/v0.1.0-rc.5/Steady-macos-arm64.zip) | 解压后打开 `Steady.app`。 |
| macOS Intel | [Steady-macos-x64.zip](https://github.com/wanglaoshi-project/steady-video-downloader/releases/download/v0.1.0-rc.5/Steady-macos-x64.zip) | 解压后打开 `Steady.app`。 |
| Linux x64 | [Steady-linux-x64.tar.gz](https://github.com/wanglaoshi-project/steady-video-downloader/releases/download/v0.1.0-rc.5/Steady-linux-x64.tar.gz) | 面向 Ubuntu 24.04 桌面环境。在解压后的 Steady 目录运行 `./Steady`。 |

完整包包含界面、下载组件、FFmpeg、FFprobe 和 Deno。下载时需要网络及访问相应素材的权限。预发布应用没有商业代码签名，macOS 构建未经 Apple Developer ID 签名和公证，系统可能阻止启动。遇到安全警告请先核对来源与校验值，不要为此关闭系统安全保护。

1. 复制视频网页链接、带链接的分享文字或多行网址。点击“粘贴”，也可以直接粘贴到输入框。
2. 选好文件夹。点“一键下载”会为每条视频选择最高可用画质。点“选视频和画质”可以只选部分条目，也能修改单条清晰度。
3. 在队列中查看进度、暂停、继续或取消任务。合并和检查完成后，用文件夹按钮查看成品。同名文件会自动编号。
4. 如果某条未完成，检查提示后重试。清理记录不会删除已保存的成品。移除未完成的任务会同时删除它的临时文件。

### 商品图片与视频

从 `v0.1.0-rc.4` 起，稳下可识别**淘宝、天猫、1688 和阿里巴巴国际站**的商品链接。选好保存目录后，粘贴多件商品的链接，点 **一键下载**。每件商品单独建文件夹，里面按 **主图、详情图、规格图、商品视频** 分类。只想保存某几类时，点 **商品素材** 勾选。

![商品素材选择窗口，使用示例商品编号](docs/product.png)

**遇到登录、验证或没找到图片时**，在浏览器打开你有权访问的商品页，滚动到详情图片加载完成。点一下网页正文，全选并复制（Windows 和 Linux 用 Ctrl+A、Ctrl+C，Mac 用 ⌘A、⌘C）。在稳下点 **商品素材 → 导入已复制的网页 → 读取已复制的网页**，核对商品名称和各类数量，再点下载。只复制地址栏里的网址无法导入网页内容。

稳下只处理页面或剪贴板中实际包含的素材地址。浏览器可能省略视频、未加载的图片或部分规格。遇到某个文件失败，可先用任务右侧的文件夹按钮查看已保存的部分，重试时跳过已保存且地址和文件大小未变的素材。单件商品最多识别 300 个素材，单张图片上限 64 MiB，单个商品视频上限 2 GiB。

导入时在本机解析网页，不保存网页原文，不执行页面脚本。确认下载后，未完成的导入任务会在本地数据库保存商品名、所选素材地址及规格名，用于恢复。完成后移除导入清单。请勿将队列数据库上传到公开仓库。

### 抖音链接

从 `v0.1.0-rc.5` 起，稳下读取普通播放源的 MP4 视频轨，按实际分辨率选择画质。同一清晰度优先选择平均码率较高的版本。**如果只找到带平台水印的分享版，会跳过并说明原因。** 想重新下载旧版保存的文件，请重新粘贴作品链接，已有文件会保留。

从 `v0.1.0-rc.3` 起，支持粘贴抖音分享文字、`v.douyin.com` 短链接、`/video/` 作品链接和带 `modal_id` 的精选页链接。旧版解析失败的任务可以在新版本的“未完成”列表里点“重新尝试”，不需要删除记录。

同一条作品，旧版保存的是带抖音角标和片尾的 720p 分享版。新版找到的最高播放档是 **1080p**，我们逐帧核对了原角标所在的两个位置，未发现抖音角标，分享片尾也消失了。页面标注的 1440p 实际返回 1080p，因此画质列表只显示真实分辨率。[查看这条样片的验证记录](docs/verification.md)

播放版可能经过平台转码，不能保证与作者上传文件完全一致。稳下不裁切或涂抹画面，不移除创作者已嵌入的标识，不读取浏览器登录信息。私密、限制下载、已下架、需要验证的作品和图文相册暂不支持。

## 断流时会发生什么

- 每条视频有独立进程、临时文件和恢复记录。默认最多 3 条并行。关闭再启动后继续调度未完成的任务，主动暂停或取消的任务保持原状态。
- 实际传输长时间没有新数据时尝试续传。HTTP 文件核对续传位置和版本信息。分段点播只保留完整片段的进度，缺片会报告失败。慢速下载、排队和音视频合并单独处理。
- 续传不可用时，每个任务最多自动从头重下一次，重启不能重置次数。再次失败后保留可恢复的内容。若确需全新下载，请移除该任务再添加链接。
- 服务器拒绝访问、付费权限、链接失效和磁盘写入问题可能需要人工处理。原网页有机会刷新临时地址，单独的过期直链可能需要替换。

### 下载看起来卡住了怎么办

先看任务当前显示的状态。**如果想保留进度，请先别移除任务，也别删除下载目录里的临时文件。**

| 看到的情况 | 可以怎么做 |
| --- | --- |
| 下载速度降到 0 | 默认连续约 30 秒收不到数据就尝试恢复。可以先等程序处理，其他任务仍会继续。网络恢复后，若该条已失败，在“未完成”里点“重新尝试”。 |
| 提示“正在从头重下（1 / 1）” | 服务器不能安全续传。这是本条任务唯一一次自动从头下载。若再次失败，先检查网络和原网页是否可访问。 |
| 进度到 100%，还在合并或检查 | 素材传输已结束。请等任务进入“已完成”再打开成品。合并失败时，先检查磁盘剩余空间和写入权限，再重试原任务以复用已下载的素材。 |
| 复制后没有提醒 | 切回稳下窗口，确认已开启剪贴板识别。相同链接在 30 秒内只提醒一次，也可直接粘贴到输入框。 |

若反复卡在同一位置，请在[报告问题](https://github.com/wanglaoshi-project/steady-video-downloader/issues/new/choose)时写明进度、停留时长、任务状态，以及其他任务能否继续。只需提供站点名，请勿公开私人网址或账号信息。

## 支持范围与隐私

| 链接类型 | 已验证的范围 |
| --- | --- |
| 商品素材 | 阿里巴巴国际站一件商品已下载 6 张主图和 4 张规格图。淘宝、天猫、1688 样本要求登录或验证，未验证直接下载成功。 |
| 抖音 Douyin | 支持作品链接、短链接和精选页。新版已在 Windows 验证播放源和实际画质选择，具体测试范围见验证记录。 |
| B 站（Bilibili）、YouTube | 公开样本已解析出标题、时长和可选画质。尚未验证完整下载。 |
| MP4 直链、网页内嵌视频 | 已从两个入口下载同一测试视频，文件校验值一致。 |
| HLS（M3U8）、MPEG-DASH | 用本地样本测试了画质选择、缺片检测和音视频合并。 |

支持普通 HTTP(S) 视频文件、可解析网页、未加密的 HLS 和 DASH 点播。网页解析使用 [yt-dlp](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md)。平台改版、地区、授权要求和媒体格式都会影响结果。站点清单不代表所有链接均已测试。仅下载本人拥有或获准保存的内容。暂不提供直播录制、加密流解密或登录凭据导入。

剪贴板识别可以随时关闭。程序在本机识别链接，点击下载或选画质后才请求对应网站。系统限制后台识别时，切回窗口或使用手动粘贴。Linux Wayland 环境可能只能读取最近一次复制的内容。

任务数据库包含原始链接和保存路径，请当作私密信息保管。Windows 保存在 `%LOCALAPPDATA%/Steady`，macOS 保存在 `~/Library/Application Support/Steady`，Linux 保存在 `$XDG_DATA_HOME/Steady` 或 `~/.local/share/Steady`。下载期间会在目标目录创建 `.steady-*` 临时目录。不要把数据库、临时目录、私人链接或访问参数贴到公开 Issue。

## 从源码运行

使用 Python 3.12。在项目目录创建并激活虚拟环境，再执行以下命令。开发时可使用 PATH 中的 FFmpeg、FFprobe、Deno，或用 `python tools/runtime.py` 准备指定版本。macOS 和 Linux 从源码构建 FFmpeg，需有 C 编译器和 make。

```sh
python -m pip install -r requirements-dev.txt
python tools/runtime.py
python main.py
```

## 验证和打包

[查看构建结果](https://github.com/wanglaoshi-project/steady-video-downloader/actions) · [查看实测记录](docs/verification.md)

```sh
python -m pytest tests -q
python main.py --startup-test
python main.py --self-test
python tools/build.py --prepared
```

测试在本地生成测试图和静音音轨，用回环 HTTP 服务模拟中断、分片丢失和不支持续传的响应。自测不会访问真实剪贴板。设置 `STEADY_TEST_STALL=30` 可按正式的 30 秒超时复现批量卡顿用例。运行 `python tools/build.py` 可包含组件准备步骤。构建产物及 SHA-256 校验文件位于 `dist/`。

## 开源许可

本项目独立开发，使用 [GPL-3.0-or-later](LICENSE)。各第三方组件的许可、源码和构建资料见 [第三方组件说明](THIRD_PARTY.md)。

如果稳下帮你省下了从头再下的时间，欢迎在页面右上角点个 **Star**。遇到反复卡住的链接，也欢迎[反馈问题](https://github.com/wanglaoshi-project/steady-video-downloader/issues/new/choose)。
