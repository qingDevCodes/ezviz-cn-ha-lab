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

第一条命令使用内存 HTTP 替身，在设备查询阶段立即返回模拟错误，断言只出现一次查询。第二条只编译具备网络能力的程序，不运行。不得把生成的二进制或本地配置提交到仓库。

## 尚未验证的条件

- 上游需要从登录结果识别用户身份。如果真实国区会话格式不兼容，或 SDK 返回的账号服务域名不在允许范围内，流程会停止，不猜测身份、不改用其他账号或域名。
- 即使格式兼容，仍需确认服务端接受该客户端及其设备访问权限。离线测试未覆盖实际设备列表响应、休眠唤醒、媒体建链、解码首帧延迟及停止后的电池状态。
- 上游可能使用中继，出现画面也无法单独证明局域网直连。长期费用、HA 实体和前端展示尚未验证。请勿绑定自动轮询或缩略图刷新。
