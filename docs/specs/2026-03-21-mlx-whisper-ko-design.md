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
| `medium-ko` | Medium KO (한국어 특화) | `None` (future) | `seastar105/whisper-medium-ko-zeroth` | 1.5GB |

Default: `large-v3-turbo`

## Backend Priority

```
Apple Silicon detected + mlx-whisper installed → mlx-whisper
else faster-whisper installed                  → faster-whisper
else openai-whisper installed                  → openai-whisper
```

Backend is auto-detected. User only picks a model, not a backend.

## Changes by File

### 1. dependencies.py

Add mlx-whisper detection before faster-whisper check:

```python
def _check_whisper(self):
    self.has_mlx_whisper = False
    self.has_faster_whisper = False
    self.has_whisper = False
    self.whisper_version = None
    self.whisper_backend = None
    self.whisper_model_class = None

    # 1) mlx-whisper (Apple Silicon only)
    try:
        import mlx_whisper
        self.has_mlx_whisper = True
        self.has_whisper = True
        self.whisper_backend = "mlx-whisper"
        self.whisper_version = getattr(mlx_whisper, '__version__', 'unknown')
    except ImportError:
        pass

    # 2) faster-whisper (existing)
    if not self.has_mlx_whisper:
        try:
            from faster_whisper import WhisperModel
            import faster_whisper
            self.has_faster_whisper = True
            self.has_whisper = True
            self.whisper_backend = "faster-whisper"
            self.whisper_version = getattr(faster_whisper, '__version__', 'unknown')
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

Update `get_status_text()` to show MLX status.

### 2. config.py

Replace `WHISPER_MODELS` list with preset dictionary:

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
        "mlx_repo": None,
        "faster_name": "seastar105/whisper-medium-ko-zeroth",
        "openai_name": "seastar105/whisper-medium-ko-zeroth",
    },
}

DEFAULT_WHISPER_MODEL = "large-v3-turbo"
```

### 3. transcriber.py

#### _load_whisper_model(model_key)

Resolve model name from preset based on active backend:

```python
def _load_whisper_model(self, model_key: str) -> bool:
    from config import WHISPER_MODELS
    preset = WHISPER_MODELS.get(model_key)
    if not preset:
        # fallback: treat model_key as raw model name (backward compat)
        model_name = model_key
    elif deps.has_mlx_whisper:
        model_name = preset.get("mlx_repo") or preset.get("faster_name")
    elif deps.has_faster_whisper:
        model_name = preset["faster_name"]
    else:
        model_name = preset["openai_name"]

    # ... load model using resolved model_name
```

#### New: _transcribe_mlx_whisper()

```python
def _transcribe_mlx_whisper(self, audio_path: str, item: TRItem, lang: str,
                             file_start_time: float) -> tuple:
    import mlx_whisper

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

    return segs, det_lang
```

#### transcribe_item() dispatch

```python
if deps.has_mlx_whisper:
    segs, det_lang = self._transcribe_mlx_whisper(
        audio_path, item, lang, file_start_time)
elif deps.has_faster_whisper:
    segs, det_lang = self._transcribe_faster_whisper(
        audio_path, item, lang, file_start_time, resume_offset)
else:
    segs, det_lang = self._transcribe_openai_whisper(
        audio_path, item, lang, file_start_time)
```

### 4. GUI (transcribe_tab.py, gui/__init__.py)

- Model combobox: show `preset["label"]` for each key in `WHISPER_MODELS`
- Default selection: `Large V3 Turbo (권장)`
- Status bar: append `[MLX]` or `[faster-whisper]` to model loading log
- Settings save/load: store model key (e.g., `"large-v3-turbo"`) not label

### 5. Settings migration

Existing users may have `whisper_model: "base"` in their config. Handle gracefully:

```python
# If saved model key not in WHISPER_MODELS, fall back to default
if settings['whisper_model'] not in WHISPER_MODELS:
    settings['whisper_model'] = DEFAULT_WHISPER_MODEL
```

## Not In Scope

- MLX format conversion for medium-ko (user converts manually or we add later)
- lightning-whisper-mlx integration (different API, uncertain fine-tuned model support)
- Streaming/real-time transcription for mlx-whisper (batch mode only, like openai-whisper)
- Custom HuggingFace model URL input field

## Testing

- Verify mlx-whisper backend detection on Apple Silicon
- Verify fallback to faster-whisper when mlx-whisper not installed
- Verify all 3 model presets load and transcribe correctly
- Verify settings migration from old `base`/`small` model names
- Verify Korean transcription quality with medium-ko model
