"""UI Capture module - captures UI elements using multiple detection methods."""

import json
import pathlib
import sys
import warnings
from typing import List, Dict, Any, Optional

import cv2
import numpy as np
from PIL import ImageGrab, Image, ImageDraw, ImageFont

# Suppress syntax warnings
warnings.filterwarnings("ignore", category=SyntaxWarning)

# Windows-specific imports
if sys.platform == "win32":
    import uiautomation as auto
    
    # Import OCR (Windows only)
    import paddleocr
    OCR = paddleocr.PaddleOCR(lang='ch')
else:
    auto = None  # type: ignore
    OCR = None  # type: ignore

# Template directory
TEMPLATE_DIR = pathlib.Path(__file__).parent.parent.parent / "templates"
TEMPLATE_DIR.mkdir(exist_ok=True)

# Click teaching cache
CACHE: Dict[str, Dict[str, Any]] = {}

# Font Awesome icon mapping
FA_MAP = {"send": "f1d8", "add": "f067", "like": "f004", "delete": "f2ed"}


def dpi_scale() -> float:
    """Get system DPI scale factor."""
    if sys.platform == "win32":
        try:
            from ctypes import windll
            return windll.user32.GetDpiForSystem() / 96.0
        except (ImportError, AttributeError):
            pass
    return 1.0


def grab_screen() -> np.ndarray:
    """Capture the entire screen."""
    if sys.platform == "win32":
        return np.array(ImageGrab.grab())
    else:
        # Return a dummy image for non-Windows platforms during testing
        return np.zeros((1080, 1920, 3), dtype=np.uint8)


def render_fa(uni: str, size: int = 24) -> Optional[np.ndarray]:
    """Render a Font Awesome icon by unicode."""
    try:
        font = ImageFont.truetype("fa-solid-900.ttf", size)
    except Exception:
        return None
    img = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(img)
    draw.text((0, 0), chr(int(uni, 16)), font=font, fill=255)
    return np.array(img)


def label_anchor(img: np.ndarray) -> List[Dict[str, Any]]:
    """Detect UI elements using OCR anchor points."""
    if OCR is None:
        return []
    res = OCR.ocr(img, cls=True)[0] or []
    out = []
    for line in res:
        text, box = line[1][0], line[0]
        if any(k in text for k in ("发送", "Send", "↩")):
            x = int(box[2][0] + 60)
            y = int((box[0][1] + box[2][1]) / 2)
            out.append({"label": "send", "xy": [x, y], "conf": 0.8, "src": "anchor"})
    return out


def label_font(img: np.ndarray) -> List[Dict[str, Any]]:
    """Detect UI elements using font icon template matching."""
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
            conf = float(res[pt[1], pt[0]])
            out.append({"label": label, "xy": [x, y], "conf": conf, "src": "font"})
    return out


def label_click(label: str, img: np.ndarray) -> Dict[str, Any]:
    """Teach the system by clicking on an icon."""
    if label in CACHE:
        return CACHE[label]
    
    print(f'[ teach ] Click the center of "{label}" icon within 3 seconds...')
    import time
    import mouse
    
    time.sleep(3)
    x, y = mouse.get_position()
    CACHE[label] = {"label": label, "xy": [x, y], "conf": 1.0, "src": "click"}
    
    # Save template
    tpl = ImageGrab.grab((x - 16, y - 16, x + 16, y + 16))
    tpl.save(TEMPLATE_DIR / f"{label}.png")
    return CACHE[label]


def label_template(img: np.ndarray) -> List[Dict[str, Any]]:
    """Detect UI elements using saved template matching."""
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
            conf = float(res[pt[1], pt[0]])
            out.append({"label": label, "xy": [x, y], "conf": conf, "src": "template"})
    return out


def label_omni(img: np.ndarray) -> List[Dict[str, Any]]:
    """Detect UI elements using OmniParser."""
    try:
        from omni import OmniParser
    except ImportError:
        return []
    
    omni = OmniParser(device="cpu")
    parsed = omni.parse(img)
    out = []
    for p in parsed:
        x, y, w, h = p["bbox"]
        out.append({
            "label": p["label"],
            "xy": [x + w // 2, y + h // 2],
            "conf": p["conf"],
            "src": "omni"
        })
    return out


def all_labels(img: np.ndarray) -> List[Dict[str, Any]]:
    """Combine all detection methods with NMS."""
    raw = []
    raw.extend(label_template(img))
    raw.extend(label_omni(img))
    raw.extend(label_font(img))
    raw.extend(label_anchor(img))
    
    # Teach missing labels
    need = {"send", "add", "like", "delete"} - {r["label"] for r in raw}
    for lbl in need:
        raw.append(label_click(lbl, img))
    
    # NMS: keep highest confidence per label
    best: Dict[str, Dict[str, Any]] = {}
    for r in raw:
        lbl = r["label"]
        if lbl not in best or r["conf"] > best[lbl]["conf"]:
            best[lbl] = r
    return list(best.values())


def uia2dict(elem: "auto.Control") -> Dict[str, Any]:  # type: ignore
    """Convert UIA element to dictionary."""
    if auto is None:
        raise RuntimeError("UIAutomation is only available on Windows")
    
    rect = elem.BoundingRectangle
    scale = dpi_scale()
    
    children = []
    try:
        children = [uia2dict(c) for c in elem.GetChildren()]
    except Exception:
        pass
    
    text = ""
    try:
        text = elem.GetTextPattern() or ""
    except Exception:
        pass
    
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
        "Text": text,
        "Children": children,
    }


def capture(title_sub: str, out_json: Optional[str] = None) -> Dict[str, Any]:
    """
    Capture UI elements from a window.
    
    Args:
        title_sub: Substring to match window title (case-insensitive)
        out_json: Optional output JSON file path
        
    Returns:
        Dictionary containing the UI tree
        
    Raises:
        RuntimeError: If UIAutomation is not available or window not found
    """
    if auto is None:
        raise RuntimeError("UIAutomation is only available on Windows")
    
    auto.SetGlobalSearchTimeout(3)
    root = auto.GetRootControl()
    target = None
    
    for w in root.GetChildren():
        if title_sub.lower() in w.Name.lower():
            target = w
            break
    
    if target is None:
        raise RuntimeError(f'Window with title containing "{title_sub}" not found')
    
    tree = uia2dict(target)
    img = grab_screen()
    labels = all_labels(img)
    
    # Add AI-detected labels to tree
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
    
    # Save to JSON
    out = out_json or f"{title_sub}_ultimate.json"
    pathlib.Path(out).write_text(json.dumps(tree, ensure_ascii=False, indent=2))
    print(f"[OK] JSON saved → {out}")
    
    return tree
