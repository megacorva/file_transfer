# 文件直达 · File Direct

一个 Windows Python 桌面文件传输工具。电脑开启临时公网通道后，分享链接或二维码，其他设备使用浏览器即可上传、下载文件，无需安装客户端或连接同一 Wi-Fi。

## 运行

需要 Windows 和包含 Tkinter 的 **Python 3.10 或以上版本**。二维码库已随源码附带，不必手动安装 Python 依赖。

1. 下载并完整解压本项目，或克隆仓库。
2. 双击 `start_link_transfer.cmd`，也可以运行：

   ```powershell
   python link_transfer.py
   ```

3. 首次启动共享目录为空，点击 **选择目录**。
4. 点击 **开启通道**，等待显示公网网址和二维码。
5. 复制完整网址发给对方，或让手机扫码。

首次开启通道时，程序会从 Cloudflare 官方 GitHub 发布下载 `cloudflared` 并验证发布提供的 SHA-256。需要网络能够访问 GitHub 和 Cloudflare。

## 目录和设置

- 首次运行不会预选共享目录，也不会默认共享程序目录。
- 选择目录后立即保存；下次启动恢复上次选择的目录。
- 取消目录选择会保留原设置。
- 如果上次的目录已删除或暂时无法访问，程序会提示重新选择。
- 本机设置保存在程序旁的 `.file_transfer_settings.json`，只记录共享目录，不保存分享网址或访问口令。
- 程序文件夹需要可写。配置文件已加入 `.gitignore`，不要将自己的配置文件提交到仓库。
- 未选目录时，开启通道、添加文件和打开共享目录按钮不可用。

## 收发文件

点击 **添加待发送文件**，把文件复制到共享目录。对方刷新网页后即可下载；同名文件会自动改名。对方在网页上传的文件也保存到此目录。

**打开传输页面** 会在电脑浏览器打开当前公网网址。**关闭通道** 或退出程序会结束本次连接，清空网址和二维码。再次开启会生成新链接。默认有效时间为两小时，可在开启前选择。

## 范围与限制

- 网页单个上传文件上限为 **90 MB**，没有断点续传和文件夹传输。
- 电脑必须保持运行、联网且不休眠；接收者也需要能够访问生成的 Cloudflare 地址。
- 持有完整链接的人可以下载共享目录中的非隐藏普通文件并上传文件。请仅选择准备分享的目录。
- 文件经 Cloudflare 中转，浏览器到 Cloudflare 使用 HTTPS；不是端到端加密。
- Cloudflare Quick Tunnel 是临时测试服务，不保证稳定性，不适合直接作为生产存储服务。
- 未经实测的网络不能保证连接成功；运营商、代理或单位网络策略可能影响访问。

## 排错

- **429**：Cloudflare 创建临时隧道受限，程序分别等待 60、120 秒重试；不要连续重启。
- **no such host**：接口域名解析失败，尚未建立通道。检查网络或 DNS；`api.trycloudflare.com` 不是分享网址。
- **502 / 1033**：刚创建时可稍等再刷新；持续出错请查看运行日志。
- 启动失败会显示错误，并尽可能写入 `ui_startup_error.log`。
- CMD 启动器必须使用 CRLF 换行，仓库已通过 `.gitattributes` 指定。

启动检查（不建立公网通道）：

```powershell
start_link_transfer.cmd --check
```

命令行模式仍可使用：

```powershell
python link_transfer.py --cli --folder "D:\FilesToShare" --hours 2
```

## 测试

```powershell
python -m unittest discover -s tests -v
```

测试使用临时目录和模拟通道，不创建真实公网链接，不读取你的共享文件。UI 测试需要可用的 Tk 桌面环境。

## 源码与依赖

| 文件 | 作用 |
| --- | --- |
| `link_transfer.py` | HTTP 文件传输、Cloudflare 隧道及默认 UI 入口 |
| `link_transfer_ui.py` | Tkinter 桌面界面与目录设置 |
| `launch_transfer_ui.py` | 启动检查及错误报告 |
| `start_link_transfer.cmd` | 双击启动入口 |
| `start_transfer_ui.cmd` | Python 检测及 UI 启动器 |
| `_ui_lib/qrcode` | 随附的 qrcode 8.2 库 |

第三方代码遵守其原有许可，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。Cloudflare 服务需遵守其服务条款。

官方资料：[Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)、[qrcode](https://pypi.org/project/qrcode/)。
