#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
终极 UI 抓取（UIA + OmniParser + 多路回退）
> python ui终极.py "窗口标题关键字"
依赖：
    pip install uiautomation pillow paddleocr numpy opencv-python torch ultralytics
    # OmniParser 本地仓库（MIT）
    git clone https://github.com/microsoft/OmniParser
    # 把 omni.py 与 weights/ 放在本脚本同目录即可
"""
import json
import pathlib
import sys
from typing import List, Dict, Any

import cv2
import numpy as np
import uiautomation as auto
from PIL import ImageGrab

# ---------- OmniParser ----------
try:
    from omni import OmniParser  # 同目录或 PYTHONPATH
except ImportError:
    OmniParser = None

# ---------- OCR ----------
import paddleocr

# 放到 import 之后
import warnings, paddleocr
warnings.filterwarnings("ignore", category=SyntaxWarning)

# 新版最简兼容
OCR = paddleocr.PaddleOCR(lang='ch')

# ---------- 全局 ----------
TEMPLATE_DIR = pathlib.Path(__file__).with_name("templates")
TEMPLATE_DIR.mkdir(exist_ok=True)
CACHE = {}  # 点教缓存


# ---------- 工具 ----------
def dpi_scale() -> float:
    from ctypes import windll
    return windll.user32.GetDpiForSystem() / 96.0


def grab_screen():
    return np.array(ImageGrab.grab())


# ---------- ① OCR 锚点 ----------
def label_anchor(img: np.ndarray):
    res = OCR.ocr(img, cls=True)[0] or []
    out = []
    for line in res:
        text, box = line[1][0], line[0]
        if any(k in text for k in ("发送", "Send", "↩")):
            x = int(box[2][0] + 60)
            y = int((box[0][1] + box[2][1]) / 2)
            out.append({"label": "send", "xy": [x, y], "conf": 0.8, "src": "anchor"})
    return out


# ---------- ② 字体图标模板 ----------
FA_MAP = {"send": "f1d8", "add": "f067", "like": "f004", "delete": "f2ed"}


def render_fa(uni: str, size=24):
    try:
        from PIL import Image, ImageDraw, ImageFont
        font = ImageFont.truetype("fa-solid-900.ttf", size)
    except Exception:
        return None
    img = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(img)
    draw.text((0, 0), chr(int(uni, 16)), font=font, fill=255)
    return np.array(img)


def label_font(img: np.ndarray):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    out = []
    for label, uni in FA_MAP.items():
        tpl = render_fa(uni)
        if tpl is None:
            continue
        res = cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)
        loc = np.where(res >= 0.8)
        for pt in zip(*loc[::-1]):
            x, y = pt[0] + tpl.shape[1] // 2, pt[1] + tpl.shape[0] // 2
            out.append({"label": label, "xy": [x, y], "conf": float(res[pt[1], pt[0]]), "src": "font"})
    return out


# ---------- ③ 用户点教 ----------
def label_click(label: str, img: np.ndarray):
    if label in CACHE:
        return CACHE[label]
    print(f'[ teach ] 3 秒内点击"{label}"图标中心...')
    import time, mouse

    time.sleep(3)
    x, y = mouse.get_position()
    CACHE[label] = {"label": label, "xy": [x, y], "conf": 1.0, "src": "click"}
    # 存模板
    tpl = ImageGrab.grab((x - 16, y - 16, x + 16, y + 16))
    tpl.save(TEMPLATE_DIR / f"{label}.png")
    return CACHE[label]


# ---------- ④ 模板匹配 ----------
def label_template(img: np.ndarray):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    out = []
    for tpl_path in TEMPLATE_DIR.glob("*.png"):
        label = tpl_path.stem
        tpl = cv2.imread(str(tpl_path), 0)
        if tpl is None:
            continue
        res = cv2.matchTemplate(gray, tpl, cv2.TM_CCOEFF_NORMED)
        loc = np.where(res >= 0.8)
        for pt in zip(*loc[::-1]):
            x, y = pt[0] + tpl.shape[1] // 2, pt[1] + tpl.shape[0] // 2
            out.append({"label": label, "xy": [x, y], "conf": float(res[pt[1], pt[0]]), "src": "template"})
    return out


# ---------- ⑤ OmniParser ----------
def label_omni(img: np.ndarray):
    if OmniParser is None:
        return []
    omni = OmniParser(device="cpu")
    parsed = omni.parse(img)
    out = []
    for p in parsed:
        x, y, w, h = p["bbox"]
        out.append({"label": p["label"], "xy": [x + w // 2, y + h // 2], "conf": p["conf"], "src": "omni"})
    return out


# ---------- 合并 ----------
def all_labels(img: np.ndarray):
    raw = []
    raw.extend(label_template(img))
    raw.extend(label_omni(img))
    raw.extend(label_font(img))
    raw.extend(label_anchor(img))
    need = {"send", "add", "like", "delete"} - {r["label"] for r in raw}
    for lbl in need:
        raw.append(label_click(lbl, img))
    # NMS 同 label 取最大 conf
    best = {}
    for r in raw:
        lbl = r["label"]
        if lbl not in best or r["conf"] > best[lbl]["conf"]:
            best[lbl] = r
    return list(best.values())


# ---------- UIA 树 ----------
def uia2dict(elem: auto.Control):
    rect = elem.BoundingRectangle
    scale = dpi_scale()
    return {
        "Name": elem.Name,
        "Type": elem.ControlTypeName,
        "AutomationId": elem.AutomationId,
        "ClassName": elem.ClassName,
        "Rectangle": {
            "left": rect.left / scale,
            "top": rect.top / scale,
            "right": rect.right / scale,
            "bottom": rect.bottom / scale,
        },
        "Text": elem.GetTextPattern() or "",
        "Children": [uia2dict(c) for c in elem.GetChildren()],
    }


# ---------- 主 ----------
def capture(title_sub: str, out_json: str = None):
    auto.SetGlobalSearchTimeout(3)
    root = auto.GetRootControl()
    target = None
    for w in root.GetChildren():
        if title_sub.lower() in w.Name.lower():
            target = w
            break
    if target is None:
        raise RuntimeError(f'未找到标题包含"{title_sub}"的顶层窗口')
    tree = uia2dict(target)

    img = grab_screen()
    labels = all_labels(img)

    for lb in labels:
        x, y = lb["xy"]
        scale = dpi_scale()
        tree["Children"].append({
            "Name": f"[AI]{lb['label']}",
            "Type": "IconControl",
            "AutomationId": "",
            "ClassName": "",
            "Rectangle": {
                "left": (x - 16) / scale,
                "top": (y - 16) / scale,
                "right": (x + 16) / scale,
                "bottom": (y + 16) / scale,
            },
            "Text": "",
            "AI_Label": lb["label"],
            "AI_Conf": lb["conf"],
            "AI_Src": lb["src"],
            "Children": [],
        })

    out = out_json or f"{title_sub}_终极.json"
    pathlib.Path(out).write_text(json.dumps(tree, ensure_ascii=False, indent=2))
    print(f"[OK] JSON 已保存 → {out}")


# ---------- CLI ----------
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="终极 UI 抓取：UIA + OmniParser + 回退")
    parser.add_argument("title", help="窗口标题关键字（模糊）")
    parser.add_argument("-o", "--output", help="输出 json 路径（默认 标题_终极.json）")
    args = parser.parse_args()
    capture(args.title, args.output)