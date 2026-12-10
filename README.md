# KaliClock

可拖动、可缩放、可调透明度的 GTK 桌面时钟 + 系统监控：

- 大号时间、农历月历、北京天气、世界时钟
- 每核 CPU 占用（60 秒滚动曲线）+ 平均 CPU
- 内存占用（百分比 + 已用/总量）
- 天气图形图标：晴（太阳）、多云（太阳+云）、阴（云）、雨/雪/雷/雾/霾按天气代码切换
- 天气城市可以在右键菜单里改

![KaliClock 截图](screenshot.png)

## 操作

| 操作 | 效果 |
|---|---|
| 左键拖动 | 移动窗口 |
| 拖右下角斜线 | 调整大小，字体、月历、系统监控会跟着缩放 |
| 右键 → 大小 | 小 480×650 / 中 560×720 / 大 620×800 / 特大 680×860 |
| 右键 → 透明度 | 100% / 90% / 80% / 70% / 60% / 50% |
| Ctrl + 滚轮 | 快速调透明度 |
| 右键 → 天气城市… | 输入城市名（中文或英文，例如 杭州 / Shanghai） |
| 右键 → 固定位置 | 锁定拖动和手动缩放，防止误碰；再点一次解锁 |
| 右键 → 刷新天气 | 手动重新拉取天气 |
| 右键 → 总在最前 | 切换置顶 |
| 右键 → 退出 | 关闭 |

位置、大小、透明度、置顶状态、固定状态、天气城市都保存在 `~/.config/kaliclock.json`，重启后恢复。

## 安装

依赖 GTK3（Kali XFCE 默认已装）和 `cnlunar`：

```bash
sudo pip3 install --break-system-packages cnlunar

install -Dm755 kaliclock.py ~/.local/bin/kaliclock
install -Dm644 kaliclock.desktop ~/.local/share/applications/kaliclock.desktop
install -Dm644 kaliclock-autostart.desktop ~/.config/autostart/kaliclock.desktop
```

启动：

```bash
~/.local/bin/kaliclock
```

应用菜单里的“桌面时钟”也是它。重复启动只会激活已有窗口。

## 配置

- **天气城市**：右键 → 天气城市…，输入后自动保存并重新获取
- **世界时钟城市**：改 `world_text()` 里的 `cities`
- **默认 / 最小尺寸**：`DEFAULT_W, DEFAULT_H`（560×720）、`MIN_W, MIN_H`（480×650）
- **天气缓存**：`~/.cache/kaliclock/weather.json`（按城市区分）

## 说明

- 顶部小标题已去掉，天气和世界时钟并排；字体、图标、系统监控都放大了，默认 560×720。
- 原 CoreMon 的每核 CPU 曲线已经合并进这个窗口，独立 CoreMon 已停止并移除自启。
- 旧 Conky 版本文件还在 `../conky-clock/`，但已停用。
- 透明度作用于整个窗口（背景和文字一起变淡）。
- 天气来自 wttr.in，联网失败时用缓存；没有缓存会显示“天气获取失败”。
