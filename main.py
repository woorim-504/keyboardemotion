from __future__ import annotations

import json
import math
import os
import queue
import re
import sqlite3
import sys
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

import tkinter as tk
from tkinter import messagebox, ttk

try:
    from pynput import keyboard
except ImportError:  # pragma: no cover - shown in GUI when possible
    keyboard = None

APP_NAME = "하루 감정 고양이"
DATA_DIR = Path(__file__).resolve().parent / "data"
DB_PATH = DATA_DIR / "mood_log.sqlite3"
CONFIG_PATH = DATA_DIR / "config.json"

KOREAN_TOKEN_RE = re.compile(r"[\uac00-\ud7a3A-Za-z0-9]{2,}")
SENTENCE_ENDINGS = {".", "?", "!", "\n"}
FLUSH_SECONDS = 2
MAX_BUFFER_CHARS = 120

CHOSEONG = [
    "\u3131", "\u3132", "\u3134", "\u3137", "\u3138", "\u3139", "\u3141", "\u3142", "\u3143",
    "\u3145", "\u3146", "\u3147", "\u3148", "\u3149", "\u314a", "\u314b", "\u314c", "\u314d", "\u314e",
]
JUNGSEONG = [
    "\u314f", "\u3150", "\u3151", "\u3152", "\u3153", "\u3154", "\u3155", "\u3156", "\u3157", "\u3158",
    "\u3159", "\u315a", "\u315b", "\u315c", "\u315d", "\u315e", "\u315f", "\u3160", "\u3161", "\u3162",
    "\u3163",
]
JONGSEONG = [
    "", "\u3131", "\u3132", "\u3133", "\u3134", "\u3135", "\u3136", "\u3137", "\u3139", "\u313a",
    "\u313b", "\u313c", "\u313d", "\u313e", "\u313f", "\u3140", "\u3141", "\u3142", "\u3144", "\u3145",
    "\u3146", "\u3147", "\u3148", "\u314a", "\u314b", "\u314c", "\u314d", "\u314e",
]
INITIAL_INDEX = {jamo: index for index, jamo in enumerate(CHOSEONG)}
VOWEL_INDEX = {jamo: index for index, jamo in enumerate(JUNGSEONG)}
FINAL_INDEX = {jamo: index for index, jamo in enumerate(JONGSEONG) if jamo}
TWO_BEOL_KEYMAP = {
    "r": "\u3131", "R": "\u3132", "s": "\u3134", "e": "\u3137", "E": "\u3138", "f": "\u3139",
    "a": "\u3141", "q": "\u3142", "Q": "\u3143", "t": "\u3145", "T": "\u3146", "d": "\u3147",
    "w": "\u3148", "W": "\u3149", "c": "\u314a", "z": "\u314b", "x": "\u314c", "v": "\u314d",
    "g": "\u314e", "k": "\u314f", "o": "\u3150", "i": "\u3151", "O": "\u3152", "j": "\u3153",
    "p": "\u3154", "u": "\u3155", "P": "\u3156", "h": "\u3157", "y": "\u315b", "n": "\u315c",
    "b": "\u3160", "m": "\u3161", "l": "\u3163",
}
COMPOUND_VOWELS = {
    ("\u3157", "\u314f"): "\u3158", ("\u3157", "\u3150"): "\u3159", ("\u3157", "\u3163"): "\u315a",
    ("\u315c", "\u3153"): "\u315d", ("\u315c", "\u3154"): "\u315e", ("\u315c", "\u3163"): "\u315f",
    ("\u3161", "\u3163"): "\u3162",
}
COMPOUND_FINALS = {
    ("\u3131", "\u3145"): "\u3133", ("\u3134", "\u3148"): "\u3135", ("\u3134", "\u314e"): "\u3136",
    ("\u3139", "\u3131"): "\u313a", ("\u3139", "\u3141"): "\u313b", ("\u3139", "\u3142"): "\u313c",
    ("\u3139", "\u3145"): "\u313d", ("\u3139", "\u314c"): "\u313e", ("\u3139", "\u314d"): "\u313f",
    ("\u3139", "\u314e"): "\u3140", ("\u3142", "\u3145"): "\u3144",
}
SPLIT_FINALS = {compound: pair for pair, compound in COMPOUND_FINALS.items()}

DEFAULT_CONFIG = {
    "recording": True,
    "use_kote": False,
    "privacy_mode": True,
    "ignored_window_keywords": [
        "password",
        "비밀번호",
        "login",
        "로그인",
        "bank",
        "은행",
        "card",
        "카드",
        "인증",
    ],
}

STOPWORDS = {
    "그리고", "그래서", "하지만", "아니", "오늘", "내일", "어제", "정말", "너무", "많이",
    "조금", "그냥", "이거", "저거", "그거", "하는", "하면", "해서", "했다", "있다",
    "없는", "같은", "이번", "저번", "나는", "내가", "제가", "우리", "너는", "너무나",
    "ㅋㅋ", "ㅎㅎ", "ㅠㅠ", "ㅜㅜ",
}

POSITIVE_WORDS = {
    "좋아": 1.0, "좋다": 1.0, "행복": 1.2, "기쁨": 1.1, "기쁘": 1.0, "감사": 1.0,
    "고마": 1.0, "편안": 0.9, "안심": 0.9, "재밌": 0.9, "즐겁": 1.0, "신나": 1.0,
    "뿌듯": 1.0, "성공": 0.9, "괜찮": 0.7, "사랑": 1.0, "웃": 0.6, "최고": 1.0,
    "기대": 0.7, "만족": 1.0, "희망": 0.9,
}

NEGATIVE_WORDS = {
    "힘들": -1.0, "지침": -1.0, "피곤": -0.8, "슬픔": -1.0, "슬프": -1.0,
    "화남": -1.1, "분노": -1.2, "짜증": -1.0, "불안": -0.9, "걱정": -0.8,
    "무섭": -0.9, "공포": -1.1, "실망": -0.9, "안타깝": -0.7, "후회": -0.8,
    "죄책": -0.9, "우울": -1.1, "싫": -0.9, "미워": -1.0, "혐오": -1.2,
    "절망": -1.3, "부담": -0.8, "귀찮": -0.7, "한심": -0.9, "패배": -1.0,
    "안좋": -1.0, "별로": -0.7, "스트레스": -1.0, "멘붕": -1.0, "짜증나": -1.0,
}

POSITIVE_PHRASES = {
    "기분 좋": 1.2, "잘했다": 1.0, "잘 했": 1.0, "할 수 있": 0.8, "괜찮아": 0.8,
}

NEGATIVE_PHRASES = {
    "기분 안 좋": -1.3, "기분이 안 좋": -1.3, "안 좋아": -1.1, "안좋": -1.1,
    "죽겠다": -1.1, "힘들다": -1.0, "너무 힘들": -1.2, "불안하": -1.0,
}

KOTE_VALENCE = {
    "환영/호의": 0.9, "감동/감탄": 0.9, "고마움": 0.9, "존경": 0.8, "기대감": 0.7,
    "뿌듯함": 0.9, "편안/쾌적": 0.8, "신기함/관심": 0.5, "아껴주는": 0.8,
    "즐거움/신남": 1.0, "깨달음": 0.4, "흐뭇함(귀여움/예쁨)": 0.9, "행복": 1.0,
    "기쁨": 1.0, "안심/신뢰": 0.8, "놀람": 0.1, "없음": 0.0,
    "불평/불만": -0.7, "지긋지긋": -0.8, "슬픔": -0.9, "화남/분노": -1.0,
    "우쭐댐/무시함": -0.5, "안타까움/실망": -0.8, "의심/불신": -0.7,
    "부끄러움": -0.4, "공포/무서움": -0.9, "절망": -1.0, "한심함": -0.8,
    "역겨움/징그러움": -0.9, "짜증": -0.9, "어이없음": -0.6, "패배/자기혐오": -1.0,
    "귀찮음": -0.6, "힘듦/지침": -0.9, "죄책감": -0.8, "증오/혐오": -1.0,
    "당황/난처": -0.5, "경악": -0.5, "부담/안_내킴": -0.7, "서러움": -0.9,
    "재미없음": -0.5, "불쌍함/연민": -0.4, "불안/걱정": -0.8, "비장함": -0.1,
}


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def today_key() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(exist_ok=True)


class ConfigStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        ensure_data_dir()
        self.data = DEFAULT_CONFIG | self._load()

    def _load(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def save(self) -> None:
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def set(self, key: str, value) -> None:
        self.data[key] = value
        self.save()


class MoodDatabase:
    def __init__(self, db_path: Path) -> None:
        ensure_data_dir()
        self.db_path = db_path
        self.lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=15)

    def _init_db(self) -> None:
        with self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    day TEXT NOT NULL,
                    text TEXT NOT NULL
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_entries_day ON entries(day)")

    def add_text(self, text: str) -> None:
        text = prepare_analysis_text(text)
        if len(text) < 2:
            return
        with self.lock, self._connect() as con:
            con.execute(
                "INSERT INTO entries(created_at, day, text) VALUES (?, ?, ?)",
                (now_iso(), today_key(), text),
            )

    def get_texts(self, day: str | None = None) -> list[str]:
        target = day or today_key()
        with self.lock, self._connect() as con:
            rows = con.execute("SELECT text FROM entries WHERE day = ? ORDER BY id", (target,)).fetchall()
        return [prepare_analysis_text(row[0]) for row in rows]

    def get_recent_entries(self, limit: int = 12) -> list[tuple[str, str]]:
        with self.lock, self._connect() as con:
            rows = con.execute(
                "SELECT created_at, text FROM entries WHERE day = ? ORDER BY id DESC LIMIT ?",
                (today_key(), limit),
            ).fetchall()
        return [(row[0], prepare_analysis_text(row[1])) for row in rows]

    def delete_today(self) -> None:
        with self.lock, self._connect() as con:
            con.execute("DELETE FROM entries WHERE day = ?", (today_key(),))


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def compose_hangul(initial: str | None, vowel: str | None, final: str | None = None) -> str:
    if initial and vowel and initial in INITIAL_INDEX and vowel in VOWEL_INDEX:
        final_index = FINAL_INDEX.get(final or "", 0)
        codepoint = 0xAC00 + (INITIAL_INDEX[initial] * 21 + VOWEL_INDEX[vowel]) * 28 + final_index
        return chr(codepoint)
    return "".join(part for part in (initial, vowel, final) if part)


def qwerty_to_hangul(text: str) -> str:
    result: list[str] = []
    initial: str | None = None
    vowel: str | None = None
    final: str | None = None

    def flush() -> None:
        nonlocal initial, vowel, final
        if initial or vowel or final:
            result.append(compose_hangul(initial, vowel, final))
        initial = vowel = final = None

    for char in text:
        jamo = TWO_BEOL_KEYMAP.get(char)
        if not jamo:
            flush()
            result.append(char)
            continue
        is_vowel = jamo in VOWEL_INDEX
        if is_vowel:
            if initial is None:
                if vowel and (vowel, jamo) in COMPOUND_VOWELS:
                    vowel = COMPOUND_VOWELS[(vowel, jamo)]
                else:
                    flush()
                    vowel = jamo
            elif vowel is None:
                vowel = jamo
            elif final is None:
                if (vowel, jamo) in COMPOUND_VOWELS:
                    vowel = COMPOUND_VOWELS[(vowel, jamo)]
                else:
                    flush()
                    vowel = jamo
            else:
                if final in SPLIT_FINALS:
                    first, second = SPLIT_FINALS[final]
                    result.append(compose_hangul(initial, vowel, first))
                    initial, vowel, final = second, jamo, None
                else:
                    previous_final = final
                    result.append(compose_hangul(initial, vowel))
                    initial, vowel, final = previous_final, jamo, None
        else:
            if initial is None:
                initial = jamo
            elif vowel is None:
                flush()
                initial = jamo
            elif final is None and jamo in FINAL_INDEX:
                final = jamo
            elif final and (final, jamo) in COMPOUND_FINALS:
                final = COMPOUND_FINALS[(final, jamo)]
            else:
                flush()
                initial = jamo
    flush()
    return "".join(result)


def prepare_analysis_text(text: str) -> str:
    text = normalize_text(text)
    if not text:
        return ""
    converted = qwerty_to_hangul(text)
    original_korean = len(re.findall(r"[\uac00-\ud7a3]", text))
    converted_korean = len(re.findall(r"[\uac00-\ud7a3]", converted))
    if converted_korean > original_korean:
        return normalize_text(converted)
    return text


def normalize_token_phrases(text: str) -> str:
    return re.sub(r"\b(안|않|못)\s+([\uac00-\ud7a3]{2,})", r"\1\2", text)


def tokenize(text: str) -> list[str]:
    text = normalize_token_phrases(prepare_analysis_text(text))
    tokens = [token.lower() for token in KOREAN_TOKEN_RE.findall(text)]
    return [token for token in tokens if token not in STOPWORDS and len(token) >= 2]


def simple_tfidf(texts: list[str], top_n: int = 12) -> list[tuple[str, float]]:
    docs = [tokenize(text) for text in texts if text.strip()]
    if not docs:
        return []
    try:
        from sklearn.feature_extraction.text import TfidfVectorizer

        joined = [" ".join(doc) for doc in docs]
        vectorizer = TfidfVectorizer(token_pattern=r"(?u)\b\w+\b", max_features=250)
        matrix = vectorizer.fit_transform(joined)
        scores = matrix.sum(axis=0).A1
        names = vectorizer.get_feature_names_out()
        pairs = sorted(zip(names, scores), key=lambda item: item[1], reverse=True)
        return [(word, round(float(score), 3)) for word, score in pairs[:top_n]]
    except Exception:
        tf = Counter(token for doc in docs for token in doc)
        df = Counter(token for doc in docs for token in set(doc))
        total_docs = len(docs)
        scored = []
        for word, count in tf.items():
            idf = math.log((total_docs + 1) / (df[word] + 1)) + 1
            scored.append((word, count * idf))
        return [(word, round(score, 3)) for word, score in sorted(scored, key=lambda item: item[1], reverse=True)[:top_n]]


@dataclass
class EmotionResult:
    mood_percent: int
    label_scores: list[tuple[str, float]]
    engine: str


class EmotionAnalyzer:
    def __init__(self, config: ConfigStore) -> None:
        self.config = config
        self._pipeline = None
        self._pipeline_error: str | None = None
        self._loading = False

    def analyze(self, texts: list[str]) -> EmotionResult:
        text = " ".join(texts)[-3500:]
        if not text.strip():
            return EmotionResult(50, [], "대기 중")
        if self.config.data.get("use_kote"):
            result = self._analyze_kote(text)
            if result:
                return result
        return self._analyze_lexicon(text)

    def _analyze_kote(self, text: str) -> EmotionResult | None:
        if self._pipeline is None and not self._loading and not self._pipeline_error:
            self._loading = True
            threading.Thread(target=self._load_kote, daemon=True).start()
        if self._pipeline is None:
            engine = "KOTE 로딩 중" if not self._pipeline_error else f"내장 사전 ({self._pipeline_error})"
            fallback = self._analyze_lexicon(text)
            fallback.engine = engine
            return fallback
        try:
            predictions = self._pipeline(text[:512])
            if predictions and isinstance(predictions[0], list):
                predictions = predictions[0]
            pairs = []
            valence_sum = 0.0
            weight_sum = 0.0
            for item in predictions:
                label = item.get("label", "")
                score = float(item.get("score", 0.0))
                if score < 0.08:
                    continue
                pairs.append((label, score))
                valence_sum += KOTE_VALENCE.get(label, 0.0) * score
                weight_sum += score
            mood = int(round(50 + 50 * (valence_sum / max(weight_sum, 0.001))))
            return EmotionResult(max(0, min(100, mood)), pairs[:8], "KOTE")
        except Exception as exc:
            self._pipeline_error = exc.__class__.__name__
            return None

    def _load_kote(self) -> None:
        try:
            from transformers import AutoModelForSequenceClassification, AutoTokenizer, TextClassificationPipeline

            model_name = "searle-j/kote_for_easygoing_people"
            tokenizer = AutoTokenizer.from_pretrained(model_name)
            model = AutoModelForSequenceClassification.from_pretrained(model_name)
            self._pipeline = TextClassificationPipeline(
                model=model,
                tokenizer=tokenizer,
                device=-1,
                top_k=None,
                function_to_apply="sigmoid",
            )
        except Exception as exc:
            self._pipeline_error = exc.__class__.__name__
        finally:
            self._loading = False

    def _analyze_lexicon(self, text: str) -> EmotionResult:
        text = prepare_analysis_text(text)
        tokens = tokenize(text)
        scores = Counter()
        total = 0.0
        for phrase, weight in POSITIVE_PHRASES.items():
            hits = text.count(phrase)
            if hits:
                scores["긍정"] += abs(weight) * hits
                total += weight * hits
        for phrase, weight in NEGATIVE_PHRASES.items():
            hits = text.count(phrase)
            if hits:
                scores["부정"] += abs(weight) * hits
                total += weight * hits
        for token in tokens:
            for word, weight in POSITIVE_WORDS.items():
                if word in token and ("안" in token[: token.find(word)] or "싫" in token):
                    continue
                if re.search(rf"(안|않|못)\s*.{{0,3}}{re.escape(word)}", text):
                    continue
                if word in token:
                    scores["긍정"] += abs(weight)
                    total += weight
            for word, weight in NEGATIVE_WORDS.items():
                if word in token:
                    scores["부정"] += abs(weight)
                    total += weight
        mood = int(round(50 + 28 * math.tanh(total / 5)))
        labels = scores.most_common()
        if not labels:
            labels = [("중립", 1.0)]
        return EmotionResult(max(0, min(100, mood)), [(k, round(v, 3)) for k, v in labels], "내장 한국어 감정 사전")


class KeyboardRecorder:
    def __init__(self, db: MoodDatabase, config: ConfigStore, event_queue: queue.Queue[str]) -> None:
        self.db = db
        self.config = config
        self.event_queue = event_queue
        self.buffer: list[str] = []
        self.last_input_at = time.time()
        self.listener = None
        self.running = False
        self.lock = threading.Lock()

    def start(self) -> None:
        if keyboard is None:
            self.event_queue.put("pynput이 설치되어 있지 않습니다. pip install -r requirements.txt 를 실행하세요.")
            return
        self.running = True
        self.listener = keyboard.Listener(on_press=self._on_press)
        self.listener.daemon = True
        self.listener.start()
        threading.Thread(target=self._flush_loop, daemon=True).start()

    def stop(self) -> None:
        self.running = False
        self.flush()
        if self.listener:
            self.listener.stop()

    def _on_press(self, key) -> None:
        if not self.config.data.get("recording", True):
            return
        if self.config.data.get("privacy_mode", True) and self._should_ignore_active_window():
            return
        char = self._key_to_text(key)
        if char is None:
            return
        should_flush = False
        with self.lock:
            if char == "\b":
                if self.buffer:
                    self.buffer.pop()
            else:
                self.buffer.append(char)
                self.last_input_at = time.time()
            if char in SENTENCE_ENDINGS or len(self.buffer) >= MAX_BUFFER_CHARS:
                should_flush = True
        self.event_queue.put("typing")
        if should_flush:
            self.flush()

    def _key_to_text(self, key) -> str | None:
        if hasattr(key, "char") and key.char:
            return key.char
        if key == keyboard.Key.space:
            return " "
        if key == keyboard.Key.enter:
            return "\n"
        if key == keyboard.Key.backspace:
            return "\b"
        if key == keyboard.Key.tab:
            return " "
        return None

    def _flush_loop(self) -> None:
        while self.running:
            time.sleep(1)
            if time.time() - self.last_input_at >= FLUSH_SECONDS:
                self.flush()

    def flush(self) -> None:
        with self.lock:
            text = "".join(self.buffer)
            self.buffer.clear()
        if normalize_text(text):
            self.db.add_text(text)
            self.event_queue.put("updated")

    def preview_buffer(self) -> str:
        with self.lock:
            return prepare_analysis_text("".join(self.buffer))[-120:]

    def _should_ignore_active_window(self) -> bool:
        title = get_active_window_title().lower()
        if not title:
            return False
        return any(keyword.lower() in title for keyword in self.config.data.get("ignored_window_keywords", []))


def get_active_window_title() -> str:
    if os.name != "nt":
        return ""
    try:
        import ctypes

        hwnd = ctypes.windll.user32.GetForegroundWindow()
        length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
        buff = ctypes.create_unicode_buffer(length + 1)
        ctypes.windll.user32.GetWindowTextW(hwnd, buff, length + 1)
        return buff.value or ""
    except Exception:
        return ""


class CatWidget(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_NAME)
        self.config_store = ConfigStore(CONFIG_PATH)
        self.db = MoodDatabase(DB_PATH)
        self.events: queue.Queue[str] = queue.Queue()
        self.analyzer = EmotionAnalyzer(self.config_store)
        self.recorder = KeyboardRecorder(self.db, self.config_store, self.events)
        self.dashboard: tk.Toplevel | None = None
        self.drag_start = (0, 0)
        self.cat_phase = 0
        self._setup_window()
        self._build_cat()
        self.recorder.start()
        self.after(120, self._animate)
        self.after(800, self._poll_events)
        self.after(2000, self._auto_refresh_dashboard)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _setup_window(self) -> None:
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        try:
            self.attributes("-transparentcolor", "#ff00ff")
        except tk.TclError:
            pass
        self.configure(bg="#ff00ff")
        width, height = 174, 166
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        self.geometry(f"{width}x{height}+24+{screen_h - height - 54}")

    def _build_cat(self) -> None:
        self.canvas = tk.Canvas(self, width=174, height=166, bg="#ff00ff", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self._drag_start)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.canvas.bind("<ButtonRelease-1>", lambda _event: self.open_dashboard())
        self.canvas.bind("<Button-3>", lambda _event: self.toggle_recording())
        self._draw_cat()

    def _live_texts(self) -> list[str]:
        texts = self.db.get_texts()
        preview = self.recorder.preview_buffer()
        if preview:
            texts.append(preview)
        return texts

    def _today_word(self, texts: list[str]) -> str:
        words = simple_tfidf(texts, top_n=8)
        if not words:
            return "기록대기"
        for word, _score in words:
            if any(key in word for key in POSITIVE_WORDS) or any(key in word for key in NEGATIVE_WORDS):
                return word
        return words[0][0]

    def _draw_cat(self) -> None:
        self.canvas.delete("all")
        recording = self.config_store.data.get("recording", True)
        live_texts = self._live_texts()
        mood = self.analyzer.analyze(live_texts).mood_percent
        today_word = self._today_word(live_texts)
        if mood >= 66:
            body = "#ffd8a8"
            eye_shape = "happy"
            mouth_shape = "smile"
        elif mood >= 48:
            body = "#d8e7ff"
            eye_shape = "calm"
            mouth_shape = "neutral"
        else:
            body = "#d9d2ff"
            eye_shape = "tired"
            mouth_shape = "sad"
        shadow = "#000000"
        self.canvas.create_oval(28, 94, 132, 124, fill=shadow, outline="", stipple="gray25")
        self.canvas.create_oval(35, 34, 123, 116, fill=body, outline="#5a4638", width=2)
        self.canvas.create_polygon(45, 47, 55, 16, 72, 43, fill=body, outline="#5a4638", width=2)
        self.canvas.create_polygon(88, 43, 105, 16, 115, 47, fill=body, outline="#5a4638", width=2)
        self.canvas.create_polygon(52, 44, 57, 27, 67, 42, fill="#ffb3bd", outline="")
        self.canvas.create_polygon(93, 42, 103, 27, 108, 44, fill="#ffb3bd", outline="")
        blink = self.cat_phase % 24 in (0, 1)
        if blink:
            self.canvas.create_line(61, 67, 73, 67, fill="#3f352e", width=3)
            self.canvas.create_line(88, 67, 100, 67, fill="#3f352e", width=3)
        elif eye_shape == "happy":
            self.canvas.create_arc(58, 58, 75, 75, start=200, extent=140, style="arc", outline="#3f352e", width=3)
            self.canvas.create_arc(86, 58, 103, 75, start=200, extent=140, style="arc", outline="#3f352e", width=3)
        elif eye_shape == "tired":
            self.canvas.create_line(60, 65, 74, 69, fill="#3f352e", width=3)
            self.canvas.create_line(88, 69, 102, 65, fill="#3f352e", width=3)
        else:
            self.canvas.create_oval(61, 61, 73, 73, fill="#3f352e", outline="")
            self.canvas.create_oval(88, 61, 100, 73, fill="#3f352e", outline="")
            self.canvas.create_oval(66, 63, 69, 66, fill="white", outline="")
            self.canvas.create_oval(93, 63, 96, 66, fill="white", outline="")
        self.canvas.create_polygon(78, 74, 84, 74, 81, 79, fill="#e36a7a", outline="")
        if mouth_shape == "smile":
            self.canvas.create_arc(67, 75, 95, 94, start=205, extent=130, style="arc", outline="#3f352e", width=2)
        elif mouth_shape == "sad":
            self.canvas.create_arc(70, 82, 92, 98, start=25, extent=130, style="arc", outline="#3f352e", width=2)
        else:
            self.canvas.create_line(74, 86, 88, 86, fill="#3f352e", width=2)
        tail_offset = 3 if self.cat_phase % 10 < 5 else -2
        self.canvas.create_arc(113, 75 + tail_offset, 155, 118 + tail_offset, start=275, extent=215, style="arc", outline="#5a4638", width=8)
        badge_color = "#35c26b" if recording else "#ff6961"
        self.canvas.create_oval(18, 18, 44, 44, fill=badge_color, outline="white", width=3)
        self.canvas.create_text(31, 31, text="●" if recording else "Ⅱ", fill="white", font=("Segoe UI", 10, "bold"))
        self.canvas.create_rectangle(34, 2, 124, 23, fill="#1f2937", outline="", width=0)
        self.canvas.create_text(79, 13, text=f"기분 {mood}%", fill="white", font=("Malgun Gothic", 9, "bold"))
        self.canvas.create_rectangle(22, 128, 152, 158, fill="#1f2937", outline="", width=0)
        self.canvas.create_text(87, 139, text="오늘의 단어", fill="#f9fafb", font=("Malgun Gothic", 8, "bold"))
        self.canvas.create_text(87, 151, text=today_word[:12], fill="#ffd166", font=("Malgun Gothic", 9, "bold"))

    def _animate(self) -> None:
        self.cat_phase += 1
        self._draw_cat()
        self.after(450, self._animate)

    def _drag_start(self, event) -> None:
        self.drag_start = (event.x, event.y)

    def _drag_move(self, event) -> None:
        x = self.winfo_x() + event.x - self.drag_start[0]
        y = self.winfo_y() + event.y - self.drag_start[1]
        self.geometry(f"+{x}+{y}")

    def _poll_events(self) -> None:
        changed = False
        while not self.events.empty():
            item = self.events.get_nowait()
            changed = changed or item in {"updated", "typing"}
        if changed:
            self._draw_cat()
            if self.dashboard and self.dashboard.winfo_exists():
                self.refresh_dashboard()
        self.after(800, self._poll_events)

    def _auto_refresh_dashboard(self) -> None:
        if self.dashboard and self.dashboard.winfo_exists():
            self.refresh_dashboard()
        self.after(2000, self._auto_refresh_dashboard)

    def toggle_recording(self) -> None:
        current = self.config_store.data.get("recording", True)
        self.config_store.set("recording", not current)
        if not current:
            self.recorder.last_input_at = time.time()
        else:
            self.recorder.flush()
        self._draw_cat()
        self.refresh_dashboard()

    def open_dashboard(self) -> None:
        if self.dashboard and self.dashboard.winfo_exists():
            self.dashboard.lift()
            self.refresh_dashboard()
            return
        self.dashboard = tk.Toplevel(self)
        self.dashboard.title(APP_NAME)
        self.dashboard.geometry("680x760")
        self.dashboard.minsize(560, 680)
        self.dashboard.configure(bg="#f7f4ee")
        self.dashboard.protocol("WM_DELETE_WINDOW", self.dashboard.withdraw)
        self._build_dashboard()
        self.refresh_dashboard()

    def _build_dashboard(self) -> None:
        assert self.dashboard is not None
        style = ttk.Style(self.dashboard)
        style.theme_use("clam")
        style.configure("TFrame", background="#f7f4ee")
        style.configure("Card.TFrame", background="#ffffff", relief="flat")
        style.configure("TLabel", background="#f7f4ee", foreground="#222222", font=("Malgun Gothic", 10))
        style.configure("Title.TLabel", background="#f7f4ee", foreground="#171717", font=("Malgun Gothic", 18, "bold"))
        style.configure("Card.TLabel", background="#ffffff", foreground="#222222", font=("Malgun Gothic", 10))
        style.configure("Big.TLabel", background="#ffffff", foreground="#171717", font=("Segoe UI", 34, "bold"))
        style.configure("Accent.TButton", font=("Malgun Gothic", 10, "bold"))

        root = ttk.Frame(self.dashboard, padding=22)
        root.pack(fill="both", expand=True)

        header = ttk.Frame(root)
        header.pack(fill="x")
        ttk.Label(header, text="오늘의 마음 로그", style="Title.TLabel").pack(side="left")
        self.status_label = ttk.Label(header, text="")
        self.status_label.pack(side="right")

        card = ttk.Frame(root, style="Card.TFrame", padding=18)
        card.pack(fill="x", pady=(18, 12))
        self.mood_label = ttk.Label(card, text="50%", style="Big.TLabel")
        self.mood_label.pack(side="left")
        self.summary_label = ttk.Label(card, text="", style="Card.TLabel", wraplength=390, justify="left")
        self.summary_label.pack(side="left", padx=20, fill="x", expand=True)

        words_card = ttk.Frame(root, style="Card.TFrame", padding=18)
        words_card.pack(fill="both", expand=True, pady=12)
        ttk.Label(words_card, text="주요 단어 TF-IDF", style="Card.TLabel", font=("Malgun Gothic", 12, "bold")).pack(anchor="w")
        self.words_box = tk.Text(words_card, height=8, bg="#ffffff", fg="#222222", relief="flat", font=("Malgun Gothic", 11), wrap="word")
        self.words_box.pack(fill="both", expand=True, pady=(10, 0))
        self.words_box.configure(state="disabled")

        emotions_card = ttk.Frame(root, style="Card.TFrame", padding=18)
        emotions_card.pack(fill="x", pady=12)
        ttk.Label(emotions_card, text="감정 신호", style="Card.TLabel", font=("Malgun Gothic", 12, "bold")).pack(anchor="w")
        self.emotions_label = ttk.Label(emotions_card, text="", style="Card.TLabel", wraplength=540, justify="left")
        self.emotions_label.pack(anchor="w", pady=(8, 0))

        recent_card = ttk.Frame(root, style="Card.TFrame", padding=18)
        recent_card.pack(fill="both", expand=True, pady=12)
        ttk.Label(recent_card, text="최근 입력 기록", style="Card.TLabel", font=("Malgun Gothic", 12, "bold")).pack(anchor="w")
        self.live_buffer_label = ttk.Label(recent_card, text="", style="Card.TLabel", wraplength=600, justify="left")
        self.live_buffer_label.pack(anchor="w", fill="x", pady=(8, 6))
        self.recent_box = tk.Text(recent_card, height=8, bg="#ffffff", fg="#222222", relief="flat", font=("Malgun Gothic", 10), wrap="word")
        self.recent_box.pack(fill="both", expand=True)
        self.recent_box.configure(state="disabled")

        controls = ttk.Frame(root)
        controls.pack(fill="x", pady=(14, 0))
        self.record_button = ttk.Button(controls, text="", style="Accent.TButton", command=self.toggle_recording)
        self.record_button.pack(side="left")
        self.kote_var = tk.BooleanVar(value=bool(self.config_store.data.get("use_kote")))
        ttk.Checkbutton(controls, text="KOTE 모델 사용", variable=self.kote_var, command=self._toggle_kote).pack(side="left", padx=12)
        self.privacy_var = tk.BooleanVar(value=bool(self.config_store.data.get("privacy_mode")))
        ttk.Checkbutton(controls, text="민감 앱 제외", variable=self.privacy_var, command=self._toggle_privacy).pack(side="left")
        ttk.Button(controls, text="오늘 기록 삭제", command=self._delete_today).pack(side="right")

    def refresh_dashboard(self) -> None:
        if not self.dashboard or not self.dashboard.winfo_exists():
            return
        stored_texts = self.db.get_texts()
        buffer_preview = self.recorder.preview_buffer()
        texts = stored_texts + ([buffer_preview] if buffer_preview else [])
        result = self.analyzer.analyze(texts)
        words = simple_tfidf(texts)
        recent_entries = self.db.get_recent_entries()
        recording = self.config_store.data.get("recording", True)
        self.status_label.configure(text="기록 중" if recording else "일시정지")
        self.record_button.configure(text="기록 일시정지" if recording else "기록 다시 시작")
        self.mood_label.configure(text=f"{result.mood_percent}%")
        count_chars = sum(len(text) for text in stored_texts)
        tone = "가볍고 밝은 흐름이 보여요." if result.mood_percent >= 62 else "차분한 중립에 가까워요." if result.mood_percent >= 42 else "오늘은 부담이 꽤 묻어 있어요."
        self.summary_label.configure(
            text=f"{today_key()} 입력 조각 {len(stored_texts)}개, 약 {count_chars:,}자 분석\n{tone}\n분석 엔진: {result.engine}\n현재 입력 중인 문장도 즉시 반영 중"
        )
        self.words_box.configure(state="normal")
        self.words_box.delete("1.0", "end")
        if words:
            self.words_box.insert("end", "   ".join(f"{word} {score}" for word, score in words))
        else:
            self.words_box.insert("end", "아직 분석할 입력이 충분하지 않습니다.")
        self.words_box.configure(state="disabled")
        if result.label_scores:
            self.emotions_label.configure(text=" · ".join(f"{label} {score:.2f}" for label, score in result.label_scores))
        else:
            self.emotions_label.configure(text="아직 감정 신호가 충분하지 않습니다.")
        self.live_buffer_label.configure(
            text=f"현재 입력 중: {buffer_preview}" if buffer_preview else "현재 입력 중인 버퍼는 비어 있습니다. 입력 후 약 2초 뒤 저장됩니다."
        )
        self.recent_box.configure(state="normal")
        self.recent_box.delete("1.0", "end")
        if recent_entries:
            for created_at, text in recent_entries:
                clock = created_at[11:19] if len(created_at) >= 19 else created_at
                self.recent_box.insert("end", f"[{clock}] {text}\n")
        else:
            self.recent_box.insert("end", "아직 저장된 입력 기록이 없습니다.")
        self.recent_box.configure(state="disabled")

    def _toggle_kote(self) -> None:
        self.config_store.set("use_kote", bool(self.kote_var.get()))
        self.refresh_dashboard()

    def _toggle_privacy(self) -> None:
        self.config_store.set("privacy_mode", bool(self.privacy_var.get()))

    def _delete_today(self) -> None:
        if messagebox.askyesno(APP_NAME, "오늘 저장된 입력 기록을 삭제할까요?"):
            self.db.delete_today()
            self.refresh_dashboard()

    def _on_close(self) -> None:
        self.recorder.stop()
        self.destroy()


def main() -> int:
    if keyboard is None:
        print("pynput is required. Run: pip install -r requirements.txt", file=sys.stderr)
    app = CatWidget()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
