# 萤石国行 CB1 × Home Assistant

研究如何用中国大陆萤石云视频个人账号，在 Linux 上按需查看电池摄像机。目标是无需 Windows 电脑常开、无需付费或限时试用。

**当前只提供离线分析工具和兼容性研究。尚未验证国行 CB1 的 P2P 直播，不能直接安装到 HA 或 HACS。**

## 公开证据能说明什么

| 方向 | 已有证据 | 仍需确认 |
| --- | --- | --- |
| [go2rtc P2P 提案](https://github.com/AlexxIT/go2rtc/issues/2289) | 作者报告在真实 NVR 上播放成功，并给出[分支实现](https://github.com/pedropaulovc/go2rtc/pull/2) | 大陆个人账号、独立 CB1 从休眠唤醒、关闭后释放 |
| [pyEzvizApiCN](https://github.com/liuzexier/pyEzvizApiCN) | 国内账号接入方向 | 能列出设备不能证明已经取得媒体流，也无法推断其他项目的播放接口兼容 |
| [LE-EZVIZ-VS](https://github.com/LethalEthan/LE-EZVIZ-VS) | 列出 CB1，走 VTM 流媒体路径 | [地区选项](https://github.com/LethalEthan/LE-EZVIZ-VS/blob/HEAD/main.go)缺少大陆适配证据。VTM 中继与 P2P 直连需分别记录 |
| [官方 P2P 产品](https://www.eziot.com/cn/s/streamP2p) | 介绍设备端和客户端 SDK | 尚未确认个人账号可在通用 Linux 免费使用。[开放平台价格](https://open.ys7.com/cn/s/price)中的试用不计入长期免费 |

应用能播放只能说明该客户端可用。区分局域网、云协商后直连和云中继时，需要播放器明确给出传输方式。没有证据时请标记为未知。

## 离线检查连续视频帧

使用 Python 3.10+，脚本仅从标准输入读取 JSON。无需登录。若手头已有获授权的本地视频片段，可在 Linux 下使用 FFmpeg 自带的 ffprobe 提取前约 5 秒的帧时间戳。只使用本地自包含文件，避免播放列表或远程地址。

```bash
ffprobe -v error -protocol_whitelist file -select_streams v:0 -read_intervals '%+5' \
  -show_frames -show_entries frame=media_type,best_effort_timestamp_time \
  -of json clip.mp4 | python3 check_frames.py
```

没有视频也可以用合成数据验证工具。

```bash
python3 -m unittest -v
python3 check_frames.py < examples/synthetic.json
```

退出码 0 表示至少 10 帧、跨度至少 2 秒、时间戳严格递增且相邻间隔不超过 1 秒。退出码 1 表示未达到上述经验阈值，低帧率视频也可能未通过。退出码 2 表示输入格式或时间戳无效。连续时间戳无法排除静帧重复编码、录像回放或高延迟，也不能证明 P2P 直连。

## 贡献兼容性信息

优先分享已有结果，无需为了报告重新唤醒电池设备。使用 [Issue 模板](.github/ISSUE_TEMPLATE/compatibility.md)，只提供汇总信息。请勿上传画面、原始日志、设备标识、网络地址、账号、验证码或密钥。

验收目标是独立 Linux 主机在官方桌面和手机预览均关闭时，由用户点击一次启动，HA 显示与现场同步的连续画面。关闭后停止取流，失败后等待下次手动操作。后台刷新和缩略图请求不得唤醒摄像机。

Unofficial research and offline frame timing checks for mainland Chinese EZVIZ cameras. No working CB1 live adapter yet.
