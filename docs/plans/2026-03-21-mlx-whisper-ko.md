# MLX-Whisper + Korean Fine-tuning Implementation Plan

> **For agentic workers:** REQUIRED: Use dev-workflow:subagent-driven-development (if subagents available) or dev-workflow:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add mlx-whisper as primary Apple Silicon backend with 3 curated model presets (large-v3-turbo, large-v3, medium-ko).

**Architecture:** Third Whisper backend added alongside existing faster-whisper and openai-whisper. Backend auto-selected per model preset via `_active_backend` instance variable. Model presets defined in config.py with per-backend model names.

**Tech Stack:** mlx-whisper, faster-whisper, Python 3.14, tkinter

**Spec:** `docs/specs/2026-03-21-mlx-whisper-ko-design.md`

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `config.py` | Modify | Add `WHISPER_MODELS` dict, `DEFAULT_WHISPER_MODEL` |
| `dependencies.py` | Modify | Add Apple Silicon detection, mlx-whisper check |
| `transcriber.py` | Modify | Add `_transcribe_mlx_whisper()`, refactor model loading + dispatch |
| `gui/transcribe_tab.py` | Modify | Update model combobox to use presets |
| `gui/__init__.py` | Modify | Settings migration, label↔key mapping |
| `tests/test_config.py` | Modify | Test model presets |
| `tests/test_dependencies.py` | Create | Test backend detection logic |
| `tests/test_transcriber.py` | Modify | Test model loading + dispatch |

---

### Task 1: Model Presets in config.py

**Files:**
- Modify: `config.py` (add after line 61, end of WHISPER_LANGS)
- Modify: `tests/test_config.py`

- [ ] **Step 1: Write test for model presets**

```python
# tests/test_config.py — append
from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL

def test_whisper_models_has_required_keys():
    assert "large-v3-turbo" in WHISPER_MODELS
    assert "large-v3" in WHISPER_MODELS
    assert "medium-ko" in WHISPER_MODELS

def test_whisper_model_presets_have_required_fields():
    for key, preset in WHISPER_MODELS.items():
        assert "label" in preset
        assert "mlx_repo" in preset  # can be None
        assert "faster_name" in preset
        assert "openai_name" in preset

def test_default_whisper_model_exists():
    assert DEFAULT_WHISPER_MODEL in WHISPER_MODELS

def test_medium_ko_has_no_mlx_repo():
    assert WHISPER_MODELS["medium-ko"]["mlx_repo"] is None
    assert WHISPER_MODELS["medium-ko"]["faster_name"] is not None
    assert WHISPER_MODELS["medium-ko"]["openai_name"] is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd "/Users/junseong/Downloads/04. Project/04-15. youtube_downloader" && python -m pytest tests/test_config.py -v -k "whisper_model"`
Expected: FAIL — `WHISPER_MODELS` not defined

- [ ] **Step 3: Add WHISPER_MODELS and DEFAULT_WHISPER_MODEL to config.py**

Add after line 61 (end of `WHISPER_LANGS` dict):

```python
# Whisper model presets (curated list)
WHISPER_MODELS = {
    "large-v3-turbo": {
        "label": "Large V3 Turbo (권장)",
        "mlx_repo": "mlx-community/whisper-large-v3-turbo",
        "faster_name": "large-v3-turbo",
        "openai_name": "large-v3-turbo",
    },
    "large-v3": {
        "label": "Large V3 (정확도 우선)",
        "mlx_repo": "mlx-community/whisper-large-v3-mlx",
        "faster_name": "large-v3",
        "openai_name": "large-v3",
    },
    "medium-ko": {
        "label": "Medium KO (한국어 특화)",
        "mlx_repo": None,
        "faster_name": "seastar105/whisper-medium-ko-zeroth",
        "openai_name": "seastar105/whisper-medium-ko-zeroth",
    },
}

DEFAULT_WHISPER_MODEL = "large-v3-turbo"
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_config.py -v -k "whisper_model"`
Expected: 4 PASSED

- [ ] **Step 5: Commit**

```bash
git add config.py tests/test_config.py
git commit -m "feat: add WHISPER_MODELS presets with large-v3-turbo default"
```

---

### Task 2: Backend Detection in dependencies.py

**Files:**
- Modify: `dependencies.py:67-93` (replace `_check_whisper`)
- Create: `tests/test_dependencies.py`

- [ ] **Step 1: Write tests for backend detection**

```python
# tests/test_dependencies.py
from unittest.mock import patch, MagicMock
import importlib

def test_apple_silicon_detection_enables_mlx_check():
    """On Apple Silicon, mlx-whisper should be attempted"""
    with patch('platform.system', return_value='Darwin'), \
         patch('platform.machine', return_value='arm64'), \
         patch.dict('sys.modules', {'mlx_whisper': MagicMock(__version__='0.4')}):
        from dependencies import Dependencies
        d = Dependencies()
        assert d.has_mlx_whisper is True
        assert d.whisper_backend == "mlx-whisper"

def test_non_apple_silicon_skips_mlx():
    """On non-Apple Silicon, mlx-whisper should not be attempted"""
    with patch('platform.system', return_value='Linux'), \
         patch('platform.machine', return_value='x86_64'):
        from dependencies import Dependencies
        d = Dependencies()
        assert d.has_mlx_whisper is False

def test_faster_whisper_loaded_as_fallback_with_mlx():
    """faster-whisper should be detected even when mlx is primary"""
    with patch('platform.system', return_value='Darwin'), \
         patch('platform.machine', return_value='arm64'), \
         patch.dict('sys.modules', {
             'mlx_whisper': MagicMock(__version__='0.4'),
             'faster_whisper': MagicMock(__version__='1.0'),
         }):
        from dependencies import Dependencies
        d = Dependencies()
        assert d.has_mlx_whisper is True
        assert d.has_faster_whisper is True
        assert d.whisper_backend == "mlx-whisper"  # primary

def test_medium_ko_fallback_possible():
    """When MLX is primary but faster-whisper exists, medium-ko can fallback"""
    with patch('platform.system', return_value='Darwin'), \
         patch('platform.machine', return_value='arm64'), \
         patch.dict('sys.modules', {
             'mlx_whisper': MagicMock(__version__='0.4'),
             'faster_whisper': MagicMock(__version__='1.0'),
         }):
        from dependencies import Dependencies
        d = Dependencies()
        assert d.has_mlx_whisper is True
        assert d.has_faster_whisper is True
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_dependencies.py -v`
Expected: FAIL — `has_mlx_whisper` attribute missing

- [ ] **Step 3: Modify `_check_whisper()` in dependencies.py**

Replace `dependencies.py:67-93` with:

```python
def _check_whisper(self):
    """Whisper check (mlx-whisper > faster-whisper > openai-whisper)"""
    log = _get_logger()
    self.has_mlx_whisper = False
    self.has_faster_whisper = False
    self.has_whisper = False
    self.whisper_version = None
    self.whisper_backend = None
    self.whisper_model_class = None

    # 1) mlx-whisper (Apple Silicon only)
    import platform
    is_apple_silicon = (platform.system() == 'Darwin'
                        and platform.machine() == 'arm64')
    if is_apple_silicon:
        try:
            import mlx_whisper
            self.has_mlx_whisper = True
            self.has_whisper = True
            self.whisper_backend = "mlx-whisper"
            self.whisper_version = getattr(mlx_whisper, '__version__', 'unknown')
            log.debug("mlx-whisper found: version {}", self.whisper_version)
        except ImportError:
            log.debug("mlx-whisper not installed (Apple Silicon detected)")

    # 2) faster-whisper (also loaded as fallback for models without MLX repo)
    try:
        from faster_whisper import WhisperModel
        import faster_whisper
        self.has_faster_whisper = True
        if not self.has_mlx_whisper:
            self.has_whisper = True
            self.whisper_backend = "faster-whisper"
        self.whisper_version = self.whisper_version or getattr(
            faster_whisper, '__version__', 'unknown')
        self.whisper_model_class = WhisperModel
        log.debug("faster-whisper found: version {}",
                  getattr(faster_whisper, '__version__', 'unknown'))
    except ImportError:
        log.debug("faster-whisper not installed")

    # 3) openai-whisper (fallback)
    if not self.has_whisper:
        try:
            import whisper
            self.has_whisper = True
            self.whisper_backend = "openai-whisper"
            self.whisper_version = getattr(whisper, '__version__', 'unknown')
            log.debug("openai-whisper found: version {}", self.whisper_version)
        except ImportError:
            log.debug("No whisper backend installed")
```

Also replace `get_status_text()` at line 184-200:

```python
def get_status_text(self) -> str:
    """의존성 상태 텍스트 반환"""
    import sys

    whisper_line = f"Whisper: {self.whisper_version or '미설치'} ({self.whisper_backend or 'N/A'})"
    if self.has_mlx_whisper:
        whisper_line += " | MLX: ✓"

    lines = [
        f"Python: {sys.version.split()[0]}",
        f"yt-dlp: {self.ytdlp_version or '미설치'}",
        whisper_line,
        f"FFmpeg: {'✓' if self.has_ffmpeg else '✗'}",
        f"화자분리: {'✓' if self.has_diarization else '✗'}",
        f"번역: {'✓' if self.has_translator else '✗'}",
        f"GPU: {self.cuda_device if self.has_cuda else 'CPU 모드'}",
        f"Google Drive: {'✓' if self.has_gdrive else '✗'}",
        f"Dropbox: {'✓' if self.has_dropbox else '✗'}",
        f"드래그앤드롭: {'✓' if self.has_tkdnd else '✗ (tkinterdnd2 필요)'}"
    ]
    return "\n".join(lines)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_dependencies.py -v`
Expected: 4 PASSED

- [ ] **Step 5: Commit**

```bash
git add dependencies.py tests/test_dependencies.py
git commit -m "feat: add mlx-whisper backend detection with Apple Silicon guard"
```

---

### Task 3: Transcriber — Model Loading + MLX Backend

**Files:**
- Modify: `transcriber.py:62` (add `_active_backend` after `self.diar_pipe = None`)
- Modify: `transcriber.py:165-200` (refactor `_load_whisper_model`)
- Modify: `transcriber.py:536-542` (dispatch logic)
- Add: `_transcribe_mlx_whisper()` method
- Modify: `tests/test_transcriber.py`

- [ ] **Step 1: Write tests for model loading resolution**

```python
# tests/test_transcriber.py — append
from unittest.mock import patch, MagicMock, PropertyMock

def test_load_model_resolves_preset_to_mlx():
    """When mlx is available and preset has mlx_repo, use mlx backend"""
    with patch('dependencies.deps') as mock_deps:
        mock_deps.has_mlx_whisper = True
        mock_deps.has_faster_whisper = True
        mock_deps.has_cuda = False
        from transcriber import Transcriber
        t = Transcriber(save_path="/tmp")
        result = t._load_whisper_model("large-v3-turbo")
        assert result is True
        assert t._active_backend == "mlx"
        assert t.whisper_name == "mlx-community/whisper-large-v3-turbo"

def test_load_model_medium_ko_falls_back_to_faster():
    """medium-ko has no mlx_repo, should fall back to faster-whisper"""
    with patch('dependencies.deps') as mock_deps:
        mock_deps.has_mlx_whisper = True
        mock_deps.has_faster_whisper = True
        mock_deps.has_cuda = False
        mock_deps.whisper_model_class = MagicMock()
        from transcriber import Transcriber
        t = Transcriber(save_path="/tmp")
        result = t._load_whisper_model("medium-ko")
        assert result is True
        assert t._active_backend == "faster"

def test_load_model_unknown_key_uses_default():
    """Old config value 'base' should resolve to default model"""
    with patch('dependencies.deps') as mock_deps:
        mock_deps.has_mlx_whisper = True
        mock_deps.has_faster_whisper = False
        from transcriber import Transcriber
        t = Transcriber(save_path="/tmp")
        result = t._load_whisper_model("base")
        assert t._active_backend == "mlx"
        assert "large-v3-turbo" in t.whisper_name
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_transcriber.py -v -k "load_model"`
Expected: FAIL — `_active_backend` not defined

- [ ] **Step 3: Add `_active_backend` to `__init__`**

In `transcriber.py`, after line 62 (`self.diar_pipe = None`), add:

```python
self._active_backend = None  # "mlx", "faster", or "openai"
```

- [ ] **Step 4: Refactor `_load_whisper_model()` in transcriber.py**

Replace `transcriber.py:165-200` with:

```python
def _load_whisper_model(self, model_key: str) -> bool:
    """Load Whisper model from preset key"""
    from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL
    preset = WHISPER_MODELS.get(model_key)
    if not preset:
        logger.info("Unknown model key '{}', using default '{}'",
                     model_key, DEFAULT_WHISPER_MODEL)
        model_key = DEFAULT_WHISPER_MODEL
        preset = WHISPER_MODELS[model_key]

    # Resolve model name + backend for this specific model
    if deps.has_mlx_whisper and preset.get("mlx_repo"):
        model_name = preset["mlx_repo"]
        self._active_backend = "mlx"
    elif deps.has_faster_whisper:
        model_name = preset["faster_name"]
        self._active_backend = "faster"
    else:
        model_name = preset["openai_name"]
        self._active_backend = "openai"

    if self.whisper_model and self.whisper_name == model_name:
        logger.debug("Whisper model '{}' already loaded", model_name)
        return True

    logger.info("Loading Whisper model: {} (backend={})", model_name, self._active_backend)
    self._on_status(f"모델 로딩 ({model_key})...")
    self._on_detail({"stage": "loading", "elapsed": 0})
    self._on_log(f"Whisper 로딩: {model_key} [{self._active_backend}]")

    load_start = time.time()

    try:
        if self._active_backend == "mlx":
            # mlx-whisper: transcribe() auto-loads, store repo path
            self.whisper_model = model_name
        elif self._active_backend == "faster":
            device = "cuda" if deps.has_cuda else "cpu"
            compute = "float16" if deps.has_cuda else "int8"
            logger.debug("faster-whisper: device={}, compute_type={}", device, compute)
            self.whisper_model = deps.whisper_model_class(
                model_name, device=device, compute_type=compute
            )
            self._on_log(f"  디바이스: {device}, 연산: {compute}")
        else:
            import whisper
            self.whisper_model = whisper.load_model(model_name)

        self.whisper_name = model_name
        load_time = time.time() - load_start
        logger.info("Whisper model loaded in {:.1f} seconds", load_time)
        self._on_log(f"모델 로딩 완료 ({load_time:.1f}초)")
        return True

    except Exception as e:
        logger.error("Failed to load Whisper model '{}': {}", model_name, e)
        self._on_log(f"모델 로딩 실패: {e}")
        return False
```

- [ ] **Step 5: Add `_transcribe_mlx_whisper()` method**

Add after `_transcribe_openai_whisper()` (after line ~338):

```python
def _transcribe_mlx_whisper(self, audio_path: str, item: TRItem, lang: str,
                             file_start_time: float) -> tuple:
    """mlx-whisper batch transcription (Apple Silicon optimized)"""
    import mlx_whisper

    logger.info("Starting mlx-whisper transcription: {} (lang={})", audio_path, lang)
    self._on_log("  음성 인식 시작 (MLX)...")
    lang_param = None if lang == "auto" else lang

    result = mlx_whisper.transcribe(
        audio_path,
        path_or_hf_repo=self.whisper_name,
        language=lang_param,
    )

    det_lang = result.get('language', lang or '?')
    segs = []
    for s in result.get('segments', []):
        segs.append({
            'start': s['start'],
            'end': s['end'],
            'text': s['text'].strip()
        })

    item.segments_total = len(segs)
    item.progress = 100
    self._on_item_progress(item, 100)
    self._on_segments(len(segs), len(segs))

    logger.info("mlx-whisper transcription done: {} segments, detected_lang={}", len(segs), det_lang)
    return segs, det_lang
```

- [ ] **Step 6: Add MLX resume guard in `transcribe_item()`**

In `transcriber.py`, before the resume check block (around line 501), add:

```python
# MLX backend does not support resume (batch mode)
if is_resume and self._active_backend == "mlx":
    logger.warning("MLX backend does not support resume, restarting from beginning")
    self._on_log("  MLX 백엔드는 이어서 변환을 지원하지 않습니다. 처음부터 시작합니다.")
    item.partial_segments = []
    item.resume_from = 0
    is_resume = False
    resume_offset = 0
```

- [ ] **Step 7: Update dispatch in `transcribe_item()`**

Replace `transcriber.py:538-542` (the 2-way dispatch uses `self._active_backend` set per-model, NOT global `deps` flags):

```python
# 3-way dispatch via _active_backend (set per-model in _load_whisper_model)
if self._active_backend == "mlx":
    segs, det_lang = self._transcribe_mlx_whisper(
        audio_path, item, lang, file_start_time)
elif self._active_backend == "faster":
    segs, det_lang = self._transcribe_faster_whisper(
        audio_path, item, lang, file_start_time, resume_offset)
else:
    segs, det_lang = self._transcribe_openai_whisper(
        audio_path, item, lang, file_start_time)
```

- [ ] **Step 8: Run tests**

Run: `python -m pytest tests/test_transcriber.py -v`
Expected: ALL PASSED

- [ ] **Step 9: Commit**

```bash
git add transcriber.py tests/test_transcriber.py
git commit -m "feat: add mlx-whisper backend with per-model backend dispatch"
```

---

### Task 4: GUI — Model Combobox + Settings Migration

**Files:**
- Modify: `gui/transcribe_tab.py:80-84`
- Modify: `gui/__init__.py:46` (migration), `:686` (model key in _start_transcribe), `:1002-1006` (_collect_settings)

- [ ] **Step 1: Update model combobox in transcribe_tab.py**

Replace `gui/transcribe_tab.py:80-84`:

```python
# Before:
# ttk.Label(model_row, text="Whisper 모델:").pack(side=tk.LEFT)
# models = ['tiny', 'base', 'small', 'medium', 'large', 'large-v2', 'large-v3']
# app.tr_model = ttk.Combobox(model_row, values=models, width=12, state='readonly')
# app.tr_model.set(app.settings.get('whisper_model', 'base'))
# app.tr_model.pack(side=tk.LEFT, padx=5)

# After:
from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL

ttk.Label(model_row, text="Whisper 모델:").pack(side=tk.LEFT)
model_labels = [v["label"] for v in WHISPER_MODELS.values()]
app.tr_model = ttk.Combobox(model_row, values=model_labels, width=25, state='readonly')
saved_key = app.settings.get('whisper_model', DEFAULT_WHISPER_MODEL)
if saved_key in WHISPER_MODELS:
    app.tr_model.set(WHISPER_MODELS[saved_key]["label"])
else:
    app.tr_model.set(WHISPER_MODELS[DEFAULT_WHISPER_MODEL]["label"])
app.tr_model.pack(side=tk.LEFT, padx=5)
```

- [ ] **Step 2: Add settings migration in gui/__init__.py**

In `gui/__init__.py`, insert after line 46 (`self.settings = json_load(...)`) and before line 48 (theme apply):

```python
# Migrate old whisper model names to new presets
from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL
if self.settings.get('whisper_model') not in WHISPER_MODELS:
    old = self.settings.get('whisper_model', '')
    self.settings['whisper_model'] = DEFAULT_WHISPER_MODEL
    logger.info("Migrated whisper_model '{}' → '{}'", old, DEFAULT_WHISPER_MODEL)
```

- [ ] **Step 3: Update `_collect_settings()` for label→key mapping**

In `gui/__init__.py:1006`, replace `self.settings['whisper_model'] = self.tr_model.get()`:

```python
# Convert displayed label back to key for storage
from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL
label = self.tr_model.get()
model_key = DEFAULT_WHISPER_MODEL
for key, preset in WHISPER_MODELS.items():
    if preset["label"] == label:
        model_key = key
        break
self.settings['whisper_model'] = model_key
```

- [ ] **Step 4: Update `_start_transcribe()` to pass key not label**

In `gui/__init__.py:686`, replace `model_name = self.tr_model.get()`:

```python
from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL
label = self.tr_model.get()
model_name = DEFAULT_WHISPER_MODEL
for key, preset in WHISPER_MODELS.items():
    if preset["label"] == label:
        model_name = key
        break
```

- [ ] **Step 5: Run full test suite**

Run: `python -m pytest tests/ -v`
Expected: ALL PASSED

- [ ] **Step 6: Commit**

```bash
git add gui/transcribe_tab.py gui/__init__.py
git commit -m "feat: update GUI with 3 model presets and settings migration"
```

---

### Task 5: Integration Test + Final Verification

**Files:**
- All modified files

- [ ] **Step 1: Run full test suite**

Run: `python -m pytest tests/ -v --tb=short`
Expected: ALL PASSED

- [ ] **Step 2: Verify app launches**

Run: `cd "/Users/junseong/Downloads/04. Project/04-15. youtube_downloader" && python -c "from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL; print(WHISPER_MODELS); print(DEFAULT_WHISPER_MODEL)"`
Expected: prints 3 presets and "large-v3-turbo"

- [ ] **Step 3: Verify dependencies detection**

Run: `python -c "from dependencies import deps; print(deps.whisper_backend, deps.has_mlx_whisper, deps.has_faster_whisper)"`
Expected: shows detected backend

- [ ] **Step 4: Verify GUI model combobox**

Run: `python main.py`
- Check: model combobox shows 3 options with "Large V3 Turbo (권장)" selected
- Check: status bar shows backend info

- [ ] **Step 5: Final commit**

```bash
git add -A
git commit -m "feat: mlx-whisper backend with Korean model presets - integration verified"
```
