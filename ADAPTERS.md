# 国区登录与 go2rtc 单次取流

**进度为离线验证。** 国区 SDK 登录结果可以由 Python 交给基于 go2rtc 构建的本地子进程。模拟 HTTP 测试确认子进程先查询设备，没有重新登录。没有用真实账号或摄像机验证，尚不支持直接安装到 HA。

## 一次手动播放

1. 应用显式创建 [MainlandAccount](cn_account.py)，在工作线程调用一次 begin()。它依赖 [pyEzvizApiCN 固定版本](https://github.com/liuzexier/pyEzvizApiCN/tree/717a768185ccbb92f09eacf3f9273352696d8a91)，需要 Python 3.12。真实 SDK 可能发送短信。仅当状态为 CODE 时显示输入框，等待用户提交后调用一次 verify()。CODE 不保证短信已送达，重复挑战会终止本次操作。
2. 状态为 READY 后，调用方在同一事件循环内创建 [Bridge](p2p_source.py) 和 Playback。仅在用户点击时调用 manual_play()。Bridge 的参数依次为可信本地程序路径、已认证的账号对象、单台设备序列号及解码画面回调。enable_live 默认为 False。请勿使用旧版传递账号密码的程序或让外部请求指定可执行文件。
3. Python 通过子进程标准输入管道交付一次当前登录会话和目标设备标识。账号、密码、短信码和刷新凭据不交给 Go。请勿记录管道内容、SDK 请求、异常详情或会话。120 秒是本地交接窗口，从认证成功开始计算，与云端有效期无关。交付后状态为 USED，失败也不会自动重登。再次尝试需要新的明确授权与登录。
4. [Go 扩展](bridge/mainland.go.in) 仅向中国区指定 HTTPS 主机发起账号 API 请求，拒绝重定向。它复用[上游分支](https://github.com/pedropaulovc/go2rtc/tree/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz)的设备查询和取流流程。服务端仍需认可本次会话和设备权限。使用通道 1 主码流，忽略音频。仅在 PyAV 解码出画面后通知播放控制器。
5. 退出页面时调用 Playback.close()，再等待 Bridge.wait_closed()，最后关闭账号上下文。关闭输入管道后给子进程约一秒退出时间，超时终止。进程退出无法证明设备已休眠，关闭本地客户端也不代表云端会话已撤销。

## 离线测试

在仓库根目录运行。普通测试使用替身，缺少 PyAV 时会跳过两项合成画面测试。已验证 PyAV 19.1.0，需带 libx264 和 libx265。默认 Go 构建拒绝连接。

```sh
python3 -B -m unittest
(cd bridge && GO111MODULE=off GOPROXY=off go test)
```

对接真实 Go 分支的测试需要 Go 1.26、预先准备的模块缓存和上述提交的干净源码。GO2RTC_DIR 指向该 Git 检出目录。构建脚本检查提交和源文件摘要，通过 Go overlay 在临时目录拆分认证与连接阶段，不修改上游文件，也不下载依赖。

```sh
python3 bridge/build.py "$GO2RTC_DIR" --test
GOOS=linux GOARCH=amd64 python3 bridge/build.py "$GO2RTC_DIR" --out ./cb1-bridge
```

第一条命令使用内存 HTTP 替身，检查国区请求、目标设备匹配和字段转换。有效样本只允许进入播放授权请求，在内存中立即截断。无效样本只允许一次设备查询。第二条只编译具备网络能力的程序，不运行。不得把生成的二进制或本地配置提交到仓库。

## 国区设备列表

[国区 SDK 的字段映射](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/client.py#L338)和[查询参数](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/client.py#L941)是此次适配依据。[Go 端实现](bridge/resources.go.in)使用国区 /v3/devices/resources，范围为第一组 30 条，只请求 CONNECTION、P2P_V2 和 SECRET_KEY。此过滤组合是 SDK 完整过滤集合的子集，尚无真实云端响应证明该子集可用。

| SDK 响应 | 对应上游分区 | 处理规则 |
| --- | --- | --- |
| deviceInfos | deviceInfos | 严格匹配唯一的目标序列号 |
| p2pInfos | P2P | 读取目标对应的服务器列表 |
| secretKeyInfos | KMS | 由原有授权流程使用，不输出内容 |
| connectionInfos | CONNECTION | 识别上游网络地址与流端口，不能用单独的局域网地址代替 |

仅当国区分区名不存在时，才在同一份响应中读取对应的旧字段名。不会查询另一地区或换设备、自动翻页、重登或重试。若设备在首批之外则停止。分区内具体字段按固定版 go2rtc 的输入要求验证，未验证国行固件的实际数据结构。模拟样本通过只说明具备这些字段时可进入授权步骤。

## 尚未验证的条件

- 上游需要从登录结果识别用户身份。如果真实国区会话格式不兼容，或 SDK 返回的账号服务域名不在允许范围内，流程会停止，不猜测身份、不改用其他账号或域名。
- 即使格式兼容，仍需确认服务端接受该客户端及其设备访问权限。离线测试未覆盖实际设备列表响应、休眠唤醒、媒体建链、解码首帧延迟及停止后的电池状态。
- 上游可能使用中继，出现画面也无法单独证明局域网直连。长期费用、HA 实体和前端展示尚未验证。请勿绑定自动轮询或缩略图刷新。

## 分阶段诊断

在 wait_closed() 返回之后读取本次尝试的摘要。报告仅使用固定阶段、编解码名称、计数、耗时和停止状态。请勿直接保存标准错误流、请求内容或异常原文。新版本需要重新编译 Go 端以获得阶段标记。

```python
await factory.wait_closed()
summary = factory.diagnostics.report(player.state)
```

| result 或最后阶段 | 能确定的范围 |
| --- | --- |
| import / spawn / handoff | 本地依赖、进程启动或会话交接阶段 |
| request / offline_build / session_format | 收到启动请求、禁用网络的构建或会话格式检查 |
| device_lookup / stream_authorization | 查询设备或开始授权。旧版在此处结束时不能区分云端与本地失败 |
| lookup_request / lookup_transport / lookup_http / lookup_body | 请求构建、传输、HTTP 状态或响应读取异常 |
| lookup_denied / lookup_rejected | HTTP 或业务层拒绝，未尝试重登 |
| lookup_json / lookup_schema / lookup_target | 响应结构不符，或首批设备未唯一匹配 |
| lookup_p2p / lookup_auth_metadata / lookup_connection（旧版） | 对应设备分区缺失或数据格式与上游不兼容 |
| lookup_ready | 已转换目标设备的必要字段，未证明授权或媒体建链成功 |
| session_create / session_start | 正在创建或建立媒体连接 |
| waiting_video | 建流流程已返回，仍未看到受支持的视频单元 |
| video_read / invalid_video | Go 端已读到视频或发现格式异常，需结合 Python 计数判断传输情况 |
| partial_header / partial_unit / invalid_header / codec_changed | 进程间传输不完整、头部异常或编码改变 |
| decoder_init / parse_error / decode_error | 初始化、解析或解码明确抛错 |
| units_no_packet / packets_no_frame | 有输入但无解析包或无解码输出，可能在等待参数或关键帧，不能断言解码器异常 |
| display_error / frames_delivered | 已解出画面，显示回调抛错或正常返回 |
| no_bridge_evidence | 缺少可识别的阶段记录，无法归因 |

stages 表示曾经进入的阶段，并不保证该阶段已经完成。stop 为控制器停止原因，first_frame_timeout 只说明总首帧期限已到。units、packets、frames、displayed 依次统计完整视频单元、解析包、解码帧和正常返回的显示回调。elapsed_ms 截止到开始回收子进程。forced_stop 和 cleanup_failed 记录清理结果。不要用一次回调证明画面连续或内容实时。

## 电池设备的连接字段与唤醒

[国区客户端](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/client.py#L338)把 connectionInfos 映射到 CONNECTION。[SDK 端点解析](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/hcnetsdk.py#L174)分别读取 localIp、localStreamPort 和 netIp、netStreamPort。后两项允许缺失。只出现局域网字段不能证明可用 RTSP，也不能证明设备休眠。

[本项目解析器](bridge/connection/connection.go)支持按序列号索引的对象，另支持带唯一 deviceSerial 的列表作为兼容假设，后者尚无国行 CB1 样本证实。地址去空白后优先选择可用的 wanIp，否则检查同一记录的 netIp。仅接受符合此传输路径的非私有单播 IPv4，端口接受数字或十进制字符串。不得从其他摄像机借用字段。当前没有实现 IPv6 或局域网专用路径。

| 新诊断标记 | 含义 |
| --- | --- |
| connection_section_missing / connection_target_missing | 响应缺少连接分区，或分区内没有目标条目 |
| connection_shape / connection_ambiguous | 结构无法识别，或存在重复和标识冲突 |
| connection_local_only | 仅见局域网字段，没有外网地址字段 |
| connection_address_missing / connection_address_invalid | 地址字段缺失，或没有符合当前路径的地址 |
| connection_port_missing / connection_port_zero / connection_port_invalid | 旧版缺失或为空。新版仍拒绝显式零值、格式错误和越界值 |

[go2rtc 的传输实现](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/session.go#L1187)可能在尚无对端信息时使用预先取得的地址和端口。旧版遇到缺失端口就停止。新版仅在目标地址已验证且端口缺失时启用下述动态路径。诊断只报告遇到的首个问题，旧版 lookup_connection 无法事后区分这些情况。

### 休眠相关证据

- [读取低电量保活状态](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/client.py#L1836)只能说明存在状态查询。
- [延迟休眠](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/client.py#L4487)的文档只承诺请求额外清醒时间，未说明能唤醒休眠中的 CB1。
- [休眠开关](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/camera.py#L703)会修改设备设置。当前适配器未调用这些方法，也未添加轮询、常驻保活或自动唤醒。

只验证解析时可运行以下命令，使用内存合成样本，不加载账号或取流模块。

~~~sh
go test bridge/connection/connection.go bridge/connection/connection_test.go
~~~

### 可选的播放前查询

[参考集成的唤醒服务](https://github.com/tarasifua/ezviz_rtsp/blob/cffa01c5bc742dc01c35858b5e9b528c10b76364/custom_components/ezviz_rtsp/camera.py#L444)调用 get_detection_sensibility。[其配置流程](https://github.com/tarasifua/ezviz_rtsp/blob/cffa01c5bc742dc01c35858b5e9b528c10b76364/custom_components/ezviz_rtsp/config_flow.py#L163)在 RTSP 测试前使用该查询。[国区客户端](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/client.py#L4070)也提供这一读取操作。源码未证明查询能唤醒国行 CB1，云端也可能返回缓存。延迟休眠、定时唤醒和云端抓图不在本实现内。

[查询实现](bridge/wake.go.in)默认关闭。仅当用户选择此候选版时，使用下列命令离线检查和编译。编译不会运行摄像机。

~~~sh
python3 bridge/build.py "$GO2RTC_DIR" --registration-v3 --wake-query --test
python3 bridge/build.py "$GO2RTC_DIR" --registration-v3 --wake-query --out ./cb1-bridge-wake
~~~

实际运行此候选版可能唤醒设备并消耗电量。仅在用户手动播放、目标唯一匹配、动态端口路径且 v3 配置检查通过时，在创建会话前发出一次读取检测灵敏度的 POST 请求。沿用当前登录和目标，不写配置、不请求截图、不跟随重定向、不重登、不轮询。4 秒内未能确认查询成功即停止。读取结果只检查状态，丢弃配置值。

| 标记 | 判断范围 |
| --- | --- |
| wake_disabled / wake_query | 未启用 / 开始单次读取 |
| wake_query_ok | 读取成功，设备是否已醒未知 |
| wake_unreachable | SDK 将该业务结果归为设备离线或不可达，不能据此确认休眠 |
| wake_denied / wake_limited / wake_http | HTTP 拒绝、限流或其他非成功状态 |
| wake_timeout / wake_transport | 查询超时或传输失败 |
| wake_blocked / wake_schema / wake_rejected | 前置条件不符、响应结构异常或业务未成功 |

## 动态端口协商

适用于国区设备查询已匹配唯一目标，具备有效地址和必要的授权元数据，但 netStreamPort 缺失、为 JSON null 或空字符串的情况。固定端口有效时沿用原路径。显式零值、非法端口、地址不合格以及仅有局域网字段仍然停止。不会将 localStreamPort 用作外网端口，也不猜测、枚举或存储端口。

[固定分支的会话实现](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/session.go#L241)可以先联系服务端，再等待设备回连。[构建适配](bridge/dynamic.py)复用该流程，限制动态模式使用当前账号服务列表和目标设备地址。只接受同一目标的首个有效候选端口，若收到候选，回连必须匹配。未收到候选时允许来自目标地址的正常回连。地址匹配不能独立证明身份，仍依赖上游正常授权和会话处理。同一公网地址下有多台设备或 NAT 重映射时仍需验证。

| 诊断阶段 | 含义 |
| --- | --- |
| dynamic_required | 已识别端口缺失，允许继续授权，还未联系设备 |
| dynamic_wait | 进入原有的 10 秒协商等待 |
| dynamic_announced | 收到候选端口，尚未证明连接可用。接收证据在等待结束时统一汇总 |
| dynamic_peer | 已确认符合条件的回连，后续仍需实际媒体建链和解码 |
| dynamic_timeout | 未能在限时内确认对端，终止本次操作，不再使用静态端口回退 |

默认动态模式不增加查询，所有版本均不自动重连。上游一次会话内部可能发送多个协商报文。只有候选端口而没有回连时不会继续发起播放。此策略可能排除只能经中继播放的设备。可选查询仅在协商前执行，未添加保活任务或设备配置修改。

[上游会话顺序](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/session.go#L173)先进行 P2P 协商，确认回连后才请求播放。保留 10 秒协商和 15 秒媒体会话等待，外部首帧预算独立生效。默认 15 秒的 Python 首帧预算可能提前中止，使用候选版时应核对调用方预算。

| 观察标记 | 可确认的信息 |
| --- | --- |
| dynamic_sent / dynamic_send_partial / dynamic_send_failed | 本机完成全部、部分或零个初始 UDP 写入。全部失败立即停止。本机写入成功无法证明对端收到 |
| dynamic_no_accepted_rx / dynamic_filtered | 未收到来源符合规则的报文 / 有来源被过滤。两者可能同时出现 |
| dynamic_server_rx / dynamic_device_rx | 来源符合服务列表或目标地址规则，尚未确认报文有效 |
| dynamic_decode_failed / dynamic_read_failed | 协商报文解析失败 / UDP 接收异常。此时尚未解码视频 |
| dynamic_setup_reply / dynamic_setup_empty | 识别到服务端建立会话的响应 / 其中存在候选信息区缺失或为空的响应 |
| dynamic_endpoint_field / dynamic_no_candidate | 见到端点字段 / 已有服务端建立会话响应，但未接受候选 |
| dynamic_address_mismatch / dynamic_peer_mismatch | 候选地址与目标不符 / 来自目标地址的报文未满足端口条件 |
| dynamic_cancelled / dynamic_peer_invalid | 会话已关闭 / 回连通知后复核未通过 |
| dynamic_media_wait / dynamic_media_timeout | 确认对端后等待媒体会话 / 媒体会话未按时就绪 |

接收标记是一次等待期间的布尔汇总，输出顺序不代表报文顺序。不会记录地址、端口、原始报文、异常文本或设备标识。dynamic_timeout 本身不能区分休眠、网络丢包和协议差异。验收需在同一次用户授权的播放中观察 dynamic_peer、媒体会话与连续解码帧，不能只凭 wake_query_ok 判断成功。

### 服务端建立会话的响应

[上游属性解码](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/v3.go#L199)把长度为零的 0xFF 解释为结束标记。[原始会话处理](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/session.go#L645)只查看第一项 0xFF。旧摘要无法区分属性列表为空、缺少该字段或遇到结束标记。

[动态模式解析](bridge/setup.go.in)只处理已由上游解码且来源通过服务列表检查的会话响应。在结束标记前逐个检查非空容器，允许唯一的嵌套端点出现在后续容器，也兼容地址文本末尾单个空字符。这两种情况只经过合成验证。要求嵌套字段边界完整、目标 IPv4 地址一致、端口合法。拒绝重复端点和层级冲突。保留原有授权、会话与回连检查。没有新增请求、端口尝试、地址回退或重连。单独的顶层端点只做分类。

下表列出 dynamic_setup_ 前缀之后的标记。它们是整个等待期内的观察汇总，多条响应可能贡献不同标记。dynamic_no_candidate 表示整个等待阶段未接受候选。dynamic_setup_empty 只表明至少有一条响应没有非空候选信息区。

| 后缀 | 含义 |
| --- | --- |
| no_attrs / container_absent | 解码后没有属性 / 有属性但未见容器或结束标记 |
| terminator / end_only | 出现结束标记 / 只有结束标记 |
| other_attrs / multiple_fields | 没有非空容器时，存在其他顶层属性 / 此类属性多于一个 |
| data_field / session_field / stream_field / unknown_field | 其他属性属于数据、会话、流信息或未分类组。不读取它们作为连接目标 |
| multiple_containers / top_endpoint | 多个非空容器 / 顶层存在端点标签 |
| malformed / endpoint_absent | 内层长度或边界异常 / 有容器但未见端点 |
| endpoint_invalid / ambiguous | 地址或端口格式不合格 / 重复端点或层级冲突 |
| endpoint_cstring | 端点末尾带空字符，仍须通过格式和目标检查 |
| offline_hint / unavailable_hint / reject_hint | 疑似离线、设备暂不可用于 P2P 或服务端拒绝的提示 |

[上游列出的错误类别](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/PROTOCOL.md#L168)没有指定国区状态字段。仅当没有容器和顶层端点、仅有一个未分类的 2 或 4 字节属性且其大端值与已知类别完全匹配时，才产生提示。可能误判，不改变流程，不作为设备状态或授权结论。不会输出原始属性、数值、地址、端口、报文或异常内容。没有可用端点时仍等待正常回连，超时即停。

### 建立会话响应正文的 0x02 与后续候选

旧版 f816f81 把正文中的 0x02 标成 dynamic_session_client_id。这个解释超出了现有证据。[扩展头说明](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/PROTOCOL.md#L70)将播放请求扩展头的 0x02 定义为客户端标识。[初始建立请求](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/session.go#L344)把相同标识写在嵌套的 0x8C。[接收解码](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/v3.go#L362)从正文提取属性。不同位置的同号标签可能有不同语义。

新版用 dynamic_setup_body_tag 标示此标签。仅对单独出现的四字节正文属性做内存比对，允许末尾有一个结束标记。以下后缀使用 dynamic_body_ 前缀。

| 后缀 | 判断范围 |
| --- | --- |
| standalone / mixed / duplicate / wrong_width | 单独四字节、与其他属性共存、重复、单独但宽度不符。后三种不作数值解释 |
| matches_request / ambiguous_match | 按发送端字节序比较，与本次请求标识相等 / 同时与上游列出的状态值重合。相等不能证实用途 |
| zero / unclassified | 全零或未分类，不作成功判断 |
| offline_hint / unavailable_hint / reject_hint | 与上游列出的状态值相符，但国区字段语义未经确认，仅供诊断 |
| independent_reply / no_followup | 其他服务器另有回复 / 原等待期内未观察到任何曾返回单独四字节字段的服务器再发已解码控制消息 |
| same_server_repeat / same_server_control | 同一服务器再次返回该结构 / 后续收到其他控制消息。未比较两次回复的值 |
| same_server_candidate / candidate_after_match | 同一服务器随后给出通过原格式与目标检查的候选 / 此前还出现过与请求标识相等的字段 |
| device_callback | 此后观察到来自符合目标条件的回连请求，确认连接仍需 dynamic_peer |

这些标记只表示同一次尝试中的观察。没有证据表明响应正文可提供端口，或必须以此值补发请求。原有协商窗口内继续处理正常候选与回连，不把该字段用作地址、端口、授权凭据或重试依据。仅保留固定分类，不导出标识、数值、摘要、原始报文或服务器位置。旧日志无法还原比对结果。

### 仅含会话字段的回复与后续协商

旧标记 dynamic_setup_session_field 汇总了六个[上游属性标签](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/v3.go#L49)。旧摘要不能还原具体标签。新版[观察逻辑](bridge/followup.go.in)只分类已通过来源检查并解码的控制消息。下表后缀都使用 dynamic_session_ 前缀。

| 后缀 | 上游标签 | 解释边界 |
| --- | --- | --- |
| client_id（仅旧版） | AttrClientID | 旧名称仅供兼容，新版见上文 dynamic_setup_body_tag |
| key / info | AttrSessionKey / AttrSessionInfo | [上游建立会话请求](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/session.go#L332)使用这两个标签。响应方向的含义待核验 |
| device_alt / stream | AttrDeviceSessionAlt / AttrStreamSession | [播放请求](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/session.go#L414)中出现，不能当作端口 |
| device | AttrDeviceSession | 设备会话类别，未确定国区响应布局 |

only 表示单条建立会话响应仅含会话类字段，可带结束标记。mixed 表示同一响应还含其他属性。duplicate_tag 表示同一条消息内重复出现某类会话字段。empty_field 表示空字段。对正文 0x02、流会话和备用设备会话，仅用 four_byte_field 或 unexpected_width 表示非空字段是否符合上游发送方的四字节宽度。其余非空字段仅记为 opaque_present。除上述独立字段的分类比对外，不解读字段内容，不拼接多条回复。

[上游流程](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/session.go#L173)在初始协商后调用[播放请求及其转发](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/session.go#L261)。目前没有依据表明国区个人账号需要先补发播放请求来获取端口。动态模式继续等待正常回连，不主动补发，也不延长等待。

| 后缀 | 在仅含会话字段的回复之后观察到的事件 |
| --- | --- |
| same_server_repeat | 同一服务器再次返回仅含会话字段的回复，未比较字段值 |
| same_server_setup / same_server_candidate | 同一服务器又返回其他建立会话响应 / 其中有符合格式和目标要求的候选。实际选用仍看 dynamic_announced |
| same_server_relay / same_server_other | 同一服务器发来转发类或其他已解码控制消息。只观察类别 |
| different_server | 另一服务器独立回复，不能作为原服务器发出第二阶段响应的证据 |
| then_device_callback | 目标地址随后发来符合来源要求的回连请求。确认对端仍看 dynamic_peer |
| no_same_server_followup | 在原等待期内，未观察到此前仅回复会话字段的服务器再发已解码控制消息 |

按本次会话内配置列表的位置区分来源，不导出位置或地址。输出为固定标记集合，可能汇总多个服务器，先后关系不能证明因果。相同来源也可能只是重复报文。不会保存字段值、精确长度、标识、报文、网络地址、端口或其摘要。离线样例覆盖字段分类、重复回复、同源后续候选、不同来源隔离、回连和脱敏。真实设备是否另需协商仍待核验。

离线覆盖包括缺失端口进入模拟授权、候选与对端匹配、无回连超时、禁止向空端口发送。按上文运行解析样例和 build.py 的 --test 即可。未验证国行 CB1 的实际协商、唤醒和解码能力。使用新版需重新构建 Go 端并同步 Python 诊断模块。

## 国区直播授权的兼容范围

[国区 SDK 的相机票据方法](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/client.py#L5122)说明用途为云存储片段下载。[设备及服务器信息](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/client.py#L4695)也没有证明能提供直播授权。默认构建沿用[固定版 go2rtc 的授权请求](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/api.go#L235)，可以在构建时另选下文的注册候选。两种配置均不自动换路、跟随重定向、重新登录或重试。国区实际支持情况待确认。

[响应适配器](bridge/authorization.go.in)默认处理原有 P2P 配置请求。下文另列显式选择 v3 时的规则。兼容数字 0 和字符串 "0" 两种 resultCode 写法。响应若携带 meta.code，须同时为 200。只有 meta.code、授权字段缺失、重复字段或相互矛盾的状态一律停止。保留上游授权校验。此格式兼容仅经合成数据检查，没有证据表明真实服务一定返回数字 0。

| 最后阶段 | 可以判断的范围 |
| --- | --- |
| stream_authorization / auth_request | 进入授权流程 / 开始调用传输层，尚不能确认服务器收到请求 |
| auth_transport / auth_timeout | 请求传输失败或超时 |
| auth_redirect / auth_route | 重定向被拦截 / 旧版合并报告 HTTP 404 或 405 |
| auth_denied / auth_limited | HTTP 或业务码 401、403 / 429，不自动重试 |
| auth_service / auth_http | HTTP 5xx / 其他未接受的 HTTP 状态 |
| auth_body / auth_json | 读取失败、超过 1 MiB / 非预期 JSON |
| auth_schema / auth_meta_only | 状态结构不兼容或重复字段 / 只有通用成功状态，缺少上游要求的结果码 |
| auth_rejected / auth_payload | 其他非成功业务码 / 授权内容缺失或类型不兼容 |
| auth_response | 响应已交给上游继续解析，仍可能在上游格式和内容检查时失败 |
| auth_device_check / auth_server_check / auth_playback_check | 依次进入设备授权元数据、服务器列表、播放参数的本地检查 |
| session_create | 已离开授权阶段，开始创建会话。不能据此认定画面可用 |

用 build.py 的 --test 可对合成响应和内存替身运行离线检查。诊断只输出固定名称，禁止记录原始请求、响应正文、授权字段及异常文本。旧记录无法回填新阶段。必须将 Go 程序和 Python 诊断模块一起更新。

## v3 会话注册候选

**现状**　旧版 auth_route 只说明曾收到 HTTP 404 或 405。旧摘要无法区分这两种状态，也不能推断国区账号权限或具体机型是否支持直播。

在 tarasifua/ezviz_rtsp 2.4.0 随附的 Python 客户端中，[接口定义](https://github.com/tarasifua/ezviz_rtsp/blob/cffa01c5bc742dc01c35858b5e9b528c10b76364/custom_components/ezviz_rtsp/pyezvizapi/cloud/endpoints.py#L100)和[会话注册实现](https://github.com/tarasifua/ezviz_rtsp/blob/cffa01c5bc742dc01c35858b5e9b528c10b76364/custom_components/ezviz_rtsp/pyezvizapi/cloud/operations/settings.py#L1181)给出了 v3 注册请求。该项目使用此操作准备部分设备的 LAN/P2P 会话。未找到它能为大陆个人账号提供 go2rtc 全部直播配置的证据。国区 SDK 的设备信息查询和录像票据也不能证明具有此能力。

[本仓库适配器](bridge/route.go.in)仅在构建时显式选择 v3 才会改变授权请求。使用固定的国区 HTTPS 主机、POST 和表单方式提交当前会话，禁止把会话写进 URL。不会先调用旧路径，也不会在错误后更换路径或方法。该请求可能改变服务端的会话注册状态。默认构建仍沿用 go2rtc 原路径。

| 阶段 | 含义 |
| --- | --- |
| auth_original / auth_registration_v3 | 实际选用原路径或 v3 注册路径 |
| auth_not_found | HTTP 404，当前请求的资源未找到或服务端不公开 |
| auth_method_not_allowed | HTTP 405，服务端不接受当前请求方法 |
| auth_route_blocked | 本地请求不符合固定路由约束，停止发送 |
| auth_registration_ok | v3 通用状态成功，尚未确认直播授权 |
| auth_config_top / auth_config_nested | 顶层或单层 data 中的直播授权通过结构校验，尚未验证建链和首帧 |
| auth_registration_only | 顶层只有 meta 注册回执 |
| auth_registration_empty / auth_registration_shape | data 为空或类型不符合预期 |
| auth_registration_extra | 有其他字段，未识别出可用的授权结构 |
| auth_config_no_status | 单层 data 内有配置字段但缺少对应的 resultCode |
| auth_native_config | 同层 v3 配置通过格式检查，尚未证明可以播放 |
| auth_native_servers_only | 只有服务列表字段，缺少配置主体 |
| auth_native_fields / auth_native_format | 配置字段缺失、类型不符或数组格式不符 |
| auth_native_servers | 服务列表格式不符合上游要求 |
| auth_conflict | 状态冲突或授权层级不明确，停止处理 |
| auth_registration_schema | 缺少 v3 预期的通用状态，停止处理 |

[参考客户端的调用位置](https://github.com/tarasifua/ezviz_rtsp/blob/cffa01c5bc742dc01c35858b5e9b528c10b76364/custom_components/ezviz_rtsp/pyezvizapi/streaming/local/session.py#L2051)将注册作为 SDK 预览的准备步骤，没有将注册返回值传给 go2rtc。这里没有据此增加第二次云请求。

旧版在通用状态成功但顶层没有 resultCode 时即报告 auth_registration_only，历史结果无法判定是否含有嵌套配置。新版仅在外层为 meta 和 data 两项时尝试解析单层 data，要求内层明确返回 resultCode 为 0 并通过原有配置校验。该结构是兼容性假设，仅用合成数据验证。登录阶段是否要求验证码与直播授权分别判断。

### v3 原生状态候选

[国区客户端的通用成功判断](https://github.com/liuzexier/pyEzvizApiCN/blob/717a768185ccbb92f09eacf3f9273352696d8a91/pyezvizapi/client.py#L700)支持数字 meta.code 为 200。[参考注册操作](https://github.com/tarasifua/ezviz_rtsp/blob/cffa01c5bc742dc01c35858b5e9b528c10b76364/custom_components/ezviz_rtsp/pyezvizapi/cloud/operations/settings.py#L1181)使用通用成功检查。两处代码均不能证明具体型号能直播。

仅在显式选择 v3 且顶层没有 resultCode 时，适配器检查顶层数字 meta.code 为 200、同层 secret 结构和可选服务列表。缺少必要字段、下述兼容范围以外的未知顶层字段、重复键、跨层拼接或冲突状态均停止。存在 resultCode 时仍按原规则检查，不以通用成功覆盖拒绝。旧版 auth_config_no_status 无法区分只有服务列表、顶层完整配置和嵌套配置。

构建时仅在临时覆盖层中修改已核对摘要的上游解析器，直接读取原始状态，不补写 resultCode。模拟测试覆盖单次请求和上游解析器，未验证真实响应。后续验收应依次区分配置解析、会话建立和连续视频帧交付。仅记录固定诊断标记，不记录响应正文。

### v3 原生配置的扩展字段

旧版 6bf2314 最多接受一个额外顶层字段。新版保留无扩展和每层各一项的结构，并仅在原生 v3 分支中兼容以下组合。

- 顶层包含 meta、secret、serverInfos，另有一个或两个 JSON null 字段，逐一校验。
- secret 包含 data、version、saltIndex，另有且仅有一个 JSON 数字字段。数字字符串不接受。
- 所有扩展名都须为字母开头的 ASCII 标识符，长度不超过 64。保留字段名和常见状态、错误、权限类名称由 extensionRejection 排除。该判断基于名称和类型，不能推断未知字段的业务含义。
- 原有服务端状态、重复键、配置内容及服务列表检查继续执行。扩展字段不参与授权判断，不能替代缺失字段。顶层一项时保留 auth_native_extension_pair，顶层两项且 secret 一项时记录 auth_native_extension_2_1。随后出现 auth_native_config 表示配置结构通过检查，尚未确认建链或出帧。

诊断计数与字段类型分别报告，无法据此确定未知字段原名或语义。请配套使用同版本的桥接程序和 Python 诊断模块。仅用合成数据和内存 HTTP 替身调用上游解析器。真实响应可能仍因字段名、数量、格式或服务端状态停止。验收应继续检查建链及连续视频帧，不记录原始响应。

### 注册响应字段诊断

仅当 v3 返回 auth_registration_extra 时，配套的 Python 摘要增加 registration_branch 和 registration_fields。原有错误码和停止行为不变，未增加云请求。旧摘要无法追溯响应结构。

| registration_branch | 停止位置 |
| --- | --- |
| native_root | 顶层出现 secret 或 serverInfos，同时存在原生格式预期以外的字段 |
| native_meta | 原生格式的 meta 含未支持字段 |
| wrapper | 顶层不符合单层 data 包装要求 |
| inner | data 为对象，但未识别出受支持的配置或结果码 |

当分支为 native_root 时，registration_extra_counts 分别报告 root 和 secret 的额外字段数量。顶层排除 meta、secret 和 serverInfos，secret 内排除 data、version 和 saltIndex。计数发生在诊断名称合并之前，包含可显示但不在以上集合内的字段。0 至 64 直接显示，超过 64 统一显示 65+。secret 缺失或不是对象时显示 unknown。统计该层不代表已经校验通过。

registration_rejection 与实际顶层校验共用判断，按以下顺序返回首个拒绝原因。

| 标记 | 含义 |
| --- | --- |
| extra_count | 顶层额外字段超过两个 |
| missing_meta / missing_secret / missing_servers | 扩展结构缺少对应基础字段，缺少 meta 通常在更早的结构检查中已停止 |
| name_format | 名称不符合允许的字符、开头或长度规则 |
| name_reserved | 命中保留名称或状态类规则，不代表云端拒绝授权 |
| not_null | 顶层额外字段的值不是 JSON null |

只输出固定分类与受限计数。没有提供名称片段、命中词或字段值。旧版摘要缺少计数时不能还原，标记不完整或冲突时省略这两项。原有授权条件与停止行为保持不变。

registration_fields 每项仅含 scope、name、type。例如合成样例中 meta 下的 timestamp 类型为 number。允许的层级为 root、meta、data、data.meta、secret 和 data.secret。类型取 JSON 六类之一。字段仅使用固定协议名称，未知名称合并为 other，同层同名同类型去重。诊断词表比可接受的授权字段更宽，显示名称不意味着允许该响应通过。

Go 输出和 Python 摘要分别使用白名单。不会保存原始键名、字段值、数组元素、地址、标识符、响应正文或其哈希。分支不唯一或缺失时省略字段详情。不得根据 other 猜测授权结果。只用合成响应验证，识别实际分支需另行授权后再运行一次新版。

可用下列命令进行离线检查和单独编译。二者都不会启动真实播放，依赖准备同上。

~~~sh
python3 bridge/build.py "$GO2RTC_DIR" --registration-v3 --test
python3 bridge/build.py "$GO2RTC_DIR" --registration-v3 --out ./cb1-bridge-v3
~~~

请同时更新 Python 诊断模块。不要将账号、会话、响应正文、设备日志或本地构建产物提交到仓库。
