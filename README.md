# Heart Rate Tray

Windows 本地心率托盘工具：接收支持 BLE 标准 Heart Rate Service 的手环/心率带数据，在系统托盘图标里显示实时心率，并提供本地可视化页面。

## 功能

- 扫描并连接支持 BLE 标准 Heart Rate Service 的手环或心率带。
- 在 Windows 系统托盘图标中显示实时心率数字。
- 提供本地可视化页面，显示心率、连接状态、设备名称、设备地址和最近更新时间。
- 页面心脏动画会根据心率调速，并带有光晕、脉冲圆环、闪点和心电线效果。
- 单实例运行。
- 启动脚本会自动创建虚拟环境、安装依赖，并清理旧实例。

## 项目结构

```text
heart-rate-tray/
  main.py              # BLE 接收、托盘图标、HTTP 接口
  web/index.html       # 本地可视化页面
  start.cmd            # 推荐的 Windows 一键启动脚本
  stop-existing.ps1    # 启动前清理旧实例
  requirements.txt     # Python 依赖
```

## 安装与运行

```powershell
cd D:\WorkSpace\heart-rate-tray
.\start.cmd
```

启动后会自动打开本地页面：

```text
http://127.0.0.1:8765
```

托盘图标会显示当前心率数字，右键可打开页面或退出。

## 指定设备

如果附近有多个蓝牙设备，建议按名称或地址匹配：

```powershell
.\start.cmd --name "Mi Band"
.\start.cmd --address "AA:BB:CC:DD:EE:FF"
```

## 手环设置

很多手环默认不会持续广播标准心率数据，需要先在手环或配套 App 里开启“运动心率”“实时心率”“心率广播”或类似模式。若页面一直显示 waiting，通常是设备没有暴露标准 BLE Heart Rate Service，或 Windows 没有允许蓝牙访问。

## 注意

本项目依赖 Windows 蓝牙能力和设备是否暴露标准 BLE 心率服务。部分品牌手环只通过厂商私有协议上报心率，需要额外适配。
