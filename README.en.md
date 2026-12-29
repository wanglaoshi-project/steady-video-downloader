# Steady · Open-source video downloader

[简体中文](README.md) · **[Download Steady](#download-steady)** · [Test results](docs/verification.md) · [Report a problem](https://github.com/wanglaoshi-project/steady-video-downloader/issues/new/choose)

**One stalled video doesn’t stop your queue.** Paste a batch of links, pick a quality for each video, or let Steady choose the highest available. Each download saves its own progress and retries independently.

Steady handles Douyin share links and direct video URLs. It uses yt-dlp to find videos on other sites. You can also [save product photos and videos](#product-images-and-videos) from supported Taobao, Tmall, 1688 and Alibaba.com pages. The desktop interface is currently in Chinese. The steps below include the button labels you’ll see in the app.

> In a Windows test with 10 queued downloads, we stopped one connection at 70%. The other nine finished before the stalled download resumed about 31 seconds later. All ten files matched their sources byte for byte. [Test details in Chinese](docs/verification.md)

![Steady showing a batch of sample downloads, including one resuming at 70%](docs/queue.png)

## Download Steady

Download one archive and extract the entire folder. The [v0.1.0-rc.5 prerelease](https://github.com/wanglaoshi-project/steady-video-downloader/releases/tag/v0.1.0-rc.5) includes yt-dlp, FFmpeg, FFprobe and Deno. You don’t need to install Python or use the command line to set up these tools.

| Platform | Full package | Launch |
| --- | --- | --- |
| Windows x64 | [Download ZIP](https://github.com/wanglaoshi-project/steady-video-downloader/releases/download/v0.1.0-rc.5/Steady-windows-x64.zip) | Open `Steady.exe` and keep the adjacent `_internal` folder in place. |
| macOS, Apple silicon | [Download ZIP](https://github.com/wanglaoshi-project/steady-video-downloader/releases/download/v0.1.0-rc.5/Steady-macos-arm64.zip) | Open `Steady.app`. |
| macOS, Intel | [Download ZIP](https://github.com/wanglaoshi-project/steady-video-downloader/releases/download/v0.1.0-rc.5/Steady-macos-x64.zip) | Open `Steady.app`. Tested on macOS 26. |
| Linux x64 | [Download tar.gz](https://github.com/wanglaoshi-project/steady-video-downloader/releases/download/v0.1.0-rc.5/Steady-linux-x64.tar.gz) | Run `./Steady` from the extracted directory. Tested on Ubuntu 24.04. |

Each archive has a matching SHA-256 file on the release page. The prerelease lacks commercial code signing. The macOS app has no Apple Developer ID signature or notarization, so macOS may block it.

## Start a batch

1. Paste one or more links into **视频或商品链接**. Clipboard detection (**剪贴板识别**) is optional. If your desktop restricts access, switch back to Steady or paste manually.
2. Choose a destination with **更改**. Select **一键下载** for the highest available quality, or **选视频和画质** to choose individual videos and resolutions.
3. Find finished videos under **已完成**. If a task fails, open **未完成** and select **重新尝试** to retry. Removing an unfinished task also removes its partial files.

Steady runs up to three downloads at once by default. After about 30 seconds without new data, it tries to resume. If the server cannot safely resume a transfer, Steady can restart it from the beginning once. Closing and reopening the app preserves that limit.

## Product images and videos

Starting with `v0.1.0-rc.4`, paste Taobao, Tmall, 1688 or Alibaba.com product links. **一键下载** saves available assets in a folder per product. Use **商品素材** to select gallery images, description images, variant photos or product videos. Retry skips unchanged files already saved by the task.

![Product media dialog with a sample item number](docs/product.png)

If the site requires login or loads images dynamically, open a product you have permission to save in your browser. Scroll through the description, select all and copy the page content. Choose **商品素材 → 导入已复制的网页 → 读取已复制的网页**, review the counts and confirm. The clipboard may omit videos or unloaded images. Steady parses the copied HTML locally without running scripts or saving the page. Pending imports keep the selected asset URLs and labels in the local queue for recovery. Steady drops that list on completion.

## What works

| Source | Test coverage |
| --- | --- |
| Shopping sites | One Alibaba.com listing yielded six gallery and four variant images downloaded on Windows. Taobao, Tmall and 1688 samples required login or verification. Direct downloads from those samples remain unverified. |
| Douyin | Starting in rc.5, Steady checks the actual MP4 resolution and skips watermarked share links. On one clip, the old version saved a 720p copy with a moving Douyin logo and an extra outro. The new version found a 1080p stream. We checked the two logo positions across all 2,366 frames and found no Douyin logo. The outro was also absent. Playback streams may be transcoded. Steady leaves creator branding intact. |
| YouTube and Bilibili | Sample pages returned titles, durations and quality options. Full downloads from those sites remain unverified. |
| Direct MP4 and embedded video | Both routes produced identical files for a public test clip. |
| Unencrypted HLS and MPEG-DASH | Local fixtures cover quality selection, missing segments and merging separate audio and video tracks. |

Only download media you own or have permission to save. Site changes and access restrictions can affect availability. Steady does not import browser logins, decrypt protected streams or record live broadcasts.

Clipboard matching happens locally. Steady contacts a site only after you choose to inspect or download a link. The local queue stores source URLs and file paths. Keep private URLs, tokens and queue databases out of public issues.

## Development and license

See the [source setup](README.md#从源码运行) and [build instructions](README.md#验证和打包) in Chinese. Steady is licensed under [GPL-3.0-or-later](LICENSE). See [third-party components](THIRD_PARTY.md) for bundled software.
