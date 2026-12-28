# 国行 CB1 的 VTM 云中继实验

**默认关闭。** 这是一个供开发者接入的独立播放源，尚未在国行 CB1、Linux 主机或 Home Assistant 上验证。它不依赖 Windows 客户端，也不要求 P2P 先拿到候选端口。它依赖互联网和萤石云中继。

## 个人账号与费用

[ezviz_rtsp 的云播放实现](https://github.com/tarasifua/ezviz_rtsp/blob/cffa01c5bc742dc01c35858b5e9b528c10b76364/custom_components/ezviz_rtsp/cloud_stream.py)展示了如何打开、读取和关闭 VTM 流。国区取票和中继查询依据 [pyEzvizApiCN 的 cloud_stream.py](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/cloud_stream.py)，两者的地区接口不能直接互换。

适配器使用个人账号的现有会话。代码没有开放平台密钥、购买、开通服务或领取试用的步骤。源码无法确认账号权益、流量限制、计费政策或电池机型是否允许中继。即使一次出画也无法证明长期免费。无法确认免费时请保持关闭。

**传输风险**　取票和中继查询使用校验证书的 HTTPS。[上游播放器](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/stream.py)的媒体连接使用普通 TCP，票据、设备标识和未加密画面可能被沿途读取。没有验证中继服务器身份的 TLS 保护。不要为适配器关闭设备加密。不要记录请求、播放地址、响应、原始异常或画面。

## 接入约定

- [VtmBridge](vtm_source.py) 复用 [MainlandAccount](cn_account.py) 的 READY 会话和同次登录已获取的设备页。调用方提供 deviceInfos 和 resourceInfos（也接受 resources）。必须按指定序列号唯一匹配 CB1 和通道 1。型号缺失、目标不符或资源不唯一就停止。未实现额外的电池唤醒请求。
- 登录成功后的本地交接窗口为 120 秒，一次使用。仅接受国区签名会话和指定域下的授权服务。取一次 VTDU 票据，查询一次国区 relay，只连接返回的公网 IPv4 端点。任一步失败即停，不自动重新登录、不跟随跳转、不从 P2P 自动切换。
- [ManualPreview](ha_vtm.py) 供已有 HA 摄像机实体使用。接入方负责 HA 鉴权、绑定发起预览的用户与该次请求、获取设备页及管理会话。只有用户明确同意真实播放及普通 TCP 风险后，才能在手动操作中向 arm 传入 enable_live=True 和 allow_plain_tcp=True。15 秒内由同一用户的 handle_async_mjpeg_stream 调用并等待 preview.stream(request)，只消费一次。不要在缩略图、轮询或自动刷新中调用。组件本身不开监听端口，也不注册实体。
- 最多 45 秒，首帧等待 35 秒，断帧容忍 4 秒。只保留最近一帧，输出无声 MJPEG，最高 960×540、每秒 4 帧。退出时调用 preview.close()，等待流处理结束后由调用方关闭账号。过期未播放也需关闭账号。

## 失败边界与验收

| 阶段 | 检查内容 |
| --- | --- |
| vtm_target / vtm_session / vtm_auth_host | 目标匹配、国区会话和授权服务 |
| vtm_ticket / vtm_relay / vtm_endpoint | 取票、查询中继及返回地址校验 |
| vtm_connect / vtm_start / vtm_redirect | TCP 连接、播放应答或服务要求跳转 |
| vtm_wait_media / vtm_encrypted / vtm_rtp_unsupported / vtm_format | 是否收到媒体，以及格式是否受支持。当前只处理可选 IMKH 头的未加密 MPEG-PS 视频 |

在仓库根目录运行 `python -B -m unittest -v test_vtm`。完整模拟使用 Python 3.12、上面链接的国区 SDK 及其依赖、PyAV 19.1.0。检查测试结果中的跳过项。合成媒体测试用内存套接字模拟中继。MJPEG 测试模拟 HTTP 响应与 JPEG 编码。真实输出还需要 Pillow 和 aiohttp。

后续仅在确认费用、传输风险并获得单独授权后做一次按需验收。分别记录是否取得票据、是否收到媒体、是否连续解码、HA 前端画面是否更新、退出后连接是否释放。只保留阶段、数量和耗时。失败即停，禁止用另一台摄像机代测。