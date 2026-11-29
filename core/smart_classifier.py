from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from .config import (
    DEFAULT_EXCLUDED_FOLDERS,
    FEEDBACK_PATH,
    MODEL_META_PATH,
    MODEL_PATH,
    get_primary_desktop,
)
from .content_extractor import ExtractedDoc, extract_document

# Domain semantic priors aligned with typical student desktop folders so small-sample folders generalize reliably.
FOLDER_DOMAIN_PRIORS: Dict[str, List[str]] = {
    "数据库实验": ["数据库", "SQL", "SSMS", "表", "查询", "实验报告", "图书管理系统", "主键", "外键", "触发器"],
    "算法与数据结构实验": ["算法", "数据结构", "链表", "栈", "队列", "二叉树", "稀疏矩阵", "排序", "代码测试"],
    "数字逻辑实验": ["数字逻辑", "Multisim", "触发器", "J-K", "卡诺图", "电路", "门电路", "仿真", "时序逻辑"],
    "试卷": ["试卷", "期末考试", "大学物理", "力学", "电磁学", "真题", "答案", "高数", "线代"],
    "课程作业": ["作业", "职业生涯规划", "劳动教育", "形势与政策", "心理剧本", "思政", "课后作业"],
    "竞赛材料": ["挑战杯", "计算机设计大赛", "创新转化", "商业计划书", "评审规则", "校内选拔"],
    "项目文档": ["创业扶持项目", "创意组", "参赛ppt", "商业计划书", "原型说明", "项目申报书"],
    "志愿与社团活动": ["志愿服务", "实践团", "青年志愿者", "题库", "活动总结", "结项"],
    "申请表": ["申请表", "申请书", "合同", "登记表", "选拔章程"],
    "汇报与答辩稿": ["竞选词", "面试稿", "答辩稿", "汇报稿", "演讲稿", "自我介绍"],
    "名单与统计表": ["名单", "学分绩", "新生名单", "自检表", "花名册", "汇总表"],
    "假条与证明": ["假条", "请假", "证明", "事假", "病假", "请假条"],
    "奖状与证书": ["奖状", "荣誉证书", "获奖", "公示", "拟获奖名单", "红章证明奖状图像"],
    "通知文件": ["通知公告", "综合素质测评", "奖学金", "换届通知", "认知实习"],
    "演示文稿PPT": ["演示文稿", "科普宣讲", "答辩ppt", "策划案", "pptx"],
    "图片素材": ["素材图片", "插图", "配图", "海报图", "背景图"],
    "个人照片": ["个人照片", "证件照", "生活照", "自拍", "头像", "生活人物风景照片"],
    "软件与工具": ["安装包", "客户端", "apk", "exe", "Setup", "工具软件"],
}

EXT_VOCAB = [
    ".docx", ".doc", ".pdf", ".pptx", ".xlsx", ".xls",
    ".txt", ".md", ".py", ".cpp", ".sql", ".zip", ".7z",
    ".png", ".jpg", ".jpeg", ".ms14", ".ms9", ".exe", ".apk", ".other",
]

VISUAL_VOCAB = [
    "红章证明奖状图像", "白底文档试卷截图", "界面与文本截图", "生活人物风景照片", "横版宽屏图", "竖版纵向图",
]


@dataclass
class CandidateFolder:
    folder_name: str
    folder_path: str
    probability: float


@dataclass
class PredictionResult:
    doc: ExtractedDoc
    top_candidates: List[CandidateFolder] = field(default_factory=list)
    reason: str = ""
    matched_terms: List[str] = field(default_factory=list)
    intent: str = "move"  # "move" | "keep" | "clean"
    intent_note: str = ""

    @property
    def best_folder(self) -> Optional[CandidateFolder]:
        return self.top_candidates[0] if self.top_candidates else None


def _tokenize_mixed(text: str) -> List[str]:
    if not text:
        return []
    tokens: List[str] = []
    # English / alphanumeric tokens
    for word in re.findall(r"[A-Za-z][A-Za-z0-9_\-]{1,20}", text):
        tokens.append(word.lower())
    # Chinese character 2-grams, 3-grams, and 4-grams for rich semantic matching without external segmenters
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        n = len(seg)
        if n <= 4:
            tokens.append(seg)
        for k in (2, 3, 4):
            if n >= k:
                for i in range(n - k + 1):
                    tokens.append(seg[i : i + k])
    return tokens


class SmartDesktopClassifier:
    def __init__(self, desktop_dir: Optional[Path] = None, excluded_folders: Optional[List[str]] = None) -> None:
        self.desktop_dir = desktop_dir or get_primary_desktop()
        self.excluded_folders = set(excluded_folders or DEFAULT_EXCLUDED_FOLDERS)
        self.class_names: List[str] = []
        self.class_paths: Dict[str, str] = {}
        self.folder_sample_counts: Dict[str, int] = {}
        self.vocab: Dict[str, int] = {}
        self.idf: Optional[np.ndarray] = None
        self.W1: Optional[np.ndarray] = None
        self.b1: Optional[np.ndarray] = None
        self.W2: Optional[np.ndarray] = None
        self.b2: Optional[np.ndarray] = None
        self.train_history: Dict[str, List[float]] = {"loss": [], "acc": []}
        self.folder_keywords: Dict[str, List[str]] = {}

    def discover_target_folders(self) -> List[Path]:
        if not self.desktop_dir.exists():
            return []
        folders: List[Path] = []
        for entry in sorted(self.desktop_dir.iterdir(), key=lambda p: p.name):
            if not entry.is_dir():
                continue
            if entry.name.startswith(".") or entry.name in self.excluded_folders:
                continue
            folders.append(entry)
        return folders

    def _build_sample_text(self, name: str, body: str, folder_hint: str = "") -> str:
        # Weight filename slightly higher by repeating twice; body text carries rich semantic signal
        return f"{name} {name} {body} {folder_hint}".strip()

    def _featurize_texts(self, docs: List[Tuple[str, str, List[str]]]) -> np.ndarray:
        assert self.vocab and self.idf is not None
        v_size = len(self.vocab)
        e_size = len(EXT_VOCAB)
        vis_size = len(VISUAL_VOCAB)
        X = np.zeros((len(docs), v_size + e_size + vis_size), dtype=np.float32)

        ext_idx = {e: i for i, e in enumerate(EXT_VOCAB)}
        vis_idx = {v: i for i, v in enumerate(VISUAL_VOCAB)}

        for row, (text, ext, vtags) in enumerate(docs):
            counts = Counter(_tokenize_mixed(text))
            total = sum(counts.values()) or 1
            for tok, cnt in counts.items():
                idx = self.vocab.get(tok)
                if idx is not None:
                    tf = 1.0 + math.log(cnt)
                    X[row, idx] = tf * float(self.idf[idx]) / math.sqrt(total)
            # Normalize text block L2
            norm = float(np.linalg.norm(X[row, :v_size]))
            if norm > 1e-8:
                X[row, :v_size] /= norm

            e_pos = ext_idx.get(ext, ext_idx[".other"])
            X[row, v_size + e_pos] = 0.85

            for vt in vtags:
                if vt in vis_idx:
                    X[row, v_size + e_size + vis_idx[vt]] = 0.90
        return X

    def train_from_desktop(self, max_files_per_folder: int = 18, epochs: int = 90) -> Dict[str, object]:
        folders = self.discover_target_folders()
        if not folders:
            raise RuntimeError(f"未在桌面 {self.desktop_dir} 发现可学习的归档文件夹")

        self.class_names = [f.name for f in folders]
        self.class_paths = {f.name: str(f) for f in folders}
        self.folder_sample_counts = {}
        self.folder_keywords = {}

        samples_text: List[Tuple[str, str, List[str]]] = []
        samples_label: List[int] = []

        for label_idx, folder in enumerate(folders):
            files = [
                p for p in folder.iterdir()
                if p.is_file() and not p.name.startswith("~$") and p.suffix.lower() != ".lnk"
            ]
            # Prioritize documents and representative files first
            files = sorted(files, key=lambda p: (p.suffix.lower() not in {".docx", ".doc", ".pdf", ".pptx", ".xlsx", ".txt", ".cpp", ".sql"}, p.name))
            picked = files[:max_files_per_folder]
            self.folder_sample_counts[folder.name] = len(files)

            kw_counter: Counter[str] = Counter()
            for fpath in picked:
                doc = extract_document(fpath)
                txt = self._build_sample_text(doc.name, doc.body_text)
                samples_text.append((txt, doc.ext, doc.visual_tags))
                samples_label.append(label_idx)
                for tok in _tokenize_mixed(f"{doc.name} {doc.body_text[:600]}"):
                    if len(tok) >= 2:
                        kw_counter[tok] += 1

            # Add folder-name & domain prior samples so small or image-only folders classify cleanly
            priors = FOLDER_DOMAIN_PRIORS.get(folder.name, [])
            prior_blob = f"{folder.name} " + " ".join(priors)
            samples_text.append((prior_blob, ".docx" if "实验" in folder.name or "申请" in folder.name else ".other", []))
            samples_label.append(label_idx)
            if priors:
                samples_text.append((" ".join(priors * 2) + f" {folder.name}", ".other", [t for t in priors if t in VISUAL_VOCAB]))
                samples_label.append(label_idx)
            for p_tok in priors:
                kw_counter[p_tok.lower()] += 2
            kw_counter[folder.name] += 3
            self.folder_keywords[folder.name] = [k for k, _ in kw_counter.most_common(25)]

        # Incorporate user incremental feedback if any
        if FEEDBACK_PATH.exists():
            try:
                fb_list = json.loads(FEEDBACK_PATH.read_text(encoding="utf-8"))
                name_to_idx = {n: i for i, n in enumerate(self.class_names)}
                for item in fb_list[-120:]:
                    cls_name = item.get("folder_name")
                    if cls_name in name_to_idx:
                        samples_text.append((item.get("text", ""), item.get("ext", ".other"), item.get("visual_tags", [])))
                        samples_label.append(name_to_idx[cls_name])
            except Exception:
                pass

        # Build vocabulary with document frequency filtering
        df_counter: Counter[str] = Counter()
        for txt, _, _ in samples_text:
            for tok in set(_tokenize_mixed(txt)):
                df_counter[tok] += 1

        max_vocab = 2400
        selected_tokens = [
            tok for tok, df in df_counter.most_common(max_vocab * 2)
            if df >= 1 and len(tok) >= 2
        ][:max_vocab]
        self.vocab = {tok: i for i, tok in enumerate(selected_tokens)}
        n_docs = len(samples_text)
        self.idf = np.array(
            [math.log((1.0 + n_docs) / (1.0 + df_counter[tok])) + 1.0 for tok in selected_tokens],
            dtype=np.float32,
        )

        X = self._featurize_texts(samples_text)
        y = np.array(samples_label, dtype=np.int64)
        n_samples, n_features = X.shape
        n_classes = len(self.class_names)
        hidden = 128

        rng = np.random.default_rng(42)
        self.W1 = (rng.standard_normal((n_features, hidden)) * math.sqrt(2.0 / n_features)).astype(np.float32)
        self.b1 = np.zeros((1, hidden), dtype=np.float32)
        self.W2 = (rng.standard_normal((hidden, n_classes)) * math.sqrt(2.0 / hidden)).astype(np.float32)
        self.b2 = np.zeros((1, n_classes), dtype=np.float32)

        # Adam optimizer training
        lr = 0.015
        reg = 1e-4
        beta1, beta2, eps = 0.9, 0.999, 1e-8
        params = [self.W1, self.b1, self.W2, self.b2]
        m = [np.zeros_like(p) for p in params]
        v = [np.zeros_like(p) for p in params]

        y_onehot = np.zeros((n_samples, n_classes), dtype=np.float32)
        y_onehot[np.arange(n_samples), y] = 1.0

        loss_hist: List[float] = []
        acc_hist: List[float] = []

        for step in range(1, epochs + 1):
            z1 = X @ self.W1 + self.b1
            h1 = np.maximum(0.0, z1)
            logits = h1 @ self.W2 + self.b2
            logits -= np.max(logits, axis=1, keepdims=True)
            exp_l = np.exp(logits)
            probs = exp_l / np.sum(exp_l, axis=1, keepdims=True)

            ce_loss = -float(np.mean(np.log(np.clip(probs[np.arange(n_samples), y], 1e-8, 1.0))))
            l2_loss = 0.5 * reg * (float(np.sum(self.W1 * self.W1)) + float(np.sum(self.W2 * self.W2)))
            total_loss = ce_loss + l2_loss
            acc = float(np.mean(np.argmax(probs, axis=1) == y))

            if step == 1 or step % 5 == 0 or step == epochs:
                loss_hist.append(round(total_loss, 4))
                acc_hist.append(round(acc, 4))

            dlogits = (probs - y_onehot) / n_samples
            dW2 = h1.T @ dlogits + reg * self.W2
            db2 = np.sum(dlogits, axis=0, keepdims=True)
            dh1 = dlogits @ self.W2.T
            dz1 = dh1 * (z1 > 0)
            dW1 = X.T @ dz1 + reg * self.W1
            db1 = np.sum(dz1, axis=0, keepdims=True)

            grads = [dW1, db1, dW2, db2]
            for i, (p, g) in enumerate(zip(params, grads)):
                m[i] = beta1 * m[i] + (1.0 - beta1) * g
                v[i] = beta2 * v[i] + (1.0 - beta2) * (g * g)
                m_hat = m[i] / (1.0 - beta1**step)
                v_hat = v[i] / (1.0 - beta2**step)
                p -= lr * m_hat / (np.sqrt(v_hat) + eps)

        self.train_history = {"loss": loss_hist, "acc": acc_hist}
        self.save_model()
        return {
            "num_classes": n_classes,
            "num_samples": n_samples,
            "vocab_size": len(self.vocab),
            "final_loss": loss_hist[-1],
            "final_acc": acc_hist[-1],
        }

    def save_model(self) -> None:
        if self.W1 is None or self.idf is None:
            return
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(
            MODEL_PATH,
            W1=self.W1,
            b1=self.b1,
            W2=self.W2,
            b2=self.b2,
            idf=self.idf,
        )
        meta = {
            "desktop_dir": str(self.desktop_dir),
            "class_names": self.class_names,
            "class_paths": self.class_paths,
            "folder_sample_counts": self.folder_sample_counts,
            "vocab": self.vocab,
            "train_history": self.train_history,
            "folder_keywords": self.folder_keywords,
        }
        MODEL_META_PATH.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    def load_or_train(self) -> bool:
        if MODEL_PATH.exists() and MODEL_META_PATH.exists():
            try:
                meta = json.loads(MODEL_META_PATH.read_text(encoding="utf-8"))
                weights = np.load(MODEL_PATH)
                self.class_names = meta["class_names"]
                self.class_paths = meta["class_paths"]
                self.folder_sample_counts = meta.get("folder_sample_counts", {})
                self.vocab = meta["vocab"]
                self.train_history = meta.get("train_history", {"loss": [], "acc": []})
                self.folder_keywords = meta.get("folder_keywords", {})
                self.idf = weights["idf"]
                self.W1 = weights["W1"]
                self.b1 = weights["b1"]
                self.W2 = weights["W2"]
                self.b2 = weights["b2"]
                return True
            except Exception:
                pass
        self.train_from_desktop()
        return True

    def _explain_prediction(self, doc: ExtractedDoc, target_folder: str) -> Tuple[str, List[str]]:
        haystack = f"{doc.name} {doc.body_text}".lower()
        priors = FOLDER_DOMAIN_PRIORS.get(target_folder, []) + self.folder_keywords.get(target_folder, [])
        hits: List[str] = []
        seen = set()
        for kw in priors:
            k = kw.strip()
            if len(k) < 2:
                continue
            kl = k.lower()
            if kl in haystack and kl not in seen:
                # Skip overly generic 2-char n-grams if a longer match exists
                hits.append(k)
                seen.add(kl)
            if len(hits) >= 4:
                break

        if doc.file_kind == "image" and doc.visual_tags:
            tag_str = " / ".join(doc.visual_tags[:2])
            if hits:
                return f"视觉({tag_str}) + 命中「{'、'.join(hits[:2])}」", hits
            return f"视觉感知：{tag_str}", hits

        if hits:
            source_hint = "正文识别" if any(h.lower() in doc.body_text.lower() for h in hits) else "名称语义"
            return f"{source_hint}：「{'」「'.join(hits[:3])}」", hits

        if doc.body_text:
            return f"内容摘要：{doc.summary_snippet[:36]}...", []
        return f"文件类型特征：{doc.ext or '常规文件'}", []

    def predict(self, file_path: str | Path, top_k: int = 3) -> PredictionResult:
        if self.W1 is None:
            self.load_or_train()
        doc = extract_document(file_path)
        sample_text = self._build_sample_text(doc.name, doc.body_text)
        X = self._featurize_texts([(sample_text, doc.ext, doc.visual_tags)])

        h1 = np.maximum(0.0, X @ self.W1 + self.b1)
        logits = h1 @ self.W2 + self.b2
        # Mild temperature scaling for crisp yet calibrated probabilities
        logits = logits / 1.15
        logits -= np.max(logits, axis=1, keepdims=True)
        exp_l = np.exp(logits)
        probs = (exp_l / np.sum(exp_l, axis=1, keepdims=True))[0]

        order = np.argsort(probs)[::-1]
        haystack = f"{doc.name} {doc.body_text[:1200]}".lower()
        name_low = doc.name.lower()
        p_obj = Path(file_path)
        file_size = p_obj.stat().st_size if p_obj.exists() else 0

        # ---- 1. Semantic intent & general desktop rules ----
        intent = "move"
        intent_note = ""
        forced_folder: Optional[str] = None
        forced_reason: Optional[str] = None

        # A) Empty / obsolete drafts -> suggest cleaning
        if (file_size == 0 and doc.ext in {".docx", ".doc", ".txt"}) or any(
            k in name_low for k in ("废弃", "作废", "草稿_旧")
        ):
            intent = "clean"
            intent_note = "🗑️ 空文件/历史废弃（建议清理）"
            forced_reason = "0字节空白文档" if file_size == 0 else "历史废弃文件"
        # B) Intentionally pinned / credential / utility desktop items -> keep on desktop
        elif any(
            k in name_low
            for k in (
                "密码", "密钥", "password", "secret", "token", "网址",
                "壁纸", "wallpaper", "portable", "geek.exe", "tinytask",
            )
        ):
            intent = "keep"
            if any(k in name_low for k in ("geek", "tinytask", "portable")):
                intent_note = "📌 常用工具/安装包（无需移动）"
                forced_reason = "桌面常用绿色工具或待处理安装包"
            else:
                intent_note = "📌 刻意留桌使用（无需整理）"
                forced_reason = "常驻桌面取用配置或壁纸素材"
        # C) High-precision semantic overrides for ambiguous docs
        elif any(k in name_low for k in ("试卷", "期末考试", "真题")):
            forced_folder = "试卷"
            forced_reason = "语义识别：历年期末试卷/真题"
        elif any(k in name_low for k in (".ms14", ".ms9", "触发器", "数字逻辑")):
            forced_folder = "数字逻辑实验"
            forced_reason = "电路仿真工程：Multisim 数字逻辑实验"
        elif any(k in name_low for k in ("假条", "请假", "证明")):
            forced_folder = "假条与证明"
            forced_reason = "证明材料归档：假条与日常证明"
        elif any(k in name_low for k in ("申请表", "申请书", "合同")):
            forced_folder = "申请表"
            forced_reason = "合同/申请类文档"

        boosted = probs.copy()
        for idx in range(len(self.class_names)):
            cname = self.class_names[idx]
            if forced_folder and cname == forced_folder:
                boosted[idx] += 2.5
                continue
            clow = cname.lower()
            if clow in haystack:
                boosted[idx] += 0.65
            else:
                priors = FOLDER_DOMAIN_PRIORS.get(cname, [])
                hit_cnt = sum(1 for kw in priors if len(kw) >= 2 and kw.lower() in haystack)
                if hit_cnt > 0:
                    boosted[idx] += min(0.45, hit_cnt * 0.14)

        boosted /= float(np.sum(boosted)) or 1.0
        order = np.argsort(boosted)[::-1][:top_k]

        candidates: List[CandidateFolder] = []
        for idx in order:
            cname = self.class_names[int(idx)]
            candidates.append(
                CandidateFolder(
                    folder_name=cname,
                    folder_path=self.class_paths.get(cname, str(self.desktop_dir / cname)),
                    probability=float(boosted[int(idx)]),
                )
            )

        best_name = candidates[0].folder_name if candidates else ""
        # Low-confidence standalone guard: if model isn't sure and no forced match, keep on desktop
        if intent == "move" and not forced_folder and candidates and candidates[0].probability < 0.34:
            intent = "keep"
            intent_note = "📌 关联度较低（建议保留桌面）"

        if forced_reason:
            reason = forced_reason
            hits = []
        else:
            reason, hits = self._explain_prediction(doc, best_name)
        return PredictionResult(
            doc=doc,
            top_candidates=candidates,
            reason=reason,
            matched_terms=hits,
            intent=intent,
            intent_note=intent_note,
        )

    def record_feedback(self, doc: ExtractedDoc, chosen_folder: str) -> None:
        try:
            items = []
            if FEEDBACK_PATH.exists():
                items = json.loads(FEEDBACK_PATH.read_text(encoding="utf-8"))
            items.append(
                {
                    "folder_name": chosen_folder,
                    "text": self._build_sample_text(doc.name, doc.body_text),
                    "ext": doc.ext,
                    "visual_tags": doc.visual_tags,
                }
            )
            FEEDBACK_PATH.write_text(json.dumps(items[-200:], ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
