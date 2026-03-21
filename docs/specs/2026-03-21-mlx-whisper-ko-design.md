# MLX-Whisper + Korean Fine-tuning Design Spec

## Summary

Add mlx-whisper as the primary Whisper backend for Apple Silicon, replace the model list with 3 curated presets (large-v3-turbo, large-v3, medium-ko), and auto-select the best available backend.

## Motivation

- **Speed**: mlx-whisper is 30-40% faster than faster-whisper on Apple Silicon
- **Korean quality**: Korean fine-tuned model (medium-ko, CER 1.48) dramatically outperforms base Whisper (CER ~11%)
- **Simplicity**: 3 curated models instead of 7+ confusing size options

## Model Presets

| Key | Label | MLX Repo | faster-whisper | Size |
|-----|-------|----------|----------------|------|
| `large-v3-turbo` | Large V3 Turbo (권장) | `mlx-community/whisper-large-v3-turbo` | `large-v3-turbo` | 1.6GB |
| `large-v3` | Large V3 (정확도 우선) | `mlx-community/whisper-large-v3-mlx` | `large-v3` | 3GB |
| `medium-ko` | Medium KO (한국어 특화) | `None` — MLX 미지원, faster-whisper fallback | `seastar105/whisper-medium-ko-zeroth` | 1.5GB |

Default: `large-v3-turbo`

## Backend Priority

```
1. Apple Silicon (arm64 + Darwin) + mlx-whisper installed → mlx-whisper
2. faster-whisper installed                               → faster-whisper
3. openai-whisper installed                               → openai-whisper
```

Backend is auto-detected at startup. User only picks a model, not a backend.

**Special case**: medium-ko has no MLX repo. When mlx-whisper is active backend and user selects medium-ko, fall back to faster-whisper for that model. If faster-whisper also unavailable, fall back to openai-whisper.

## Changes by File

### 1. dependencies.py

Add Apple Silicon detection and mlx-whisper check before faster-whisper:

```python
def _check_whisper(self):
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
        except ImportError:
            pass

    # 2) faster-whisper — also loaded as fallback when mlx-whisper
    #    is primary (needed for models without MLX repo, e.g. medium-ko)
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
    except ImportError:
        pass

    # 3) openai-whisper (fallback)
    if not self.has_whisper:
        try:
            import whisper
            self.has_whisper = True
            self.whisper_backend = "openai-whisper"
            self.whisper_version = getattr(whisper, '__version__', 'unknown')
        except ImportError:
            pass
```

Update `get_status_text()`:

```python
# Change existing Whisper line to:
f"Whisper: {self.whisper_version or '미설치'} ({self.whisper_backend or 'N/A'})"
  + (f" | MLX: ✓" if self.has_mlx_whisper else "")
```

### 2. config.py

Add model preset dictionary and default:

```python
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
        "mlx_repo": None,  # No MLX version — uses faster-whisper fallback
        "faster_name": "seastar105/whisper-medium-ko-zeroth",
        "openai_name": "seastar105/whisper-medium-ko-zeroth",
    },
}

DEFAULT_WHISPER_MODEL = "large-v3-turbo"
```

### 3. transcriber.py

#### _load_whisper_model(model_key)

Resolve model name from preset. Handles per-model backend selection:

```python
def _load_whisper_model(self, model_key: str) -> bool:
    from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL
    preset = WHISPER_MODELS.get(model_key)
    if not preset:
        # Unknown key (e.g. old config "base") → use default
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

    # Skip reload if same model already loaded
    if self.whisper_model and self.whisper_name == model_name:
        return True

    self._on_status(f"모델 로딩 ({model_key})...")
    self._on_log(f"Whisper 로딩: {model_key} [{self._active_backend}]")

    try:
        if self._active_backend == "mlx":
            # mlx-whisper: no explicit load — transcribe() loads on first call
            # Store repo path for transcribe() call
            self.whisper_model = model_name  # repo path as sentinel
            self.whisper_name = model_name
        elif self._active_backend == "faster":
            device = "cuda" if deps.has_cuda else "cpu"
            compute = "float16" if deps.has_cuda else "int8"
            self.whisper_model = deps.whisper_model_class(
                model_name, device=device, compute_type=compute)
            self.whisper_name = model_name
        else:
            import whisper
            self.whisper_model = whisper.load_model(model_name)
            self.whisper_name = model_name
        return True
    except Exception as e:
        self._on_log(f"모델 로딩 실패: {e}")
        return False
```

Key: `self._active_backend` is set per-model, not globally. This handles medium-ko falling back to faster-whisper even when mlx-whisper is installed.

#### New: _transcribe_mlx_whisper()

```python
def _transcribe_mlx_whisper(self, audio_path: str, item: TRItem, lang: str,
                             file_start_time: float) -> tuple:
    """mlx-whisper batch transcription (Apple Silicon optimized)"""
    import mlx_whisper

    self._on_log("  음성 인식 시작 (MLX)...")
    lang_param = None if lang == "auto" else lang

    # mlx_whisper.transcribe() auto-downloads model from HF hub
    # Returns dict with 'text', 'segments', 'language' keys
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

    return segs, det_lang
```

Note: mlx-whisper is batch mode (like openai-whisper). No streaming progress. Resume not supported — if cancelled mid-transcription, restarts from beginning.

#### transcribe_item() dispatch

Replace the existing `if deps.has_faster_whisper` block:

```python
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

Uses `self._active_backend` (set during model load) instead of global `deps` flags. This correctly routes medium-ko to faster-whisper even when mlx-whisper is the primary backend.

### 4. GUI changes

#### transcribe_tab.py — model combobox

```python
from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL

# Build combobox values: display labels
model_labels = [v["label"] for v in WHISPER_MODELS.values()]
model_keys = list(WHISPER_MODELS.keys())

# Combobox shows labels
app.tr_model = ttk.Combobox(frame, values=model_labels, state='readonly')

# Set default from settings (key → label)
saved_key = app.settings.get('whisper_model', DEFAULT_WHISPER_MODEL)
if saved_key in WHISPER_MODELS:
    app.tr_model.set(WHISPER_MODELS[saved_key]["label"])
else:
    app.tr_model.set(WHISPER_MODELS[DEFAULT_WHISPER_MODEL]["label"])
```

#### gui/__init__.py — settings save (label → key)

In `_collect_settings()`:

```python
# Convert displayed label back to key for storage
label = self.tr_model.get()
model_key = DEFAULT_WHISPER_MODEL  # fallback
for key, preset in WHISPER_MODELS.items():
    if preset["label"] == label:
        model_key = key
        break
self.settings['whisper_model'] = model_key
```

In `_start_transcribe()`:

```python
# Convert label to key before passing to transcriber
label = self.tr_model.get()
model_key = DEFAULT_WHISPER_MODEL
for key, preset in WHISPER_MODELS.items():
    if preset["label"] == label:
        model_key = key
        break
# Pass model_key (not label) to transcriber
```

### 5. Settings migration

Location: `App.__init__()` after `self.settings = json_load(...)` (gui/__init__.py line 46).

```python
from config import WHISPER_MODELS, DEFAULT_WHISPER_MODEL

# Migrate old model names (base, small, medium, etc.) to new presets
if self.settings.get('whisper_model') not in WHISPER_MODELS:
    old = self.settings.get('whisper_model', '')
    self.settings['whisper_model'] = DEFAULT_WHISPER_MODEL
    logger.info("Migrated whisper_model '{}' → '{}'", old, DEFAULT_WHISPER_MODEL)
```

## Not In Scope

- MLX format conversion for medium-ko (uses faster-whisper fallback)
- lightning-whisper-mlx integration (different API)
- Streaming progress for mlx-whisper (batch mode only)
- Resume support for mlx-whisper
- Custom HuggingFace model URL input field
- First-time model download progress indicator (HF hub handles caching)

## Testing

- Verify Apple Silicon detection (`platform.system()` + `platform.machine()`)
- Verify mlx-whisper backend detection on Apple Silicon
- Verify fallback to faster-whisper on non-Apple Silicon
- Verify medium-ko falls back to faster-whisper even when mlx-whisper is primary
- Verify all 3 model presets load and transcribe correctly
- Verify settings migration from old `base`/`small` model names → `large-v3-turbo`
- Verify GUI combobox shows labels, saves/loads keys
- Verify Korean transcription quality with medium-ko model
