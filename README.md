<!-- readme-skill:begin hero -->
# xhs-gif-downloader

从小红书公开笔记中提取 Live Photo 视频，并转换为可分享的 GIF 动图。

![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?style=flat&logo=python&logoColor=white)
<!-- readme-skill:end hero -->

<!-- readme-skill:begin overview -->
## 功能

- 从笔记页面内嵌数据中定位 Live Photo 视频，无需登录（仅限公开笔记）
- 输出 MP4、GIF 或两者，GIF 宽度、帧率、颜色数均可调
- 默认下载第一张，`--all` 可下载笔记内全部 Live Photo，文件名以 `_1`、`_2` 区分
- 下载优先使用 HTTPS，带超时与失败重试
- 自动查找 ffmpeg：PATH 中没有时回退到 `imageio-ffmpeg` 自带的二进制
<!-- readme-skill:end overview -->

<!-- readme-skill:begin workflow -->
## 工作流程

```mermaid
flowchart TD
    A[笔记分享链接] --> B[解析 __INITIAL_STATE__]
    B --> C[定位 Live Photo 视频]
    C --> D[HTTPS 优先下载]
    D --> E{--format}
    E -->|mp4 / both| F[保存 MP4]
    E -->|gif / both| G[ffmpeg 转换并保存 GIF]
```
<!-- readme-skill:end workflow -->

<!-- readme-skill:begin quick-start -->
## 快速开始

需要 Python 3.8+。GIF 转换依赖 ffmpeg，可以使用系统安装的版本，或安装 `imageio-ffmpeg` 让它自带二进制：

```bash
cd xhs-gif-downloader
python3 -m pip install .
python3 -m pip install imageio-ffmpeg   # 仅当系统没有 ffmpeg 时需要
```

安装后命令为 `xhs-gif-downloader`；也可以不安装，直接在项目根目录用 `python3 -m xhs_downloader` 运行。

从笔记的「分享 → 复制链接」取得带 `xsec_token` 的链接，然后执行：

```bash
xhs-gif-downloader "<分享链接>" -o xhs_6b02b820
```

默认同时生成 MP4 与 GIF，文件名默认取笔记 ID。实测输出：

```text
笔记 ID：6b02b820000000002a00dc49
获取笔记页面…
解析笔记数据…
找到视频：h264 编码，HD 画质
下载视频…
下载完成：585.1KB
已保存 MP4：xhs_6b02b820.mp4（585.1KB）
转换 GIF（宽 480px，15fps，128 色）…
已保存 GIF：xhs_6b02b820.gif（2.4MB）
```

如果系统提示找不到该命令，说明脚本目录不在 PATH 中，改用 `python3 -m xhs_downloader` 即可。
<!-- readme-skill:end quick-start -->

<!-- readme-skill:begin usage -->
## 用法

| 参数 | 说明 | 默认值 |
|---|---|---|
| `url` | 小红书笔记分享链接 | 必填 |
| `-o, --output` | 输出路径，扩展名可省略；目录不存在会自动创建 | 笔记 ID |
| `-f, --format` | 输出格式：`gif`、`mp4`、`both` | `both` |
| `--all` | 下载笔记内全部 Live Photo | 关闭 |
| `--width` | GIF 宽度（像素） | `480` |
| `--fps` | GIF 帧率 | `15` |
| `--colors` | GIF 调色板颜色数（2–256） | `128` |
| `--timeout` | 单次网络请求超时（秒） | `20` |
| `--keep-temp` | 保留临时视频文件 | 关闭 |
| `-v, --verbose` | 输出调试日志 | 关闭 |
| `-V, --version` | 显示版本号 | - |

常用组合：

```bash
# 只要 GIF，不保留 MP4
xhs-gif-downloader "<分享链接>" --format gif -o demo.gif

# 更小体积的 GIF
xhs-gif-downloader "<分享链接>" --format gif --width 240 --fps 8 --colors 64

# 只下载原视频
xhs-gif-downloader "<分享链接>" --format mp4 -o clip.mp4

# 下载笔记内全部 Live Photo，输出 合集_1、合集_2……
xhs-gif-downloader "<分享链接>" --all -o 合集
```
<!-- readme-skill:end usage -->

<!-- readme-skill:begin limitations -->
## 已知限制

- 仅支持公开笔记；私密内容或触发登录验证的页面拿不到页面内嵌数据。
- 非 Live Photo 笔记没有视频流，会提示未找到视频。
- 解析依赖小红书页面的数据结构，页面改版后可能需要适配。
- GIF 通常明显大于 MP4；分享场景可优先用 MP4，或降低宽度、帧率、颜色数。
<!-- readme-skill:end limitations -->
