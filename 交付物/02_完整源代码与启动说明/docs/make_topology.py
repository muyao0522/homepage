# -*- coding: utf-8 -*-
"""生成项目运行拓扑图（PNG）。"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent / "拓扑图.png"
W, H = 1600, 1020
BG = (248, 250, 253)
BOX = (232, 240, 254)
BOX_BORDER = (96, 125, 190)
TEXT = (30, 41, 59)
MUTED = (100, 116, 139)
ARROW = (71, 85, 105)

FONT = "C:/Windows/Fonts/msyh.ttc"
FONT_B = "C:/Windows/Fonts/msyhbd.ttc"


def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT, size)


img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)


def box(x, y, w, h, title, sub="", fill=BOX, border=BOX_BORDER):
    d.rounded_rectangle([x, y, x + w, y + h], radius=14, fill=fill, outline=border, width=2)
    tf = font(24, bold=True)
    lines = title.split("\n")
    total = len(lines) * 32 + (26 if sub else 0)
    cy = y + (h - total) / 2 + 2
    for line in lines:
        tw = d.textbbox((0, 0), line, font=tf)[2]
        d.text((x + (w - tw) / 2, cy), line, font=tf, fill=TEXT)
        cy += 32
    if sub:
        sf = font(17)
        for line in sub.split("\n"):
            tw = d.textbbox((0, 0), line, font=sf)[2]
            d.text((x + (w - tw) / 2, cy), line, font=sf, fill=MUTED)
            cy += 24


def arrow(p1, p2, label="", dashed=False, lx=None, ly=None):
    if dashed:
        dash_line(p1, p2)
    else:
        d.line([p1, p2], fill=ARROW, width=2)
    head(p1, p2)
    if label:
        lf = font(16)
        tx = lx if lx is not None else (p1[0] + p2[0]) / 2
        ty = ly if ly is not None else (p1[1] + p2[1]) / 2 - 22
        tw = d.textbbox((0, 0), label, font=lf)[2]
        d.rectangle([tx - tw / 2 - 4, ty - 2, tx + tw / 2 + 4, ty + 20], fill=BG)
        d.text((tx - tw / 2, ty), label, font=lf, fill=MUTED)


def dash_line(p1, p2, seg=10):
    import math
    x1, y1 = p1
    x2, y2 = p2
    length = math.hypot(x2 - x1, y2 - y1)
    if length == 0:
        return
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    pos = 0
    while pos < length:
        end = min(pos + seg, length)
        d.line([(x1 + ux * pos, y1 + uy * pos), (x1 + ux * end, y1 + uy * end)], fill=ARROW, width=2)
        pos = end + seg


def head(p1, p2, size=10):
    import math
    x1, y1 = p1
    x2, y2 = p2
    angle = math.atan2(y2 - y1, x2 - x1)
    left = (x2 - size * math.cos(angle - 0.45), y2 - size * math.sin(angle - 0.45))
    right = (x2 - size * math.cos(angle + 0.45), y2 - size * math.sin(angle + 0.45))
    d.polygon([p2, left, right], fill=ARROW)


# 标题
d.text((70, 34), "销售顾问 Agent · 整体运行拓扑", font=font(40, True), fill=TEXT)
d.text((72, 88), "用户逐帧输入 → Agent A 风险判定 → Agent B 结局/策略 → 前端展示", font=font(20), fill=MUTED)

# 节点
box(640, 130, 320, 70, "用户 / 浏览器")
box(520, 250, 560, 80, "前端 Vue 3 + Vite（5173）", "风险 / 证据 / 结局 / 策略 / 复测")
box(520, 380, 560, 80, "Vite 代理", "/api   ·   /api/agent-b   ·   /db-api")
box(70, 520, 340, 130, "Agent A 风险判定（8787）", "分类器 + 逐帧 LLM 判定\n快照 / 证据 / 时间线")
box(600, 520, 400, 140, "数据库服务（8790）", "商机 / 拜访 / 分析 / 重放\nHTTP API + 工作流")
box(1120, 520, 340, 130, "Agent B 结局 / 策略（8001）", "rule / hybrid / llm_only\n结局 + 策略 + what-if")
box(600, 740, 400, 90, "PostgreSQL 18.7（5432）", "5 张表 · JSONB 快照 · 外键约束")
box(70, 740, 340, 90, "runtime/model_config.json", "共享模型配置（A / B 同 Key）")
box(1140, 130, 380, 110, "大模型 API（外部）", "DeepSeek / OpenAI 兼容")

# 连线
arrow((800, 200), (800, 250), "输入 / 查看")
arrow((800, 330), (800, 380), "HTTP")
arrow((620, 460), (300, 520), "/api（风险 / 模型）", lx=420, ly=470)
arrow((800, 460), (800, 520), "/db-api（商机 / 拜访）", lx=930, ly=478)
arrow((980, 460), (1250, 520), "/api/agent-b", lx=1145, ly=470)
arrow((600, 580), (410, 580), "注册 / 追加 → 取快照", lx=505, ly=598)
arrow((1000, 580), (1120, 580), "进程内调用", dashed=True, lx=1060, ly=548)
arrow((800, 660), (800, 740), "事件 / 快照 / 预测 / 策略", lx=950, ly=688)
arrow((200, 520), (200, 210), "")
d.line([(200, 210), (1100, 210)], fill=ARROW, width=2)
arrow((1100, 210), (1140, 178), "逐帧 LLM 判定", lx=640, ly=182)
arrow((1300, 520), (1300, 240), "可选 LLM 改写", lx=1390, ly=360)
arrow((240, 740), (240, 650), "注入 Key", dashed=True, lx=320, ly=688)

# 图例
d.text((70, 900), "实线：同步 HTTP 调用    虚线：可选或进程内调用", font=font(18), fill=MUTED)
d.text((70, 932), "所有写操作最终落 PostgreSQL；分析结果以 snapshot_id 关联预测与策略。", font=font(18), fill=MUTED)

OUT.parent.mkdir(parents=True, exist_ok=True)
img.save(OUT)
print(OUT)
