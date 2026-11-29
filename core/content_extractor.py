from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

import cv2
import numpy as np


@dataclass
class ExtractedDoc:
    path: str
    name: str
    ext: str
    body_text: str
    summary_snippet: str
    visual_tags: List[str] = field(default_factory=list)
    file_kind: str = "other"


TEXT_EXTS = {
    ".txt", ".md", ".py", ".cpp", ".c", ".h", ".hpp", ".sql",
    ".json", ".ini", ".csv", ".yaml", ".yml", ".log", ".html", ".xml",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}
PPT_EXTS = {".pptx", ".ppt"}
DOC_EXTS = {".docx", ".doc"}
SHEET_EXTS = {".xlsx", ".xls"}
ARCHIVE_EXTS = {".zip", ".7z", ".rar"}
APP_EXTS = {".exe", ".msi", ".apk"}
CIRCUIT_EXTS = {".ms14", ".ms9", ".ms10", ".ms12", ".ms13"}


def _clean_whitespace(text: str) -> str:
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _read_text_auto(raw: bytes, max_chars: int = 4000) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16", "latin1"):
        try:
            return raw.decode(enc)[:max_chars]
        except Exception:
            continue
    return ""


def _extract_docx(path: Path) -> str:
    parts: List[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        if "docProps/core.xml" in zf.namelist():
            try:
                root = ET.fromstring(zf.read("docProps/core.xml"))
                for elem in root.iter():
                    if elem.text and elem.text.strip():
                        parts.append(elem.text.strip())
            except Exception:
                pass
        if "word/document.xml" in zf.namelist():
            root = ET.fromstring(zf.read("word/document.xml"))
            for elem in root.iter():
                if elem.tag.endswith("}t") and elem.text:
                    parts.append(elem.text)
                    if sum(len(p) for p in parts) > 3600:
                        break
    return _clean_whitespace(" ".join(parts))[:3500]


def _extract_pptx(path: Path) -> str:
    parts: List[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        slides = sorted(
            n for n in zf.namelist()
            if n.startswith("ppt/slides/slide") and n.endswith(".xml")
        )[:10]
        for slide in slides:
            try:
                root = ET.fromstring(zf.read(slide))
                for elem in root.iter():
                    if elem.tag.endswith("}t") and elem.text:
                        parts.append(elem.text)
                if sum(len(p) for p in parts) > 3500:
                    break
            except Exception:
                continue
    return _clean_whitespace(" ".join(parts))[:3500]


def _extract_xlsx(path: Path) -> str:
    parts: List[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        if "xl/workbook.xml" in zf.namelist():
            try:
                root = ET.fromstring(zf.read("xl/workbook.xml"))
                for elem in root.iter():
                    if elem.tag.endswith("}sheet") and elem.attrib.get("name"):
                        parts.append(elem.attrib["name"])
            except Exception:
                pass
        if "xl/sharedStrings.xml" in zf.namelist():
            try:
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for elem in root.iter():
                    if elem.tag.endswith("}t") and elem.text:
                        parts.append(elem.text)
                        if sum(len(p) for p in parts) > 3000:
                            break
            except Exception:
                pass
    return _clean_whitespace(" ".join(parts))[:3500]


def _extract_doc_binary(path: Path) -> str:
    raw = path.read_bytes()[:400_000]
    chunks: List[str] = []
    # Scan UTF-16LE CJK / ASCII readable runs
    try:
        u16 = raw.decode("utf-16le", errors="ignore")
        runs = re.findall(r"[\u4e00-\u9fffA-Za-z0-9，。、“”：；（）《》\-\s]{4,}", u16)
        chunks.extend(r.strip() for r in runs if len(re.findall(r"[\u4e00-\u9fff]", r)) >= 2)
    except Exception:
        pass
    if sum(len(c) for c in chunks) < 120:
        try:
            gbk = raw.decode("gb18030", errors="ignore")
            runs = re.findall(r"[\u4e00-\u9fff]{2,}[\u4e00-\u9fffA-Za-z0-9，。、“”：；（）《》\-\s]*", gbk)
            chunks.extend(r.strip() for r in runs[:80])
        except Exception:
            pass
    return _clean_whitespace(" ".join(chunks))[:3000]


def _extract_pdf(path: Path) -> str:
    try:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(str(path))
        texts = []
        for page in reader.pages[:6]:
            t = page.extract_text() or ""
            if t.strip():
                texts.append(t)
        if texts:
            return _clean_whitespace(" ".join(texts))[:3500]
    except Exception:
        pass

    raw = path.read_bytes()[:1_200_000]
    collected: List[str] = []
    for match in re.finditer(rb"stream[\r\n]+(.*?)[\r\n]+endstream", raw, re.DOTALL):
        blob = match.group(1)
        data = blob
        try:
            data = zlib.decompress(blob)
        except Exception:
            pass
        # Literal ASCII/UTF-8 text operators
        for t in re.findall(rb"\(([^()]{2,200})\)\s*Tj", data):
            decoded = _read_text_auto(t, 200)
            if len(re.findall(r"[A-Za-z0-9\u4e00-\u9fff]", decoded)) >= 2:
                collected.append(decoded)
        # UTF-16BE hex strings
        for h in re.findall(rb"<([0-9A-Fa-f]{8,400})>\s*Tj", data):
            try:
                b = bytes.fromhex(h.decode("ascii"))
                if b.startswith(b"\xfe\xff"):
                    s = b[2:].decode("utf-16be", errors="ignore")
                else:
                    s = b.decode("utf-16be", errors="ignore")
                if len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", s)) >= 2:
                    collected.append(s)
            except Exception:
                pass
        if sum(len(x) for x in collected) > 3000:
            break
    return _clean_whitespace(" ".join(collected))[:3500]


def _extract_zip_names(path: Path) -> str:
    names: List[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        for info in zf.infolist()[:40]:
            raw_name = info.filename
            # Fix common CP437->GB18030 mojibake in Windows zip archives
            if not (info.flag_bits & 0x800):
                try:
                    raw_name = raw_name.encode("cp437").decode("gb18030")
                except Exception:
                    pass
            names.append(Path(raw_name).name)
    return _clean_whitespace(" ".join(names))[:2500]


def _analyze_image(path: Path) -> tuple[List[str], str]:
    tags: List[str] = []
    summary_parts: List[str] = []
    try:
        buf = np.fromfile(str(path), dtype=np.uint8)
        img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if img is None:
            return ["图像文件"], "图片文件"
        h, w = img.shape[:2]
        # Downscale for fast feature computation (<15ms)
        scale = min(1.0, 320.0 / max(h, w, 1))
        small = cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))))
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

        white_ratio = float(np.mean((gray > 215) & (hsv[:, :, 1] < 45)))
        red_mask = ((hsv[:, :, 0] <= 12) | (hsv[:, :, 0] >= 165)) & (hsv[:, :, 1] > 95) & (hsv[:, :, 2] > 80)
        red_ratio = float(np.mean(red_mask))
        edges = cv2.Canny(gray, 80, 180)
        edge_density = float(np.mean(edges > 0))
        sat_mean = float(np.mean(hsv[:, :, 1]))

        if red_ratio > 0.012 and (white_ratio > 0.30 or edge_density > 0.05):
            tags.append("红章证明奖状图像")
            summary_parts.append("含红色印章/证书边框特征")
        if white_ratio > 0.55 and edge_density > 0.03:
            tags.append("白底文档试卷截图")
            summary_parts.append("白底高文字密度文档图")
        elif edge_density > 0.07 and sat_mean < 70:
            tags.append("界面与文本截图")
            summary_parts.append("软件界面或文本截图")
        elif sat_mean >= 45:
            tags.append("生活人物风景照片")
            summary_parts.append("高色彩丰富度照片/插图")
        else:
            tags.append("常规图像")
            summary_parts.append(f"图像尺寸 {w}x{h}")

        if w > h * 1.45:
            tags.append("横版宽屏图")
        elif h > w * 1.25:
            tags.append("竖版纵向图")
    except Exception:
        tags.append("图像文件")
        summary_parts.append("图像文件")
    return tags, "；".join(summary_parts)


def extract_document(file_path: str | Path) -> ExtractedDoc:
    path = Path(file_path)
    name = path.name
    ext = path.suffix.lower()
    body = ""
    visual_tags: List[str] = []
    file_kind = "other"

    try:
        if not path.exists() or path.is_dir():
            return ExtractedDoc(str(path), name, ext, "", "目录或不存在", [], "dir")

        if ext == ".docx":
            file_kind = "document"
            body = _extract_docx(path)
        elif ext == ".doc":
            file_kind = "document"
            body = _extract_doc_binary(path)
        elif ext == ".pptx":
            file_kind = "presentation"
            body = _extract_pptx(path)
        elif ext == ".xlsx":
            file_kind = "spreadsheet"
            body = _extract_xlsx(path)
        elif ext == ".pdf":
            file_kind = "document"
            body = _extract_pdf(path)
        elif ext in TEXT_EXTS:
            file_kind = "code" if ext in {".py", ".cpp", ".c", ".h", ".hpp", ".sql", ".json"} else "text"
            body = _clean_whitespace(_read_text_auto(path.read_bytes()[:32_000], 3500))
        elif ext == ".zip":
            file_kind = "archive"
            body = "压缩包内文件: " + _extract_zip_names(path)
        elif ext in ARCHIVE_EXTS:
            file_kind = "archive"
            body = "压缩包 归档文件 附件"
        elif ext in CIRCUIT_EXTS or any(ce in name.lower() for ce in CIRCUIT_EXTS):
            file_kind = "engineering"
            body = "Multisim 数字逻辑 电路仿真 触发器 实验室工程文件"
        elif ext in APP_EXTS:
            file_kind = "software"
            body = "软件 安装包 应用程序 APK EXE"
        elif ext in IMAGE_EXTS:
            file_kind = "image"
            visual_tags, img_summary = _analyze_image(path)
            body = " ".join(visual_tags) + " " + img_summary
        elif ext == ".lnk":
            file_kind = "shortcut"
            body = "快捷方式 应用程序入口"
    except Exception:
        body = ""

    snippet = body[:110].strip() if body else f"{ext or '无扩展名'}文件（按文件名与类型识别）"
    low_name = name.lower()
    if any(k in low_name for k in ("密码", "密钥", "password", "secret", "token")) or (
        ext == ".ini" and ("|" in body or "账号" in body or "password" in body.lower())
    ):
        snippet = "🔒 账号/密钥配置文件（内容已自动脱敏隐藏）"
    elif ext in {".docx", ".doc", ".txt"} and path.exists() and path.stat().st_size == 0:
        snippet = "📄 空白文件（0 字节，无正文内容）"
    return ExtractedDoc(
        path=str(path),
        name=name,
        ext=ext,
        body_text=body,
        summary_snippet=snippet,
        visual_tags=visual_tags,
        file_kind=file_kind,
    )
