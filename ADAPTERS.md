# 国区账号和实验性视频适配器

当前完成离线代码和模拟验证。没有实测国行 CB1、个人账号认证、设备唤醒、传输路径、费用或 HA 展示。不要把这份代码直接部署为常驻服务。

## 两条独立入口

| 入口 | 用途 | 尚缺的证据 |
| --- | --- | --- |
| [MainlandAccount](cn_account.py) | 对接 [pyEzvizApiCN 固定版本](https://github.com/liuzexier/pyEzvizApiCN/tree/717a768185ccbb92f09eacf3f9273352696d8a91) 的个人账号登录和短信挑战 | 国区实际返回、验证码送达和设备支持 |
| [Bridge](p2p_source.py) | 通过本地子进程使用 [go2rtc 分支](https://github.com/pedropaulovc/go2rtc/tree/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz) 的 Dial 和 ReadFrame | 该分支自带登录能否被国区接受，国行 CB1 能否独立起流 |

Go 分支的 [Dial](https://github.com/pedropaulovc/go2rtc/blob/1c84d99212769dec3e43c3ebe7f2ecad2d02fc32/pkg/ezviz/client.go) 自行登录，没有公开的 Python 登录会话入口。两条路径不串联，不在失败后自动切换。Go 仅把初始服务设为中国区，之后的服务选择由上游处理。若需要短信验证，Go 路径会失败，Python 端验证成功也不能解决 Go 端的挑战。未实现跨库会话共享。上游可能使用中继，取到图像也无法单独证明直连。

## 离线验证

使用 Python 3.12 和 Go 1.26。运行以下命令不会启动直播或接触个人账号。

```sh
python3 -B -m unittest
(cd bridge && GO111MODULE=off GOPROXY=off go test)
```

可选安装带 libx264、libx265 的 PyAV（已用 19.1.0 验证）。缺少 PyAV 时两个合成视频测试会跳过。测试用 64×64 的亮度渐变画面检查实际解码输出。登录和流建立仍使用替身。

## 编译可选的 Linux 取流程序

默认编译只包含拒绝连接的 [offline.go](bridge/offline.go)。下面的命令仅编译含有真实网络能力的二进制，需预先准备上述分支检出目录和 Go 模块缓存。用环境变量 GO2RTC_DIR 指定该目录的绝对路径。请勿将二进制文件提交到仓库。

```sh
set -eu
project=$(pwd)
cd "$GO2RTC_DIR"
test "$(git rev-parse HEAD)" = 1c84d99212769dec3e43c3ebe7f2ecad2d02fc32
GOWORK=off GOPROXY=off CGO_ENABLED=0 GOOS=linux GOARCH=amd64 \
  go build -mod=readonly -trimpath -tags ezviz_live -o "$project/cb1-bridge" \
  "$project/bridge/main.go" "$project/bridge/live.go"
```

## 接入约定

- 账号检查需要单独安装上述国区 Python 库。仅在明确授权的账号操作中使用 MainlandAccount 上下文管理器。在工作线程调用 begin() 一次，若返回 CODE，等待用户输入再调用 verify() 一次。SDK 可能在登录时发短信，CODE 不保证送达。close() 关闭本地客户端，不撤销云端登录。禁止打印 SDK 异常或开启请求调试日志。
- 一个摄像机共用一个 Bridge 工厂和一个 Playback 实例。Bridge 默认禁用，只有显式设置 enable_live、传入可信的本地程序路径、提供返回账号密码与目标设备序列号的内存回调才可取流。不得把账号写入配置示例、命令行、环境变量或仓库。
- 取流使用通道 1 主码流。子进程从标准输入读取单次请求，内部调用上游 Dial 一次。该调用包含登录和协议交互，一次点击不等于一个网络包。父进程仅从标准输出读取有长度限制的视频单元，跳过音频，PyAV 解码成功后才通知 Playback。display 回调需快速返回。没有 HA 实体、网页播放器或转码服务。
- 关闭时先停止向页面交付帧并关闭输入管道，子进程收到 EOF 后尝试关闭客户端。父进程给予约一秒退出时间，超时终止子进程。页面退出后等待 Bridge.wait_closed()，回收期间拒绝新尝试。进程退出无法证明设备已休眠。解码在事件循环同步执行，实际低功耗主机的响应和负载待评估。
- 不要将入口绑定到 HA 自动轮询或缩略图刷新。优先解决国区登录兼容、短信交互与电池唤醒证据，再考虑真机验证。不上传账号、设备标识、原始日志、画面或构建产物。
