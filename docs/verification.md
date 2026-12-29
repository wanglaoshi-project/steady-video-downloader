# 稳下验证记录

本记录区分“能识别网页”“已下载且检查文件”和“实际操作过桌面程序”。某个链接通过测试，只能说明该样本在测试时可用。

## v0.1.0-rc.5 抖音播放源和实际清晰度

**单条作品实测**。旧版保存了 1280×720 的分享版，时长 81.83 秒，含移动角标和抖音片尾。新版从相同作品的普通播放器读取 MP4 头信息。作品页面标注 2560×1440，请求 1080p 和 1440p 返回的两个文件大小相同，视频轨都为 1920×1080。新版预览列出 1080p 和 720p，默认选择 1080p。该样片的 1080p 播放版为 30 帧/秒，原分享版平均约 58.9 帧/秒。默认排序优先考虑分辨率。

**画面和声音的来源**。本次验证单独读取播放版的画面轨，用已有本地样片的音轨对齐，保留正片，未从线上另取配乐。逐包核对 2366 个视频数据包和 3398 个本地音频数据包，成品时长 78.88 秒，全程解码通过。没有对画面进行裁剪、修补、插帧或放大。没有取得作者上传文件用于比对。

**如何检查角标**。从旧样片提取抖音角标，对照检查新文件全部 2366 帧的左上角和右下角。单帧模板标出的两帧都在第 17 秒，放大确认匹配到的是衣袖和手。改用多帧中位数模板后，同一阈值下，旧样片左上角匹配 300 帧、右下角匹配 4426 帧，新样片两处均为 0 帧。另在第 2、17、33、48、64 和 78.73 秒查看完整画面，未见抖音角标或分享片尾。这是对本条样片的离线检查，应用不会对每个下载任务逐帧扫描。

**升级后恢复旧任务**。在隔离目录分别模拟旧版已生成最终文件、已保存单条轨道两种状态。解析同一条真实链接，用已取得的本地画面数据模拟传输。两次均选中 1080p，均未复用 720p 旧文件。再次恢复时能复用新缓存。原有下载文件的 SHA-256 保持不变。

**验证边界**。Windows 打包版实际打开这条链接的画质选择窗口。上述样片通过分轨验证生成，未使用桌面版一键下载完整线上音轨。使用合成素材测试从选源到保存的流程，包括错误清晰度、旧版成品缓存隔离、访问限制和跨站重定向。本地 128 项测试通过。真实作品及私人链接未上传。

**跨平台发布验证**。Windows x64、Linux x64、Apple 芯片 Mac 和 Intel Mac 各通过 128 项测试、应用启动检查和打包自测。[查看构建记录](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52531744385)。已核对[四个公开下载包](https://github.com/wanglaoshi-project/steady-video-downloader/releases/tag/v0.1.0-rc.5)的文件大小、SHA-256 校验文件和中英文首页的下载地址。

## v0.1.0-rc.4 商品素材

**公开商品页**。在本机打包的 Windows 完整版中，使用隔离队列测试一个公开的阿里巴巴国际站商品。解析得到 6 张主图、4 张规格图和 1 个视频地址。只选择图片下载，10 张均通过解码检查。部分地址以 JPG 结尾，实际返回 WebP，稳下按文件内容选择扩展名。没有下载该商品视频。该页初始内容没有提供详情图。

**网页导入**。用同一商品去掉脚本的 HTML 模拟剪贴板，在商品素材窗口预览并确认下载。6 张主图和 4 张规格图的 SHA-256 与直接粘贴网址下载的文件逐一匹配。淘宝、天猫和 1688 的 5 个测试链接返回登录或验证页面。没有在已登录的真实浏览器中验证这三个站点的网页导入效果。

**本地回归**。Windows 上 94 项测试通过。使用本地生成的图片和带静音音轨的短片验证四类素材。让详情图首次返回 HTML，确认其他 3 个素材成功，关闭再打开队列重试，只请求失败的详情图，并保留同名外部文件。另测了跨站跳转限制、无长度响应的体积上限、剪贴板导入前确认和混合链接队列。公开商品链接和素材都没有收入仓库。

**跨平台复测**。首次测试将 macOS 临时目录中的 `/private` 误认为是网页中的测试字段。修正后，测试逐项核对素材清单和每个条目保存的字段。[复测版本](https://github.com/wanglaoshi-project/steady-video-downloader/compare/v0.1.0-rc.4...c07b6b4)与发布标签之间只有该测试文件不同，应用代码相同。[查看四个平台的构建记录](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52275093994)。

**发布验证**。四个构建分别通过 94 项测试、启动检查和打包自测。[Windows 和 Linux](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52276498293) 及 [两种 Mac](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52277957563) 分两批发布。已核对四个公开文件的响应大小和 SHA-256 校验文件。Mac 和 Linux 的商品下载使用本地测试样本，未测试真实购物网站。

**公开 Windows 包**。从 [GitHub 预发布页](https://github.com/wanglaoshi-project/steady-video-downloader/releases/tag/v0.1.0-rc.4)完整下载 Windows 压缩包，核对 SHA-256 后解压。限制系统工具搜索路径，运行启动检查和内置自测，均通过。用公开版重新下载同一件商品的 10 张图片，逐一核对摘要，结果与本机打包版和模拟导入的文件一致。

## v0.1.0-rc.3 抖音下载修复

旧版未从精选页的 `modal_id` 参数定位作品。短链接虽然能跳转，但旧解析器依赖网页会话，导致部分公开作品无法下载。新版从公开分享页查找与链接编号一致的作品，按分享页提供的播放版本下载。访问受限、非视频、出站跳转、内容与编号不符时停止。不导入浏览器账号信息，不移除水印。

**Windows 完整包实测**。在隔离队列里使用旧版失败的一个精选页链接和两个短链接，三条都完成了下载。每个文件的字节数都与服务器给出的长度一致，均有 720p 视频和 AAC 音轨。用 FFmpeg 对三份文件的音轨、视频轨从头解码到结尾，均无报错。测试链接和文件未收录在仓库中。

**离线回归**。本地共 43 项测试通过，包括分享文字、短链跳转、精选页、作品匹配、下载权限、清晰度、错误信息脱敏和服务器用 HTTP 200 返回错误页时重新解析。真实抖音下载仅在 Windows 实测，清晰度和可用性取决于分享页。

**构建记录**。[Windows、Linux 和 Apple 芯片 Mac](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52121629080/attempts/1)在首轮通过测试和打包。Intel Mac 的取消测试首次运行时错过了取消时机，检查时文件已经下载完毕。测试随后改为等待临时文件写到指定位置并逐字节比对，避免依赖界面刷新频率。使用相同应用代码在 [macOS 26 Intel](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52123335502) 重测。未验证 Intel 版在较早 macOS 系统上的兼容性。

Intel Mac 重测通过 43 项测试、启动检查和打包自测。[发布流程](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52125350399)汇总四个完整包并验证 SHA-256。发布后已核对全部校验文件，并从公开链接完整下载 Windows 包重新计算摘要，结果一致。

## v0.1.0-rc.2 Windows 10 x64 实测

使用 Python 3.12 和项目指定版本的组件，测试日期为 2026 年 12 月 27 日。程序级测试使用回环 HTTP 服务和 FFmpeg 生成的测试图及静音轨，不需要用户账号。

在 `v0.1.0-rc.2` 上使用正式的 30 秒超时运行全部 27 项自动测试，全部通过。打包自测限制了程序可见的 PATH，仅用内置组件完成界面初始化、网页解析、文件下载和 DASH 音画合并。

| 场景 | 观察结果 |
| --- | --- |
| 一条视频在 70% 停住 | 添加 10 条任务，最多 3 条并行。让其中 1 条连接保持打开但不再发送字节。修订版实测 31.0 秒后收到从原位置开始的请求，此时其余 9 条都已完成。10 份成品均与源数据一致。 |
| 服务器忽略续传请求 | 已下载的部分没有与整份响应拼接。允许自动从头下载一次，第二次中断并重启后停在未完成状态。 |
| 慢速连接 | 每隔 10 秒发送一部分数据，传输总时长超过测试超时值。只发起一次请求，最终文件与源样本一致。 |
| 网址更新 | 第一个媒体地址返回 403，程序重新解析原网页，用网页提供的新地址完成下载。 |
| 内容变化和缺片 | 分片地址刷新后先核对已保存内容。清单顺序变化不混拼，持续缺片不报完成。 |
| 画质与合并 | 在自制多档 HLS 样本上验证 2160p、1080p 和 720p。DASH 音画合并失败后，重试使用已保存的两条轨道，没有再次请求素材。 |
| 文件保存 | 在含中文和空格的目录验证同名自动编号。无效目标路径会显示失败，不发起视频请求。磁盘写满的提示通过模拟错误检查，未实际写满磁盘。 |
| 桌面流程 | 验证从输入链接到队列完成、筛选和清理记录。剪贴板测试使用模拟数据，覆盖关闭识别、受限回退和重复提醒。 |

## 公开网络样本

| 类型 | 验证深度 |
| --- | --- |
| [WPT 静音 MP4](https://wpt.live/media/white.mp4) 和 [嵌入该视频的测试页](https://wpt.live/webvtt/rendering/cues-with-video/processing-model/2_cues_overlapping_completely_move_up.html) | 两个入口都已下载并完整解码。文件均为 13,713 字节，320 × 240，10 秒，无音轨，SHA-256 一致。 |
| [B 站科普视频](https://www.bilibili.com/video/BV1s54y1d76E/) | 仅解析。取得标题、时长和 1080p、720p、480p、360p 四档画质。 |
| [YouTube 公开课](https://www.youtube.com/watch?v=J7DzL2_Na80) | 仅解析。初次检查未通过，后续两次成功取得标题、时长和 480p、360p、240p、144p 四档画质。 |

测试没有把外部网站的视频打包进项目，也没有验证登录后、加密或受地区限制的内容。

## 桌面环境和发布包

第一轮候选包没有发布。Linux X11 实测发现缺少三个 XCB 图形库。补齐依赖后，从压缩包启动程序时又发现单实例锁没有显式传入等待时间。修订版 `v0.1.0-rc.2` 在 Windows、Linux 和两种架构的 macOS 上都要求通过实际启动流程、窗口事件循环和打包自测。Linux 另需解压并在 X11 虚拟显示器中查找可见的应用窗口。

| 系统 | 本次验证 |
| --- | --- |
| [Windows x64](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52089677329/job/161065258188) | 27 项测试、启动检查、打包自测通过。另在 Windows 10 上解压本地构建，验证无参数启动、窗口响应、关闭和释放单实例锁。 |
| [Linux x64](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52089677329/job/161065258124) | Ubuntu 24.04 上通过 27 项测试、启动检查和打包自测。确认压缩包包含三个 XCB 库，在 X11 虚拟桌面上找到了可见的“稳下 Steady · 视频下载”窗口。 |
| [Apple 芯片 Mac](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52089677329/job/161065257913) | macOS 15 的 Apple 芯片构建机原生通过 27 项测试、启动检查和打包自测。 |
| [Intel Mac](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52089677329/job/161065258182) | macOS 15 的 Intel 构建机原生通过 27 项测试、启动检查和打包自测。 |

[发布任务](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52089677329/job/161070894800)在上传前检查了四个压缩包的 SHA-256。发布后，从[公开下载页](https://github.com/wanglaoshi-project/steady-video-downloader/releases/tag/v0.1.0-rc.2)取得的四个校验文件与 GitHub 记录的摘要逐一吻合。另从公开链接完整下载 Windows 压缩包并独立计算 SHA-256，结果也一致。

Windows 本地构建的首次自动启动检查超过 40 秒，重试相同二进制后通过。随后验证正常启动，直接打开约用 12 秒，解压到含中文和空格的目录后约用 13 秒。两次都能正常响应和退出，隔离的测试队列为空。首次打开速度会受本机环境影响。

[跨程序剪贴板测试](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52089691310)在隔离的 Windows 和 Linux X11 虚拟桌面执行。独立进程写入含重复链接的分享文字，主窗口识别出两条不同链接。重复复制不再弹窗，关闭识别后仍可手动粘贴，重新开启后能识别新链接。测试使用模拟下载队列，未请求这些网址。

自动化测试没有覆盖 macOS 首次下载后的系统安全提示、macOS 剪贴板权限或 Linux Wayland 下的真实桌面操作。Windows 本地构建与 GitHub 构建使用同一版本的应用源码，压缩包内容会受构建环境影响，校验时请使用对应来源的校验文件。

## 复测

先按[源码说明](../README.md#从源码运行)准备组件。完整命令如下。

```sh
python -m pytest tests -q
python main.py --startup-test
python main.py --self-test
```

快速测试默认缩短故障等待时间。复现 30 秒卡顿，在 PowerShell 执行以下命令。

```powershell
$env:STEADY_TEST_STALL = "30"
python -m pytest tests/test_transfer.py::test_batch_recovers_seventy_percent -s -q
Remove-Item Env:STEADY_TEST_STALL
```

仓库维护者可以在 [Native clipboard checks](https://github.com/wanglaoshi-project/steady-video-downloader/actions/workflows/clipboard.yml) 中选择 **Run workflow** 复测跨程序剪贴板。该测试只在 GitHub 托管的临时环境里写入测试内容。
