# 国行 CB1 的 VTM 云中继实验

**默认关闭。** 这是一个供开发者接入的独立播放源，尚未在国行 CB1、Linux 主机或 Home Assistant 上验证。它不依赖 Windows 客户端，也不要求 P2P 先拿到候选端口。它依赖互联网和萤石云中继。

## 官方公开资料复核（2026-12-28）

**现阶段只建议离线研究。** 没有查到本项目获准使用国内个人账号直播接口的依据，也没有查到可供国行 Wi‑Fi CB1 在 HA 上长期免费使用的已授权加密中继。以下判断基于公开文档，没有访问用户账号或设备。

- **账号使用范围。** [萤石服务协议](https://service.ezviz.com/policy?f=app&id=754&policy=1)第 5.3.1 条限制使用未经萤石开发、授权或认可的第三方软件和系统登录或使用服务。第 5.3.3、5.3.4 条还涉及逆向工程和衍生接入。个人拥有设备、能登录官方客户端或项目开源，都不能单独证明本项目获得了授权。
- **个人账号费用。** [萤石云视频服务协议](https://service.ezviz.com/policy?f=app&id=142&policy=1)第 2.6 条区分软件免费和具体服务的使用条件。前述总协议第 3.3、3.5、3.7 条分别涉及收费变更、客户端云服务和开发者服务。不能据此推断官方 App 看直播需要付费，也无法推导出第三方长期免费取流权益。
- **安全传输。** [萤石安全实践](https://www.ezviz.com/cn/trust-center/security/security-practices.html)说明其体系使用 AES 和 TLS。[EZOPEN 文档](https://open.ys7.com/help/1751)说明开发者可通过 SDK 播放加密流。两份资料均不足以确定个人账号 VTM 直播的受信端点、握手和证书校验方式。现有适配器的明文首包风险依然存在。
- **开发者方案。** [开放平台价格页](https://open.ys7.com/cn/s/price)列出自注册起默认 40 天免费试用，[直播接入指南](https://open.ys7.com/help/1749)检索摘要写 120 天。具体期限存在出入，两处均为试用。此处不推算个人账号到期日，也不建议为验证而注册或开通。
- **本地方案。** [HA 官方 EZVIZ 集成](https://www.home-assistant.io/integrations/ezviz/)使用 ezvizlife.com API 和摄像机局域网 RTSP。若具体型号和固件没有提供本地 RTSP，单独安装该集成无法补足直播能力。

后续先找萤石明确认可的第三方接入渠道、适用机型清单、非试用的免费规则及安全传输规范。全部具备后再评估代码适配。以下保留此前离线研究的技术细节。

## 个人账号与费用

[ezviz_rtsp 的云播放实现](https://github.com/tarasifua/ezviz_rtsp/blob/cffa01c5bc742dc01c35858b5e9b528c10b76364/custom_components/ezviz_rtsp/cloud_stream.py)展示了如何打开、读取和关闭 VTM 流。国区取票和中继查询依据 [pyEzvizApiCN 的 cloud_stream.py](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/cloud_stream.py)，两者的地区接口不能直接互换。

适配器使用个人账号的现有会话。代码没有开放平台密钥、购买、开通服务或领取试用的步骤。源码无法确认账号权益、流量限制、计费政策或电池机型是否允许中继。即使一次出画也无法证明长期免费。无法确认免费时请保持关闭。

**传输风险**　取票和中继查询使用校验证书的 HTTPS。[上游播放器](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/stream.py)的媒体连接使用普通 TCP，票据、设备标识和未加密画面可能被沿途读取。没有验证中继服务器身份的 TLS 保护。不要为适配器关闭设备加密。不要记录请求、播放地址、响应、原始异常或画面。

## 传输与费用复核（2026-12-28）

**暂不建议接入家庭 HA。** 本次只读本地缓存源码。结论限于下列版本的直播路径，无法据此判断官方 App 的传输方式、当前服务条款或某个账号的权益。

| 路径 | 源码证据 | 对接入的影响 |
| --- | --- | --- |
| 取票与查询 | [适配器](vtm_source.py)用 HTTPS 访问授权和查询服务，然后按返回的公网 IPv4 和端口新建连接 | HTTPS 保护止于查询服务。公网地址检查不能验证直播中继身份 |
| 直播首包 | [构造播放地址](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/stream.py#L552)时写入设备标识和票据。[首包构造](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/stream.py#L606)把完整地址放进消息，[封包](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/stream.py#L471)仅添加包头，[发送](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/stream.py#L242)直接写入套接字 | 当前适配器在收到第一帧之前就会通过普通 TCP 发出票据。此后拒绝加密帧、禁止重定向或缩短播放时间都无法保护首包 |
| 其他传输 | 对照 [ezviz_rtsp 直播连接](https://github.com/tarasifua/ezviz_rtsp/blob/cffa01c5bc742dc01c35858b5e9b528c10b76364/custom_components/ezviz_rtsp/pyezvizapi/streaming/cloud/protocol.py#L314)、[云录像回放](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/stream.py#L1598)与[对讲的 TLS 候选](https://github.com/tarasifua/ezviz_rtsp/blob/cffa01c5bc742dc01c35858b5e9b528c10b76364/custom_components/ezviz_rtsp/pyezvizapi/streaming/cloud/_tts.py#L43) | 回放或对讲有 TLS 实现，未找到能直接用于国区 VTM 直播的对应配置。不能借用其他业务端口或假设某个端口支持 TLS |
| 费用 | [请求参数](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/stream.py#L577)中的 `vip=0` 是客户端常量。该调用链没有提供可核验的免费期限、剩余额度或超额处理规则 | 个人账号能登录、App 能看、代码可免费获取或一次播放成功，均不足以证明第三方中继长期免费 |

### 继续适配所需的证据

1. 取得明确适用于国区个人账号直播的安全端点规范，包含服务名、端口来源和身份校验方法。实现时应在发送票据之前验证对端，校验失败立即终止，禁止回退普通 TCP。不能用关闭设备加密来解决传输问题。
2. 核实官方条款或书面说明是否覆盖国行 CB1、个人账号与第三方 HA 使用，区分实时预览、云存储、开放平台和会员试用。确认时长或流量限制、是否依赖已有付费权益、超额是否收费及到期处理。若仅限试用、需订阅或条件不明，保持关闭。
3. 在上述条件落实前，不用真机试播推断价格。现有两个开关只表达调用方意愿，不具备判定费用或安全传输的能力。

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