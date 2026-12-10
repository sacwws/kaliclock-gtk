# KaliClock 桌面时钟

> 可拖动、可缩放、可调透明度的 Linux 桌面时钟 + 系统监控，基于 GTK3。

KaliClock 把**时间、农历、天气、世界时钟、CPU / 内存监控**收进一块贴桌面的小面板：
无边框、不占任务栏、随手拖到角落，半透明地待在背景里，需要时一瞥即可。
天气城市、大小、透明度、位置都能随时调整并自动记住。

项目地址：<https://github.com/sacwws/kaliclock-gtk>

![KaliClock 截图](screenshot.png)

## 功能

- **时钟与日期**：大号时:分:秒，下方显示年月日、星期和第几周（ISO 周）
- **农历月历**：公历月历，每格附农历日；初一显示月份，另有二十四节气、传统节日（春节、元宵、中秋等）
  标注，今天高亮，星期从周一开始，左侧带周数
- **天气**：当前天气（矢量图标 + 天气描述 + 温度 / 体感 / 湿度）和今天 / 明天 / 后天预报；
  图标按天气代码切换晴、多云、阴、雨、雪、雷、雾、霾等
- **世界时钟**：默认显示北京、东京、伦敦、纽约四地时间，跨日时自动标注 +1 / −1
- **系统监控**：每核 CPU 占用和 60 秒滚动曲线、平均 CPU 占用、内存百分比与已用 / 总量
- **桌面友好**：无边框、左键拖动、右下角握把缩放、整窗透明度、置顶、固定位置防误碰、不占任务栏
- **自动记忆**：位置、大小、透明度、置顶、固定状态、天气城市都会保存，重启后恢复
- **单实例**：重复启动只会唤出已有窗口，不会开出第二个

## 系统要求

- Linux 桌面环境（已在 **Kali Linux / XFCE** 上验证；X11 桌面均可，其他桌面需手动启动）
- **Python 3.9+** 和 **GTK 3.24+**（PyGObject，Kali 默认已带）
- 第三方库：**cnlunar**（农历 / 节气 / 节日计算）
- 建议安装 **Noto Sans CJK 中文字体**，否则中文可能显示为方块
- 联网才能获取天气；离线时使用缓存，无缓存则显示“天气获取失败”

## 安装

```bash
# 1. 安装农历依赖（Kali / Debian 需要 --break-system-packages）
sudo pip3 install --break-system-packages cnlunar

# 2. 安装程序、应用菜单项、开机自启项
install -Dm755 kaliclock.py ~/.local/bin/kaliclock
install -Dm644 kaliclock.desktop ~/.local/share/applications/kaliclock.desktop
install -Dm644 kaliclock-autostart.desktop ~/.config/autostart/kaliclock.desktop
```

启动方式：

- 终端执行 `~/.local/bin/kaliclock`
- 或在应用菜单里打开 **桌面时钟 / KaliClock**
- 装好自启项后，下次登录会自动启动

> 两个 `.desktop` 文件都带 `OnlyShowIn=XFCE;`，只在 XFCE 生效。其他桌面可删掉这一行，或直接运行命令。

## 使用

| 操作 | 效果 |
|---|---|
| 左键拖动 | 移动窗口 |
| 拖动右下角斜线 | 自由调整大小，字体、月历、系统监控跟着缩放 |
| 右键 → 大小 | 小 480×650 / 中 560×720 / 大 620×800 / 特大 680×860 |
| 右键 → 透明度 | 100% / 90% / 80% / 70% / 60% / 50% |
| Ctrl + 滚轮 | 以 5% 为步长微调透明度 |
| 右键 → 天气城市… | 输入城市名（中文或英文，例如杭州 / Shanghai），保存后立即刷新 |
| 右键 → 刷新天气 | 手动重新获取天气 |
| 右键 → 固定位置 | 锁定拖动和缩放，防止误碰；再点一次解锁 |
| 右键 → 总在最前 | 切换窗口置顶 |
| 右键 → 退出 | 关闭程序 |

透明度作用于整个窗口（背景和文字一起变淡），最低可到 35%。

## 配置与数据

| 内容 | 位置 / 说明 |
|---|---|
| 窗口状态 | `~/.config/kaliclock.json`（位置、大小、透明度、置顶、固定、城市） |
| 天气缓存 | `~/.cache/kaliclock/weather.json`（按城市区分，有效期 25 分钟） |
| 天气自动刷新 | 启动时一次，之后每 30 分钟一次，也可右键手动刷新 |
| 世界时钟城市 | 修改源码 `world_text()` 里的 `cities` |
| 默认 / 最小尺寸 | 源码常量 `DEFAULT_W, DEFAULT_H`（560×720）、`MIN_W, MIN_H`（480×650） |
| 恢复默认 | 删除 `~/.config/kaliclock.json` 后重启 |

## 卸载

```bash
rm -f ~/.local/bin/kaliclock
rm -f ~/.local/share/applications/kaliclock.desktop
rm -f ~/.config/autostart/kaliclock.desktop
rm -rf ~/.config/kaliclock.json ~/.cache/kaliclock
sudo pip3 uninstall cnlunar   # 如果不再需要
```

## 常见问题

- **天气显示“获取失败”**：需要能访问 `wttr.in`；检查网络和代理，或右键手动刷新。
- **中文显示为方块**：安装中文字体（如 `fonts-noto-cjk`）。
- **任务栏里找不到窗口**：这是无边框挂件，本来就不进任务栏；用应用菜单或重新运行命令唤出。
- **窗口跑到画面外**：窗口位置会按主显示器工作区自动校正，可删除状态文件恢复默认位置。
- **想让窗口一直可见**：右键勾选“总在最前”。
- **重复启动没有新窗口**：设计如此，只保留一个实例。

## 数据与隐私

- 仅向 `wttr.in` 请求天气数据，无需账号、无遥测；
- 所有配置和缓存只保存在本机上述路径；
- 程序不写入任何其他位置。

## English

**KaliClock** is a compact desktop clock and system monitor for Linux (XFCE/X11), built with GTK3.

A borderless, always-at-the-corner panel showing the time, a Chinese lunar calendar, current weather,
world clocks, and per-core CPU / memory usage.

### Features

- Large clock with date and ISO week number
- Chinese lunar calendar: lunar days, solar terms, traditional festivals, week numbers
- Weather from [wttr.in](https://wttr.in): current conditions plus a 3-day forecast, with hand-drawn vector icons
- World clocks: Beijing, Tokyo, London, New York
- Per-core CPU usage with 60-second sparklines, average CPU, memory usage
- Frameless drag & drop, resize grip, whole-window opacity, always-on-top, position lock
- Remembers position, size, opacity, and weather city across restarts
- Single instance

### Requirements

- Linux desktop (tested on Kali Linux / XFCE), Python 3.9+, GTK 3.24+
- `cnlunar` (pip), Noto CJK fonts recommended, network access for weather

### Install

```bash
sudo pip3 install --break-system-packages cnlunar

install -Dm755 kaliclock.py ~/.local/bin/kaliclock
install -Dm644 kaliclock.desktop ~/.local/share/applications/kaliclock.desktop
install -Dm644 kaliclock-autostart.desktop ~/.config/autostart/kaliclock.desktop
```

Run `~/.local/bin/kaliclock`, or launch "KaliClock" from the application menu.

### Usage

- Drag with the left mouse button to move; drag the bottom-right corner to resize
- Right-click for size, opacity, weather city, refresh, position lock, always-on-top, quit
- `Ctrl` + mouse wheel adjusts opacity in 5% steps

### Configuration

State is stored in `~/.config/kaliclock.json`, weather cache in `~/.cache/kaliclock/weather.json`.
Weather refreshes at startup, every 30 minutes, and on manual refresh.
