# URL to Subtitle - Design Spec

## Summary
Add YouTube URL input to the transcribe tab. Paste a URL, audio is extracted via yt-dlp, then transcribed by Whisper — all in one step.

## Flow
```
URL input → yt-dlp (bestaudio → m4a) → temp file → Whisper transcription → subtitle output
                                                                          → cleanup temp (optional)
```

## UI Changes (transcribe_tab.py)
- Add URL entry + "추가" button row above the file selection area
- Add "오디오 파일 보관" checkbox (default: unchecked)
- Playlist URLs: extract all items and add each to queue

## Backend Changes

### transcriber.py: `download_audio_from_url(url, save_dir) -> str`
- Uses yt-dlp with `bestaudio/best` format
- Extracts to m4a (no re-encoding needed)
- Returns path to downloaded audio file
- Respects cookie_path for age-restricted content

### gui/__init__.py: `_add_url_to_tr_queue()`
- Validates URL (youtube.com / youtu.be)
- Calls `download_audio_from_url()` in a thread
- Adds resulting audio file to transcribe queue as TRItem
- Sets `temp_file=True` flag on TRItem if "보관" unchecked

### config.py: TRItem
- Add `temp_file: bool = False` field
- Add `source_url: str = ""` field

### Cleanup
- After transcription completes, if `item.temp_file is True`, delete the audio file

## Not In Scope
- Separate tab for URL-to-subtitle
- Batch URL input (paste multiple URLs)
- YouTube subtitle download (existing captions)
