# -*- coding: utf-8 -*-
"""生成阶段汇报 docx（面向项目负责人，精简版）。"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docx" / "商机风险诊断Agent_阶段汇报_20261126.docx"


def set_font(run, name="微软雅黑", size=None, bold=None, color=None):
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color:
        run.font.color.rgb = RGBColor(*color)


def heading(doc, text, size=14):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(6)
    set_font(p.add_run(text), size=size, bold=True, color=(0x1F, 0x2A, 0x44))
    return p


def body(doc, text, bold=False):
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.5
    set_font(p.add_run(text), size=10.5, bold=bold)
    return p


def bullet(doc, text):
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.45
    set_font(p.add_run(text), size=10.5)


def main() -> None:
    doc = Document()

    # 标题
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_font(title.add_run("商机风险诊断 Agent · 阶段工作汇报"), size=18, bold=True, color=(0x0F, 0x17, 0x2A))

    sub = doc.add_paragraph()
    set_font(sub.add_run("汇报日期：2026-11-26　　范围：风险诊断模块（第一版）"), size=9, color=(0x66, 0x70, 0x85))

    heading(doc, "一、当前阶段")
    body(doc, "第一版已完成并可运行，具备完整的风险诊断能力；当前进入前后端联调与质量打磨阶段。")

    heading(doc, "二、本期完成")
    bullet(doc, "输入规范与接口契约定稿：明确前端需要提交什么、以什么粒度提交。")
    bullet(doc, "风险诊断主链路打通：资料进入后，能产出五类风险的判断、依据与待确认项。")
    bullet(doc, "与搭档的判定模块完成对接，沿用其既有口径，未做改动。")
    bullet(doc, "记忆模块落地：按项目分开保存，可按任意时间点回溯当时的事实与判断。")
    bullet(doc, "后端服务已提供，接口文档交付前端，可直接开始联调。")
    bullet(doc, "补齐一处关键语义：预算与决策链两类，资料未提及不等于没有风险，统一按“待确认”呈现。")

    heading(doc, "三、质量与合规")
    bullet(doc, "每条判断都能指回原始记录中的具体句子，可逐条复核。")
    bullet(doc, "输出格式符合官方要求，可直接用于提交与验收。")
    bullet(doc, "已知弱点：时间进度一类误报偏多，已列入下一阶段优化。")

    heading(doc, "四、下一阶段计划")
    bullet(doc, "与前端联调，交付可演示的界面（选项目、看每次判断、查依据）。")
    bullet(doc, "收敛误报较多的类别，补一轮错误分析。")
    bullet(doc, "整理复现材料与说明文档，为验收做准备。")

    heading(doc, "五、需要协调的事项")
    bullet(doc, "前端需保证“一条变化对应一句原文”，否则依据无法成立。")
    bullet(doc, "新建商机的判定方案尚未开启，当前只支持既有案例；如需要，需单独立项。")

    heading(doc, "六、风险提示")
    bullet(doc, "现有语料同源，阶段性结果不能直接外推到真实业务。")
    bullet(doc, "风险等级目前为占位口径，只作展示，不用于排序或决策。")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(f"saved: {OUT}")


if __name__ == "__main__":
    main()
