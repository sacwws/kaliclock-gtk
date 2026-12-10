#!/usr/bin/env python3
"""KaliClock - 可拖动 / 缩放 / 调透明度的 GTK 桌面时钟。

大号时间、农历月历、北京天气、世界时钟。
位置、大小、透明度、置顶状态保存在 ~/.config/kaliclock.json。
"""

import calendar
import datetime as dt
import json
import math
import os
import sys
import threading
import time
from collections import deque
from urllib.parse import quote
from zoneinfo import ZoneInfo

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, PangoCairo

import cnlunar

APP_ID = "com.kali.kaliclock"
STATE = os.path.expanduser("~/.config/kaliclock.json")
CACHE = os.path.expanduser("~/.cache/kaliclock/weather.json")

BASE_W, BASE_H = 520, 710
DEFAULT_W, DEFAULT_H = 560, 720
MIN_W, MIN_H = 480, 650

LUNAR_FEST = {
    (1, 1): "春节",
    (1, 15): "元宵",
    (2, 2): "龙抬头",
    (5, 5): "端午",
    (7, 7): "七夕",
    (7, 15): "中元",
    (8, 15): "中秋",
    (9, 9): "重阳",
    (10, 1): "寒衣",
    (12, 8): "腊八",
    (12, 23): "小年",
}

SOLAR_FEST = {
    (1, 1): "元旦",
    (3, 8): "妇女节",
    (5, 1): "劳动节",
    (6, 1): "儿童节",
    (10, 1): "国庆节",
    (12, 25): "圣诞节",
}

WCODE = {
    113: "晴", 116: "多云", 119: "阴", 122: "阴",
    143: "雾", 149: "霾", 176: "零星小雨", 179: "零星小雪",
    182: "雨夹雪", 185: "冻雾", 200: "雷暴", 227: "吹雪",
    230: "暴风雪", 248: "雾", 260: "冻雾", 263: "毛毛雨",
    266: "毛毛雨", 281: "冻雨", 284: "冻雨", 293: "小雨",
    296: "小雨", 299: "中雨", 302: "中雨", 305: "大雨",
    308: "大雨", 311: "冻雨", 314: "冻雨", 317: "雨夹雪",
    320: "雨夹雪", 323: "小雪", 326: "小雪", 329: "中雪",
    332: "中雪", 335: "大雪", 338: "大雪", 350: "冻雨",
    353: "小阵雨", 356: "阵雨", 359: "暴雨", 362: "小阵雪",
    365: "阵雪", 368: "中阵雪", 371: "大阵雪", 374: "冰雹",
    377: "冰雹", 386: "雷阵雨", 389: "雷阵雨", 392: "雷阵雪",
    395: "雷阵雪",
}


# ---------------------------------------------------------------- data
def month_label(a):
    name = a.lunarMonthCn.replace("大", "").replace("小", "")
    return name[:2]


def festival(a, day):
    if not a.isLunarLeapMonth and (a.lunarMonth, a.lunarDay) in LUNAR_FEST:
        return LUNAR_FEST[(a.lunarMonth, a.lunarDay)]
    if (day.month, day.day) in SOLAR_FEST:
        return SOLAR_FEST[(day.month, day.day)]
    nxt = cnlunar.Lunar(
        dt.datetime(day.year, day.month, day.day) + dt.timedelta(days=1)
    )
    if nxt.lunarMonth == 1 and nxt.lunarDay == 1:
        return "除夕"
    return None


def solar_terms(year):
    a = cnlunar.Lunar(dt.datetime(year, 6, 15))
    return {(m, d): name for name, (m, d) in a.thisYearSolarTermsDic.items()}


def build_month(year, month):
    terms = solar_terms(year)
    today = dt.date.today()
    weeks = []
    for week in calendar.Calendar(firstweekday=0).monthdatescalendar(year, month):
        wk = week[0].isocalendar()[1]
        cells = []
        for day in week:
            if day.month != month:
                cells.append(None)
                continue
            a = cnlunar.Lunar(dt.datetime(day.year, day.month, day.day))
            term = terms.get((day.month, day.day))
            fest = festival(a, day)
            if term:
                label, kind = term, "term"
            elif fest:
                label, kind = fest, "fest"
            elif a.lunarDay == 1:
                label, kind = month_label(a), "lunar"
            else:
                label, kind = a.lunarDayCn, "lunar"
            cells.append(
                {
                    "day": day.day,
                    "label": label,
                    "kind": kind,
                    "today": day == today,
                }
            )
        weeks.append({"week": wk, "cells": cells})
    return weeks


def today_markup():
    now = dt.datetime.now()
    a = cnlunar.Lunar(now)
    base = (
        f"农历 {month_label(a)}{a.lunarDayCn} · "
        f"{a.year8Char}{a.get_chineseYearZodiac()}年"
    )
    parts = [f'<span foreground="#7ee787">{GLib.markup_escape_text(base)}</span>']
    term = a.todaySolarTerms
    if term and term != "无":
        parts.append(
            f'<span foreground="#79c0ff">· {GLib.markup_escape_text(term)}</span>'
        )
    fest = festival(a, now.date())
    if fest:
        parts.append(
            f'<span foreground="#ff7b72">· {GLib.markup_escape_text(fest)}</span>'
        )
    if a.isLunarLeapMonth:
        parts.append('<span foreground="#8b949e">· 闰月</span>')
    return "  ".join(parts)


def world_text():
    cities = (
        ("北京", "Asia/Shanghai"),
        ("东京", "Asia/Tokyo"),
        ("伦敦", "Europe/London"),
        ("纽约", "America/New_York"),
    )
    now = dt.datetime.now().astimezone()
    local_date = now.date()
    items = []
    for name, zone in cities:
        t = now.astimezone(ZoneInfo(zone))
        delta = (t.date() - local_date).days
        suffix = f" {delta:+d}" if delta else ""
        items.append(f"{name} {t.strftime('%H:%M')}{suffix}")
    return "    ".join(items[:2]), "    ".join(items[2:])


def load_weather(city):
    cache = None
    try:
        with open(CACHE, encoding="utf-8") as fh:
            cache = json.load(fh)
    except (OSError, ValueError):
        pass

    if (
        cache
        and cache.get("city") == city
        and time.time() - cache.get("ts", 0) < 1500
    ):
        return cache.get("data")

    import urllib.request

    url = f"https://wttr.in/{quote(city)}?format=j1&lang=zh-cn"
    req = urllib.request.Request(url, headers={"User-Agent": "curl/8.0"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE, "w", encoding="utf-8") as fh:
            json.dump(
                {"city": city, "ts": time.time(), "data": data},
                fh,
                ensure_ascii=False,
            )
        return data
    except Exception:
        return cache.get("data") if cache and cache.get("city") == city else None


def wdesc(code, fallback=""):
    try:
        return WCODE.get(int(code), fallback)
    except (TypeError, ValueError):
        return fallback


def wkind(code):
    try:
        code = int(code)
    except (TypeError, ValueError):
        return "cloud"
    if code == 113:
        return "sun"
    if code == 116:
        return "partly"
    if code in (119, 122):
        return "cloud"
    if code in (143, 185, 248, 260):
        return "fog"
    if code == 149:
        return "haze"
    if code in (176, 263, 266, 281, 284, 293, 296, 353, 356):
        return "rain"
    if code in (299, 302, 305, 308, 311, 314, 359):
        return "heavy_rain"
    if code in (179, 227, 230, 323, 326, 329, 332, 335, 338, 362, 365, 368, 371):
        return "snow"
    if code in (182, 317, 320, 350, 374, 377):
        return "sleet"
    if code in (200, 386, 389, 392, 395):
        return "thunder"
    return "cloud"


def parse_weather(data):
    if not data:
        return None
    cur = data["current_condition"][0]
    cond = wdesc(cur["weatherCode"], cur["weatherDesc"][0]["value"])
    now = (
        f"{cond} {cur['temp_C']}°C · 体感 {cur['FeelsLikeC']}°C · "
        f"湿度 {cur['humidity']}%"
    )
    days = []
    labels = ("今天", "明天", "后天")
    for i, day in enumerate(data.get("weather", [])[:3]):
        code = day["hourly"][4]["weatherCode"]
        desc = wdesc(code, day["hourly"][4]["weatherDesc"][0]["value"])
        days.append(
            {
                "name": labels[i],
                "text": f"{desc}  {day['mintempC']} ~ {day['maxtempC']}°C",
                "kind": wkind(code),
            }
        )
    return {"now": now, "kind": wkind(cur["weatherCode"]), "days": days}


# ---------------------------------------------------------------- system
CPU_HISTORY = 60


def read_cpu():
    cores = []
    with open("/proc/stat", encoding="ascii") as fh:
        for line in fh:
            if not line.startswith("cpu"):
                continue
            parts = line.split()
            if parts[0] == "cpu":
                continue
            values = [int(v) for v in parts[1:]]
            values += [0] * (8 - len(values))
            idle = values[3] + values[4]
            cores.append((sum(values[:8]), idle))
    return cores


def read_mem():
    info = {}
    with open("/proc/meminfo", encoding="ascii") as fh:
        for line in fh:
            key, rest = line.split(":", 1)
            info[key] = int(rest.strip().split()[0])
    total = info["MemTotal"]
    avail = info.get(
        "MemAvailable",
        info.get("MemFree", 0) + info.get("Buffers", 0) + info.get("Cached", 0),
    )
    return max(0, total - avail), total


def _rr(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _load_color(value):
    if value >= 85:
        return (0.94, 0.27, 0.35, 1.0)
    if value >= 60:
        return (1.0, 0.71, 0.16, 1.0)
    return (0.18, 0.77, 0.71, 1.0)


class WeatherIcon(Gtk.DrawingArea):
    """32×32 设计稿缩放的天气图标。"""

    def __init__(self, size=24):
        super().__init__()
        self.kind = "cloud"
        self.set_size_request(size, size)
        self.connect("draw", self._draw)

    def set_kind(self, kind):
        kind = kind or "cloud"
        if kind != self.kind:
            self.kind = kind
            self.queue_draw()

    def _sun(self, cr, cx, cy, radius, rays=True):
        cr.set_source_rgba(1.0, 0.82, 0.40, 1.0)
        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.fill()
        if rays:
            cr.set_line_width(1.7)
            for i in range(8):
                angle = i * math.pi / 4
                cr.move_to(
                    cx + math.cos(angle) * (radius + 2.0),
                    cy + math.sin(angle) * (radius + 2.0),
                )
                cr.line_to(
                    cx + math.cos(angle) * (radius + 5.0),
                    cy + math.sin(angle) * (radius + 5.0),
                )
                cr.stroke()

    def _cloud(self, cr, x, y, w, h, color=(0.79, 0.82, 0.86, 1.0)):
        cr.set_source_rgba(*color)
        cr.arc(x + w * 0.30, y + h * 0.58, h * 0.30, 0, 2 * math.pi)
        cr.fill()
        cr.arc(x + w * 0.52, y + h * 0.38, h * 0.36, 0, 2 * math.pi)
        cr.fill()
        cr.arc(x + w * 0.73, y + h * 0.58, h * 0.27, 0, 2 * math.pi)
        cr.fill()
        _rr(cr, x + w * 0.12, y + h * 0.52, w * 0.76, h * 0.34, h * 0.17)
        cr.fill()

    def _rain(self, cr, n):
        cr.set_source_rgba(0.47, 0.75, 1.0, 1.0)
        cr.set_line_width(1.7)
        cr.set_line_cap(1)
        for i in range(n):
            x = 9 + i * 4.5
            y = 25 + (i % 2) * 2
            cr.move_to(x, y)
            cr.line_to(x - 1.5, y + 4)
            cr.stroke()

    def _snow(self, cr, n=3):
        cr.set_source_rgba(0.90, 0.94, 1.0, 1.0)
        cr.set_line_width(1.2)
        for i in range(n):
            x = 10 + i * 6
            y = 27
            for angle in (0, math.pi / 3, 2 * math.pi / 3):
                dx = math.cos(angle) * 2.2
                dy = math.sin(angle) * 2.2
                cr.move_to(x - dx, y - dy)
                cr.line_to(x + dx, y + dy)
            cr.stroke()

    def _bolt(self, cr):
        cr.set_source_rgba(1.0, 0.82, 0.40, 1.0)
        cr.move_to(18, 20)
        cr.line_to(13, 28)
        cr.line_to(16, 28)
        cr.line_to(14, 32)
        cr.line_to(21, 24)
        cr.line_to(17, 24)
        cr.close_path()
        cr.fill()

    def _fog(self, cr):
        cr.set_source_rgba(0.55, 0.58, 0.63, 1.0)
        cr.set_line_width(2)
        for y in (12, 18, 24):
            cr.move_to(6, y)
            cr.line_to(26, y)
            cr.stroke()

    def _haze(self, cr):
        cr.set_source_rgba(0.82, 0.65, 0.35, 0.95)
        cr.set_line_width(2)
        for i, y in enumerate((12, 18, 24)):
            cr.move_to(6 + (i % 2) * 3, y)
            cr.line_to(26 - (i % 2) * 3, y)
            cr.stroke()

    def _draw(self, widget, cr):
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        if w < 4 or h < 4:
            return False
        scale = min(w, h) / 32.0
        cr.save()
        cr.translate((w - 32 * scale) / 2, (h - 32 * scale) / 2)
        cr.scale(scale, scale)

        kind = self.kind
        if kind == "sun":
            self._sun(cr, 16, 16, 7)
        elif kind == "partly":
            self._sun(cr, 10, 10, 4.2)
            self._cloud(cr, 4, 11, 25, 14)
        elif kind == "rain":
            self._cloud(cr, 3, 7, 26, 13)
            self._rain(cr, 3)
        elif kind == "heavy_rain":
            self._cloud(cr, 3, 7, 26, 13)
            self._rain(cr, 5)
        elif kind == "snow":
            self._cloud(cr, 3, 7, 26, 13)
            self._snow(cr)
        elif kind == "sleet":
            self._cloud(cr, 3, 7, 26, 13)
            self._rain(cr, 2)
            self._snow(cr, 1)
        elif kind == "thunder":
            self._cloud(cr, 3, 7, 26, 13)
            self._bolt(cr)
        elif kind == "fog":
            self._fog(cr)
        elif kind == "haze":
            self._haze(cr)
        else:
            self._cloud(cr, 3, 10, 26, 14)

        cr.restore()
        return False


class SystemMonitor(Gtk.DrawingArea):
    def __init__(self):
        super().__init__()
        self.set_size_request(-1, 160)
        self.prev = read_cpu()
        self.usages = [0.0] * len(self.prev)
        self.history = [deque(maxlen=CPU_HISTORY) for _ in self.prev]
        self.mem_used, self.mem_total = read_mem()
        self._alive = True
        self.connect("draw", self._on_draw)
        self.connect("destroy", self._on_destroy)
        GLib.timeout_add(1000, self._tick)

    def _on_destroy(self, *_args):
        self._alive = False

    def _tick(self):
        if not self._alive:
            return False
        now = read_cpu()
        if len(now) == len(self.prev):
            usages = []
            for (t0, i0), (t1, i1) in zip(self.prev, now):
                dt = t1 - t0
                di = i1 - i0
                if dt <= 0:
                    usages.append(0.0)
                else:
                    usages.append(max(0.0, min(100.0, (dt - di) * 100.0 / dt)))
            self.usages = usages
            for hist, usage in zip(self.history, self.usages):
                hist.append(usage)
        else:
            self.prev = now
            self.usages = [0.0] * len(now)
            self.history = [deque(maxlen=CPU_HISTORY) for _ in now]
        self.mem_used, self.mem_total = read_mem()
        self.prev = now
        self.queue_draw()
        return True

    def _text(self, cr, text, x, y, size, color, align="left"):
        layout = PangoCairo.create_layout(cr)
        desc = Pango.FontDescription()
        desc.set_family("Noto Sans CJK SC")
        desc.set_size(int(size * Pango.SCALE))
        layout.set_font_description(desc)
        layout.set_text(text, -1)
        width, _ = layout.get_pixel_size()
        if align == "right":
            x -= width
        elif align == "center":
            x -= width / 2
        cr.set_source_rgba(*color)
        cr.move_to(x, y)
        PangoCairo.show_layout(cr, layout)

    def _on_draw(self, widget, cr):
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        if w < 20 or h < 20:
            return False
        count = max(1, len(self.usages))
        rows = (count + 1) // 2
        scale = max(0.62, min(1.35, min(w / 468.0, h / 160.0)))
        top = 20 * scale
        mem_h = 28 * scale
        row_h = max(14 * scale, (h - top - mem_h) / rows)
        col_w = (w - 18 * scale) / 2
        spark_h = max(4.0, 8 * scale)
        text_color = (0.88, 0.90, 0.93, 1.0)
        dim = (0.55, 0.58, 0.63, 1.0)
        bar_bg = (1, 1, 1, 0.07)

        div_x = col_w + 9 * scale
        cr.set_source_rgba(1, 1, 1, 0.05)
        cr.set_line_width(1)
        cr.move_to(div_x, top - 3 * scale)
        cr.line_to(div_x, h - mem_h)
        cr.stroke()

        avg = sum(self.usages) / count if self.usages else 0.0
        self._text(cr, f"CPU {avg:.0f}%", 0, 0, 11 * scale, text_color)
        mem_pct = 100.0 * self.mem_used / self.mem_total if self.mem_total else 0.0
        self._text(cr, f"内存 {mem_pct:.0f}%", w, 0, 11 * scale, text_color, "right")

        for index, usage in enumerate(self.usages):
            col = index // rows
            row = index % rows
            x = col * (col_w + 18 * scale)
            y = top + row * row_h
            self._text(cr, f"C{index}", x, y + 2 * scale, 9 * scale, dim)
            self._text(
                cr,
                f"{usage:.0f}%",
                x + col_w,
                y + 2 * scale,
                9 * scale,
                text_color,
                "right",
            )
            spark_x = x + 22 * scale
            spark_w = max(10.0, col_w - 52 * scale)
            spark_y = y + 4 * scale
            _rr(cr, spark_x, spark_y, spark_w, spark_h, spark_h / 2)
            cr.set_source_rgba(*bar_bg)
            cr.fill()

            hist = self.history[index]
            if hist:
                step = spark_w / float(CPU_HISTORY - 1)
                start = spark_x + spark_w - (len(hist) - 1) * step
                points = []
                for i, value in enumerate(hist):
                    px = start + i * step
                    py = spark_y + spark_h - (value / 100.0) * spark_h
                    points.append((px, py))
                color = _load_color(usage)
                cr.save()
                _rr(cr, spark_x, spark_y, spark_w, spark_h, spark_h / 2)
                cr.clip()
                cr.move_to(points[0][0], spark_y + spark_h)
                for px, py in points:
                    cr.line_to(px, py)
                cr.line_to(points[-1][0], spark_y + spark_h)
                cr.close_path()
                cr.set_source_rgba(color[0], color[1], color[2], 0.25)
                cr.fill()
                cr.set_line_width(max(1.0, 1.2 * scale))
                cr.set_source_rgba(*color)
                cr.move_to(points[0][0], points[0][1])
                for px, py in points[1:]:
                    cr.line_to(px, py)
                cr.stroke()
                cr.restore()

        mem_y = h - mem_h
        used_gb = self.mem_used / 1024 / 1024
        total_gb = self.mem_total / 1024 / 1024
        self._text(cr, "内存", 0, mem_y + 1 * scale, 9 * scale, dim)
        self._text(
            cr,
            f"{used_gb:.1f} / {total_gb:.1f} GB",
            w,
            mem_y + 1 * scale,
            9 * scale,
            dim,
            "right",
        )
        bar_y = h - 6 * scale
        bar_h = max(4.0, 5 * scale)
        _rr(cr, 0, bar_y, w, bar_h, bar_h / 2)
        cr.set_source_rgba(*bar_bg)
        cr.fill()
        filled = max(0.0, w * mem_pct / 100.0)
        if filled > 0.5:
            _rr(cr, 0, bar_y, filled, bar_h, min(bar_h / 2, filled / 2))
            cr.set_source_rgba(*_load_color(mem_pct))
            cr.fill()
        return False


# ---------------------------------------------------------------- widget
class Kaliclock(Gtk.Window):
    def __init__(self, app):
        super().__init__(application=app, title="KaliClock")
        state = load_state() or {}
        self.alpha = max(0.35, min(1.0, float(state.get("alpha", 0.95))))
        self.on_top = bool(state.get("on_top", True))
        self.locked = bool(state.get("locked", False))
        self.city = str(state.get("city", "北京")).strip() or "北京"
        self._scale = 1.0
        self._updating_css = False
        self._alive = True
        self._today_date = dt.date.today()
        self._last_world_minute = -1
        self.drag = None
        self.cursor_resize = None

        self.set_default_size(int(state.get("w", DEFAULT_W)), int(state.get("h", DEFAULT_H)))
        self.set_size_request(MIN_W, MIN_H)
        self.set_resizable(True)
        self.set_decorated(False)
        self.set_keep_above(self.on_top)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_icon_name("preferences-system-time")
        self.set_app_paintable(True)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        self.provider = Gtk.CssProvider()
        self.provider.load_from_data(self.build_css(1.0).encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            screen, self.provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        self._build_ui()
        self._load_state_position(state)
        self.eventbox.set_opacity(self.alpha)
        self.menu = self._build_menu()

        try:
            self.cursor_resize = Gdk.Cursor.new_from_name(
                self.get_display(), "se-resize"
            )
        except Exception:
            pass

        self.connect("size-allocate", self._on_size_allocate)
        self.connect("realize", self._on_realize)
        self.connect("map-event", self._on_map)
        self.connect("destroy", self._on_destroy)
        self.eventbox.connect("button-press-event", self._on_press)
        self.eventbox.connect("button-release-event", self._on_release)
        self.eventbox.connect("motion-notify-event", self._on_motion)
        self.eventbox.connect("leave-notify-event", lambda *_: self._reset_cursor())
        self.eventbox.connect("scroll-event", self._on_scroll)

        self._refresh_all()
        threading.Thread(target=self._weather_thread, daemon=True).start()
        GLib.timeout_add(1800 * 1000, self._schedule_weather)
        GLib.timeout_add(500, self._tick)

    # -- css ------------------------------------------------------------
    def build_css(self, scale):
        s = scale
        return f"""
        window {{ background-color: transparent; }}
        label {{ font-family: "Noto Sans CJK SC"; }}
        .panel {{
            background-color: #0b0f16;
            border-radius: {max(12, 24 * s):.1f}px;
        }}
        .clock {{
            font-size: {50 * s:.1f}px;
            font-weight: bold;
            color: #e6edf3;
        }}
        .date {{ font-size: {13 * s:.1f}px; color: #c9d1d9; }}
        .lunar {{ font-size: {11 * s:.1f}px; }}
        .sep {{ background-color: #30363d; }}
        .cal-month {{ font-size: {12 * s:.1f}px; color: #c9d1d9; }}
        .cal-weekday {{ font-size: {10 * s:.1f}px; color: #8b949e; }}
        .cal-week {{ font-size: {10 * s:.1f}px; color: #8b949e; }}
        .cal-day {{ font-size: {11 * s:.1f}px; color: #e6edf3; }}
        .cal-lunar {{ font-size: {9 * s:.1f}px; color: #8b949e; }}
        .term {{ color: #79c0ff; }}
        .fest {{ color: #ff7b72; }}
        .today {{ color: #ffd166; font-weight: bold; }}
        .weather-head {{ font-size: {10 * s:.1f}px; color: #8b949e; }}
        .weather {{ font-size: {11 * s:.1f}px; color: #e6edf3; }}
        .weather-day {{ font-size: {10 * s:.1f}px; color: #c9d1d9; }}
        .weather-day-name {{ font-size: {10 * s:.1f}px; color: #8b949e; }}
        .world-head {{ font-size: {10 * s:.1f}px; color: #8b949e; }}
        .world {{ font-size: {10.5 * s:.1f}px; color: #c9d1d9; }}
        .grip {{ color: rgba(255,255,255,0.28); font-size: {16 * s:.1f}px; }}
        """

    def _on_realize(self, *_args):
        self.eventbox.set_opacity(self.alpha)

    def _on_map(self, *_args):
        self.move(self._pos[0], self._pos[1])
        self.set_keep_above(self.on_top)
        return False

    def _on_size_allocate(self, _widget, _allocation):
        if self._updating_css:
            return
        w, h = self.get_size()
        scale = max(0.62, min(1.8, min(w / BASE_W, h / BASE_H)))
        if abs(scale - self._scale) < 0.02:
            return
        self._updating_css = True
        self._scale = scale
        try:
            self.provider.load_from_data(self.build_css(scale).encode("utf-8"))
        finally:
            self._updating_css = False

    # -- ui -------------------------------------------------------------
    def _label(self, text="", *classes):
        label = Gtk.Label(label=text)
        label.set_justify(Gtk.Justification.CENTER)
        label.set_xalign(0.5)
        label.set_halign(Gtk.Align.CENTER)
        label.set_hexpand(True)
        for name in classes:
            label.get_style_context().add_class(name)
        return label

    def _separator(self):
        line = Gtk.Box()
        line.get_style_context().add_class("sep")
        line.set_size_request(-1, 1)
        line.set_hexpand(True)
        line.set_margin_top(3)
        line.set_margin_bottom(3)
        return line

    def _build_ui(self):
        overlay = Gtk.Overlay()
        overlay.set_hexpand(True)
        overlay.set_vexpand(True)

        self.eventbox = Gtk.EventBox()
        self.eventbox.set_hexpand(True)
        self.eventbox.set_vexpand(True)
        self.eventbox.get_style_context().add_class("panel")
        self.eventbox.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.SCROLL_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )

        self.vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        self.vbox.set_valign(Gtk.Align.START)
        self.vbox.set_margin_start(16)
        self.vbox.set_margin_end(16)
        self.vbox.set_margin_top(6)
        self.vbox.set_margin_bottom(14)

        self.clock = self._label("00:00:00", "clock")
        self.date = self._label("", "date")
        self.lunar = self._label("", "lunar")
        self.cal_month = self._label("", "cal-month")
        self.grid = Gtk.Grid()
        self.grid.set_column_homogeneous(True)
        self.grid.set_hexpand(True)
        self.grid.set_row_spacing(0)
        self.grid.set_column_spacing(0)
        self.system = SystemMonitor()
        self.weather_head = self._label(f"天气 · {self.city}", "weather-head")
        self.weather_icon = WeatherIcon(40)
        self.weather_now = self._label("天气获取中…", "weather")
        self.weather_now.set_hexpand(False)
        self.weather_now.set_halign(Gtk.Align.START)
        self.weather_now.set_valign(Gtk.Align.CENTER)
        current_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        current_box.set_halign(Gtk.Align.CENTER)
        current_box.pack_start(self.weather_icon, False, False, 0)
        current_box.pack_start(self.weather_now, False, False, 0)

        self.forecast_cells = []
        self.forecast_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=2
        )
        self.forecast_box.set_halign(Gtk.Align.CENTER)
        for name in ("今天", "明天", "后天"):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.set_halign(Gtk.Align.CENTER)
            icon = WeatherIcon(22)
            name_label = self._label(name, "weather-day-name")
            text_label = self._label("", "weather-day")
            name_label.set_hexpand(False)
            text_label.set_hexpand(False)
            text_label.set_halign(Gtk.Align.START)
            row.pack_start(icon, False, False, 0)
            row.pack_start(name_label, False, False, 0)
            row.pack_start(text_label, False, False, 0)
            self.forecast_box.pack_start(row, False, False, 0)
            self.forecast_cells.append(
                {"icon": icon, "name": name_label, "text": text_label}
            )

        self.world_head = self._label("世界时钟", "world-head")
        self.world1 = self._label("", "world")
        self.world2 = self._label("", "world")

        weather_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        weather_col.set_hexpand(True)
        weather_col.pack_start(self.weather_head, False, False, 0)
        weather_col.pack_start(current_box, False, False, 0)
        weather_col.pack_start(self.forecast_box, False, False, 0)

        world_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        world_col.set_valign(Gtk.Align.CENTER)
        world_col.set_halign(Gtk.Align.CENTER)
        world_col.pack_start(self.world_head, False, False, 0)
        world_col.pack_start(self.world1, False, False, 0)
        world_col.pack_start(self.world2, False, False, 0)

        divider = Gtk.Box()
        divider.get_style_context().add_class("sep")
        divider.set_size_request(1, -1)
        divider.set_margin_top(4)
        divider.set_margin_bottom(4)

        weather_world = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        weather_world.pack_start(weather_col, True, True, 0)
        weather_world.pack_start(divider, False, False, 0)
        weather_world.pack_start(world_col, False, False, 0)

        widgets = [
            self.clock,
            self.date,
            self.lunar,
            self._separator(),
            self.cal_month,
            self.grid,
            self._separator(),
            self.system,
            self._separator(),
            weather_world,
        ]
        for widget in widgets:
            self.vbox.pack_start(widget, False, False, 0)

        self.eventbox.add(self.vbox)
        self.eventbox.connect_after("draw", self._draw_grip)
        self.add(self.eventbox)

    # -- state ----------------------------------------------------------
    def _load_state_position(self, state):
        geo = self.workarea()
        w = max(MIN_W, min(int(state.get("w", DEFAULT_W)), geo.width - 16))
        h = max(MIN_H, min(int(state.get("h", DEFAULT_H)), geo.height - 16))
        self.resize(w, h)
        x = int(state.get("x", geo.x + 60))
        y = int(state.get("y", geo.y + 40))
        x = max(geo.x + 8, min(x, geo.x + geo.width - w - 8))
        y = max(geo.y + 8, min(y, geo.y + geo.height - h - 8))
        self._pos = (x, y)
        self.move(x, y)

    def workarea(self):
        display = self.get_display()
        return display.get_primary_monitor().get_workarea()

    def save_state(self):
        try:
            x, y = self.get_position()
            self._pos = (x, y)
            w, h = self.get_size()
            os.makedirs(os.path.dirname(STATE), exist_ok=True)
            with open(STATE, "w", encoding="utf-8") as fh:
                json.dump(
                    {
                        "x": x,
                        "y": y,
                        "w": w,
                        "h": h,
                        "alpha": self.alpha,
                        "on_top": self.on_top,
                        "locked": self.locked,
                        "city": self.city,
                    },
                    fh,
                )
        except (OSError, ValueError):
            pass

    # -- menu -----------------------------------------------------------
    def _build_menu(self):
        menu = Gtk.Menu()

        size_item = Gtk.MenuItem(label="大小")
        size_menu = Gtk.Menu()
        for label, w, h in (
            ("小 (480×650)", 480, 650),
            ("中 (560×720)", 560, 720),
            ("大 (620×800)", 620, 800),
            ("特大 (680×860)", 680, 860),
        ):
            item = Gtk.MenuItem(label=label)
            item.connect(
                "activate", lambda _i, w=w, h=h: self.apply_size(w, h)
            )
            size_menu.append(item)
        size_menu.show_all()
        size_item.set_submenu(size_menu)
        menu.append(size_item)

        opacity_item = Gtk.MenuItem(label="透明度")
        opacity_menu = Gtk.Menu()
        for label, value in (
            ("100%", 1.0),
            ("90%", 0.9),
            ("80%", 0.8),
            ("70%", 0.7),
            ("60%", 0.6),
            ("50%", 0.5),
        ):
            item = Gtk.MenuItem(label=label)
            item.connect(
                "activate", lambda _i, v=value: self.apply_alpha(v)
            )
            opacity_menu.append(item)
        opacity_menu.show_all()
        opacity_item.set_submenu(opacity_menu)
        menu.append(opacity_item)

        city_item = Gtk.MenuItem(label="天气城市…")
        city_item.connect("activate", lambda *_: self._ask_city())
        menu.append(city_item)

        self.lock_item = Gtk.CheckMenuItem(label="固定位置")
        self.lock_item.set_active(self.locked)
        self.lock_item.connect("toggled", self._on_lock_toggled)
        menu.append(self.lock_item)

        self.top_item = Gtk.CheckMenuItem(label="总在最前")
        self.top_item.set_active(self.on_top)
        self.top_item.connect("toggled", self._on_top_toggled)
        menu.append(self.top_item)

        refresh = Gtk.MenuItem(label="刷新天气")
        refresh.connect("activate", lambda *_: self._start_weather())
        menu.append(refresh)

        menu.append(Gtk.SeparatorMenuItem())
        quit_item = Gtk.MenuItem(label="退出")
        quit_item.connect("activate", lambda *_: self.get_application().quit())
        menu.append(quit_item)

        for child in menu.get_children():
            child.show()
        return menu

    def _on_lock_toggled(self, item):
        self.locked = item.get_active()
        self._reset_cursor()
        self.save_state()

    def _on_top_toggled(self, item):
        self.on_top = item.get_active()
        self.set_keep_above(self.on_top)
        self.save_state()

    def apply_size(self, width, height):
        geo = self.workarea()
        width = max(MIN_W, min(width, geo.width - 16))
        height = max(MIN_H, min(height, geo.height - 16))
        x, y = self.get_position()
        x = max(geo.x + 8, min(x, geo.x + geo.width - width - 8))
        y = max(geo.y + 8, min(y, geo.y + geo.height - height - 8))
        self.move(x, y)
        self.resize(width, height)
        self.save_state()

    def apply_alpha(self, alpha):
        self.alpha = max(0.35, min(1.0, round(alpha, 2)))
        self.eventbox.set_opacity(self.alpha)
        self.save_state()

    def _ask_city(self):
        dialog = Gtk.Dialog(title="天气城市", parent=self, flags=0)
        dialog.add_buttons(
            "取消", Gtk.ResponseType.CANCEL, "保存", Gtk.ResponseType.OK
        )
        dialog.set_default_response(Gtk.ResponseType.OK)
        box = dialog.get_content_area()
        box.set_spacing(8)
        box.set_margin_start(12)
        box.set_margin_end(12)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        label = Gtk.Label(label="输入城市名（中文或英文，例如 杭州 / Shanghai）")
        label.set_xalign(0)
        entry = Gtk.Entry()
        entry.set_text(self.city)
        entry.set_activates_default(True)
        box.pack_start(label, False, False, 0)
        box.pack_start(entry, False, False, 0)
        dialog.show_all()
        response = dialog.run()
        city = entry.get_text().strip()
        dialog.destroy()
        if response == Gtk.ResponseType.OK and city and city != self.city:
            self.city = city
            self.weather_head.set_text(f"天气 · {city}")
            self.weather_now.set_text("天气获取中…")
            for cell in self.forecast_cells:
                cell["icon"].set_kind("cloud")
                cell["text"].set_text("")
            self.save_state()
            self._start_weather()

    # -- events ---------------------------------------------------------
    def _in_grip(self, x, y):
        w, h = self.get_size()
        return x >= w - 28 and y >= h - 28

    def _reset_cursor(self):
        win = self.eventbox.get_window()
        if win is not None:
            win.set_cursor(None)

    def _draw_grip(self, widget, cr):
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        cr.set_line_width(1.2)
        cr.set_source_rgba(1, 1, 1, 0.07 if self.locked else 0.25)
        for i in range(3):
            d = 8 + i * 5
            cr.move_to(w - d, h - 8)
            cr.line_to(w - 8, h - d)
            cr.stroke()
        return False

    def _on_press(self, _widget, event):
        if event.button == 3:
            self.menu.popup_at_pointer(event)
            return True
        if event.button == 1:
            if self.locked:
                return False
            w, h = self.get_size()
            if self._in_grip(event.x, event.y):
                self.drag = ("resize", event.x_root, event.y_root, w, h)
            else:
                x, y = self.get_position()
                self.drag = ("move", event.x_root, event.y_root, x, y)
            return True
        return False

    def _on_motion(self, _widget, event):
        if self.locked:
            self._reset_cursor()
            return False
        if self.drag is not None:
            mode, x0, y0, a, b = self.drag
            if mode == "move":
                self.move(int(a + event.x_root - x0), int(b + event.y_root - y0))
            else:
                geo = self.workarea()
                x, y = self.get_position()
                max_w = max(MIN_W, geo.x + geo.width - x - 8)
                max_h = max(MIN_H, geo.y + geo.height - y - 8)
                w = max(MIN_W, min(int(a + event.x_root - x0), max_w))
                h = max(MIN_H, min(int(b + event.y_root - y0), max_h))
                self.resize(w, h)
            return True

        win = self.eventbox.get_window()
        if win is not None:
            if self.cursor_resize is not None and self._in_grip(event.x, event.y):
                win.set_cursor(self.cursor_resize)
            else:
                win.set_cursor(None)
        return False

    def _on_release(self, _widget, event):
        if self.drag is not None and event.button == 1:
            self.drag = None
            self.save_state()
            return True
        return False

    def _on_scroll(self, _widget, event):
        if not (event.state & Gdk.ModifierType.CONTROL_MASK):
            return False
        if event.direction == Gdk.ScrollDirection.UP:
            self.apply_alpha(self.alpha + 0.05)
            return True
        if event.direction == Gdk.ScrollDirection.DOWN:
            self.apply_alpha(self.alpha - 0.05)
            return True
        return False

    # -- data -----------------------------------------------------------
    def _refresh_all(self):
        now = dt.datetime.now()
        self.clock.set_text(now.strftime("%H:%M:%S"))
        self._update_date()
        self.lunar.set_markup(today_markup())
        self._build_calendar()
        self._update_world()

    def _update_date(self):
        day = dt.date.today()
        weekday = "一二三四五六日"[day.weekday()]
        self.date.set_text(
            f"{day.year}年{day.month}月{day.day}日 星期{weekday} · "
            f"第{day.isocalendar()[1]}周"
        )

    def _build_calendar(self):
        for child in self.grid.get_children():
            self.grid.remove(child)

        day = dt.date.today()
        year, month = day.year, day.month
        first = cnlunar.Lunar(dt.datetime(year, month, 1))
        self.cal_month.set_text(
            f"{year}年{month}月 · 农历"
            f"{first.year8Char}{first.get_chineseYearZodiac()}年"
        )

        headers = ("周数", "一", "二", "三", "四", "五", "六", "日")
        for col, text in enumerate(headers):
            self.grid.attach(self._label(text, "cal-weekday"), col, 0, 1, 1)

        for wi, week in enumerate(build_month(year, month)):
            row = 1 + wi * 2
            self.grid.attach(
                self._label(f"{week['week']:02d}", "cal-week"), 0, row, 1, 1
            )
            for ci, cell in enumerate(week["cells"]):
                if cell is None:
                    continue
                col = ci + 1
                day_lbl = self._label(str(cell["day"]), "cal-day")
                lunar_lbl = self._label(cell["label"], "cal-lunar")
                if cell["today"]:
                    day_lbl.get_style_context().add_class("today")
                    lunar_lbl.get_style_context().add_class("today")
                elif cell["kind"] == "fest":
                    lunar_lbl.get_style_context().add_class("fest")
                elif cell["kind"] == "term":
                    lunar_lbl.get_style_context().add_class("term")
                self.grid.attach(day_lbl, col, row, 1, 1)
                self.grid.attach(lunar_lbl, col, row + 1, 1, 1)

        self.grid.show_all()

    def _update_world(self):
        first, second = world_text()
        self.world1.set_text(first)
        self.world2.set_text(second)

    # -- weather --------------------------------------------------------
    def _weather_thread(self):
        parsed = parse_weather(load_weather(self.city))
        GLib.idle_add(self._apply_weather, parsed)

    def _start_weather(self):
        threading.Thread(target=self._weather_thread, daemon=True).start()

    def _schedule_weather(self):
        self._start_weather()
        return True

    def _apply_weather(self, parsed):
        if not self._alive:
            return False
        if not parsed:
            self.weather_now.set_text("天气获取失败")
            for cell in self.forecast_cells:
                cell["icon"].set_kind("cloud")
                cell["text"].set_text("")
            return False
        self.weather_icon.set_kind(parsed["kind"])
        self.weather_now.set_text(parsed["now"])
        for cell, day in zip(self.forecast_cells, parsed["days"]):
            cell["icon"].set_kind(day["kind"])
            cell["name"].set_text(day["name"])
            cell["text"].set_text(day["text"])
        return False

    # -- tick -----------------------------------------------------------
    def _tick(self):
        if not self._alive:
            return False
        now = dt.datetime.now()
        self.clock.set_text(now.strftime("%H:%M:%S"))
        today = now.date()
        if today != self._today_date:
            self._today_date = today
            self._update_date()
            self.lunar.set_markup(today_markup())
            self._build_calendar()
        if now.minute != self._last_world_minute:
            self._last_world_minute = now.minute
            self._update_world()
        return True

    # -- destroy --------------------------------------------------------
    def _on_destroy(self, _widget):
        self._alive = False
        self.save_state()
        app = self.get_application()
        if app is not None:
            app.quit()


def load_state():
    try:
        with open(STATE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class KaliclockApp(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)

    def do_activate(self):
        win = self.get_active_window()
        if win is None:
            win = Kaliclock(self)
            self.add_window(win)
        win.show_all()
        win.present()


def main():
    return KaliclockApp().run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
