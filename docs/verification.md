# 稳下首版验证记录

本记录区分“能识别网页”“已下载且检查文件”和“实际操作过桌面程序”。某个链接通过测试，只能说明该样本在测试时可用。

## Windows 10 x64 实测

使用 Python 3.12 和项目指定版本的组件，测试日期为 2026 年 12 月 27 日。程序级测试使用回环 HTTP 服务和 FFmpeg 生成的测试图及静音轨，不需要用户账号。

本机 26 项自动测试全部通过。另将 Windows x64 压缩包解压到包含中文与空格的目录，限制程序可见的 PATH，仅用内置组件完成界面初始化、网页解析、文件下载和 DASH 音画合并自测。

| 场景 | 观察结果 |
| --- | --- |
| 一条视频在 70% 停住 | 添加 10 条任务，最多 3 条并行。让其中 1 条连接保持打开但不再发送字节。约 30.9 秒后收到从原位置开始的请求，此时其余 9 条都已完成。10 份成品均与源数据一致。 |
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

[跨程序剪贴板测试](https://github.com/wanglaoshi-project/steady-video-downloader/actions/runs/52088858524)在隔离的 Windows 和 Linux X11 虚拟桌面执行。独立进程写入含重复链接的分享文字，主窗口识别出两条不同链接。重复复制不再弹窗，关闭识别后仍可手动粘贴，重新开启后能识别新链接。测试使用模拟下载队列，未请求这些网址。

自动化测试没有覆盖 macOS 首次下载后的系统安全提示、macOS 剪贴板权限或 Linux Wayland 下的真实桌面操作。Windows 本地构建与 GitHub 构建使用同一版本的应用源码，压缩包内容会受构建环境影响，校验时请使用对应来源的校验文件。

## 复测

先按[源码说明](../README.md#从源码运行)准备组件。完整命令如下。

```sh
python -m pytest tests -q
python main.py --self-test
```

快速测试默认缩短故障等待时间。复现 30 秒卡顿，在 PowerShell 执行以下命令。

```powershell
$env:STEADY_TEST_STALL = "30"
python -m pytest tests/test_transfer.py::test_batch_recovers_seventy_percent -s -q
Remove-Item Env:STEADY_TEST_STALL
```

仓库维护者可以在 [Native clipboard checks](https://github.com/wanglaoshi-project/steady-video-downloader/actions/workflows/clipboard.yml) 中选择 **Run workflow** 复测跨程序剪贴板。该测试只在 GitHub 托管的临时环境里写入测试内容。
