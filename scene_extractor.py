#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""유튜브/로컬 영상 장면 이미지 추출 모듈"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional


class SceneExtractionError(Exception):
    """장면 이미지 추출 실패"""


DEFAULT_SCENE_THRESHOLD = 0.22


@dataclass
class SceneCandidate:
    """추출된 장면 후보 이미지"""

    path: str
    timestamp: float
    index: int
    source_title: str = ""

    @property
    def filename(self) -> str:
        return os.path.basename(self.path)


@dataclass
class FrameMetrics:
    """슬라이드처럼 보이는지 판단하기 위한 저해상도 이미지 특징."""

    edge_density: float
    high_contrast_ratio: float
    dominant_tone_ratio: float
    mean_luma: float


@dataclass
class SceneExtractionResult:
    """한 영상에서 추출된 장면 후보 묶음"""

    source: str
    title: str
    staging_dir: str
    candidates: List[SceneCandidate]

    def cleanup(self) -> None:
        if self.staging_dir and os.path.isdir(self.staging_dir):
            shutil.rmtree(self.staging_dir, ignore_errors=True)


def parse_scene_timestamps(stderr: str) -> List[float]:
    """ffmpeg showinfo stderr에서 pts_time 값을 순서대로 추출한다."""
    timestamps = []
    seen = set()
    for match in re.finditer(r"pts_time:([0-9]+(?:\.[0-9]+)?)", stderr or ""):
        value = float(match.group(1))
        key = round(value, 6)
        if key in seen:
            continue
        seen.add(key)
        timestamps.append(value)
    return timestamps


def scene_timestamps_with_initial_frame(timestamps: List[float]) -> List[float]:
    """첫 장면과 감지된 모든 장면 전환 시점을 시간순으로 반환한다."""
    selected = [0.0]
    seen = {0.0}
    for timestamp in sorted(timestamps):
        value = max(float(timestamp), 0.0)
        key = round(value, 6)
        if key in seen:
            continue
        seen.add(key)
        selected.append(value)
    return selected


def make_candidate_filename(index: int, timestamp: float) -> str:
    """장면 후보 이미지 파일명 생성."""
    total_ms = int(round(max(timestamp, 0) * 1000))
    total_sec, ms = divmod(total_ms, 1000)
    minutes, seconds = divmod(total_sec, 60)
    hours, minutes = divmod(minutes, 60)
    return f"scene_{index:03d}_{hours:02d}-{minutes:02d}-{seconds:02d}.{ms:03d}.png"


def _find_ffmpeg(explicit_path: Optional[str] = None) -> str:
    candidates = [
        explicit_path,
        shutil.which("ffmpeg"),
        "/opt/homebrew/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    raise SceneExtractionError("ffmpeg를 찾을 수 없습니다. ffmpeg 설치가 필요합니다.")


def _unique_path(path: str) -> str:
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    counter = 1
    while os.path.exists(f"{base}({counter}){ext}"):
        counter += 1
    return f"{base}({counter}){ext}"


def copy_candidates(candidates: List[SceneCandidate], destination_dir: str) -> List[str]:
    """선택된 후보 이미지를 최종 저장 폴더로 복사한다."""
    os.makedirs(destination_dir, exist_ok=True)
    copied = []
    for candidate in candidates:
        target = _unique_path(os.path.join(destination_dir, candidate.filename))
        shutil.copy2(candidate.path, target)
        copied.append(target)
    return copied


def _file_sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dedupe_candidates_by_content(candidates: List[SceneCandidate]) -> List[SceneCandidate]:
    """완전히 동일한 이미지 파일은 한 번만 남긴다."""
    seen = set()
    unique = []
    for candidate in candidates:
        try:
            key = (os.path.getsize(candidate.path), _file_sha256(candidate.path))
        except OSError:
            continue
        if key in seen:
            try:
                os.remove(candidate.path)
            except OSError:
                pass
            continue
        seen.add(key)
        unique.append(candidate)
    return unique


def hamming_distance(left: int, right: int) -> int:
    """두 정수의 bit 차이 개수."""
    return (left ^ right).bit_count()


def score_slide_frame_metrics(metrics: FrameMetrics) -> float:
    """텍스트/도형이 있는 평평한 배경 화면일수록 높은 점수를 부여한다."""
    score = 0.0

    if 0.015 <= metrics.edge_density <= 0.22:
        score += 0.35
    elif 0.006 <= metrics.edge_density < 0.015:
        score += 0.15

    if metrics.high_contrast_ratio >= 0.25:
        score += 0.25
    elif metrics.high_contrast_ratio >= 0.14:
        score += 0.12

    if metrics.dominant_tone_ratio >= 0.30:
        score += 0.25
    elif metrics.dominant_tone_ratio >= 0.22:
        score += 0.12

    if 35 <= metrics.mean_luma <= 245:
        score += 0.15

    if metrics.edge_density < 0.005:
        score -= 0.35
    if metrics.edge_density > 0.30:
        score -= 0.30
    if metrics.high_contrast_ratio < 0.08:
        score -= 0.20
    if metrics.mean_luma < 20 or metrics.mean_luma > 252:
        score -= 0.25

    return max(0.0, min(1.0, score))


def is_slide_like_metrics(metrics: FrameMetrics, min_score: float = 0.55) -> bool:
    """슬라이드/PPT 화면으로 볼 만한 프레임인지 판정한다."""
    return score_slide_frame_metrics(metrics) >= min_score


class SceneExtractor:
    """yt-dlp와 ffmpeg를 사용해 영상 장면 후보 이미지를 추출한다."""

    def __init__(
        self,
        save_path: str,
        cookie_path: str = "",
        ffmpeg_path: Optional[str] = None,
        on_log: Optional[Callable[[str], None]] = None,
        on_progress: Optional[Callable[[float], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
    ):
        self.save_path = save_path
        self.cookie_path = cookie_path
        self.ffmpeg_path = _find_ffmpeg(ffmpeg_path)
        self._on_log = on_log or (lambda message: None)
        self._on_progress = on_progress or (lambda value: None)
        self._on_status = on_status or (lambda text: None)
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def extract_from_url(
        self,
        url: str,
        slide_only: bool = False,
    ) -> SceneExtractionResult:
        staging_dir = tempfile.mkdtemp(prefix="ytdl_scene_")
        download_dir = os.path.join(staging_dir, "source")
        frame_dir = os.path.join(staging_dir, "frames")
        os.makedirs(download_dir, exist_ok=True)
        os.makedirs(frame_dir, exist_ok=True)

        self._on_status("장면 추출용 영상 다운로드 중...")
        video_path, title = self._download_video(url, download_dir)
        return self.extract_from_file(
            video_path,
            source=url,
            title=title,
            staging_dir=staging_dir,
            frame_dir=frame_dir,
            slide_only=slide_only,
        )

    def extract_from_file(
        self,
        video_path: str,
        source: Optional[str] = None,
        title: Optional[str] = None,
        staging_dir: Optional[str] = None,
        frame_dir: Optional[str] = None,
        slide_only: bool = False,
    ) -> SceneExtractionResult:
        if not os.path.isfile(video_path):
            raise SceneExtractionError(f"영상 파일을 찾을 수 없습니다: {video_path}")

        staging_dir = staging_dir or tempfile.mkdtemp(prefix="ytdl_scene_")
        frame_dir = frame_dir or os.path.join(staging_dir, "frames")
        os.makedirs(frame_dir, exist_ok=True)

        title = title or Path(video_path).stem
        self._on_status("장면 전환 지점 분석 중...")
        timestamps = scene_timestamps_with_initial_frame(
            self._detect_scene_timestamps(video_path)
        )

        candidates = []
        total = len(timestamps)
        for index, timestamp in enumerate(timestamps, 1):
            if self._cancel:
                break
            output_path = os.path.join(frame_dir, make_candidate_filename(index, timestamp))
            self._extract_frame(video_path, timestamp, output_path)
            if os.path.exists(output_path):
                candidates.append(SceneCandidate(output_path, timestamp, index, title))
            if total:
                self._on_progress(index / total * 100)

        before_dedupe = len(candidates)
        candidates = dedupe_candidates_by_content(candidates)
        removed_count = before_dedupe - len(candidates)

        if slide_only:
            before_filter = len(candidates)
            candidates = self._filter_slide_like_candidates(candidates)
            filtered_count = before_filter - len(candidates)
            if filtered_count:
                self._on_log(f"PPT 화면이 아닌 후보 {filtered_count}개 제외")

        self._on_status(f"장면 이미지 {len(candidates)}개 추출")
        if removed_count:
            self._on_log(f"중복 장면 이미지 {removed_count}개 제외")
        self._on_log(f"장면 이미지 {len(candidates)}개 추출: {title}")
        return SceneExtractionResult(
            source=source or video_path,
            title=title,
            staging_dir=staging_dir,
            candidates=candidates,
        )

    def _download_video(self, url: str, download_dir: str) -> tuple[str, str]:
        try:
            import yt_dlp
        except ImportError as exc:
            raise SceneExtractionError("yt-dlp가 설치되어 있지 않습니다.") from exc

        opts = {
            "outtmpl": os.path.join(download_dir, "%(title).160s.%(ext)s"),
            "format": (
                "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/"
                "best[height<=720][ext=mp4]/best[height<=720]/best"
            ),
            "merge_output_format": "mp4",
            "quiet": True,
            "no_warnings": True,
        }
        if self.cookie_path and os.path.isfile(self.cookie_path):
            opts["cookiefile"] = self.cookie_path
        if self.ffmpeg_path:
            opts["ffmpeg_location"] = os.path.dirname(self.ffmpeg_path)

        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                title = info.get("title", "video") if info else "video"
                prepared = ydl.prepare_filename(info)
                candidates = [prepared, os.path.splitext(prepared)[0] + ".mp4"]
                for candidate in candidates:
                    if os.path.isfile(candidate):
                        return candidate, title
        except Exception as exc:
            raise SceneExtractionError(f"영상 다운로드 실패: {str(exc)[:200]}") from exc

        downloaded = sorted(Path(download_dir).glob("*"), key=lambda p: p.stat().st_mtime)
        if downloaded:
            return str(downloaded[-1]), downloaded[-1].stem
        raise SceneExtractionError("다운로드된 영상 파일을 찾지 못했습니다.")

    def _detect_scene_timestamps(self, video_path: str) -> List[float]:
        filter_arg = f"select='gt(scene,{DEFAULT_SCENE_THRESHOLD})',showinfo"
        cmd = [
            self.ffmpeg_path,
            "-hide_banner",
            "-i",
            video_path,
            "-filter:v",
            filter_arg,
            "-an",
            "-f",
            "null",
            "-",
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        timestamps = parse_scene_timestamps(result.stderr)
        if result.returncode != 0 and not timestamps:
            raise SceneExtractionError(f"장면 분석 실패: {result.stderr[-300:]}")
        return timestamps

    def _read_grayscale_pixels(self, image_path: str, width: int, height: int) -> bytes:
        cmd = [
            self.ffmpeg_path,
            "-y",
            "-loglevel",
            "error",
            "-i",
            image_path,
            "-vf",
            f"scale={width}:{height},format=gray",
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-",
        ]
        result = subprocess.run(cmd, capture_output=True)
        expected_size = width * height
        if result.returncode != 0 or len(result.stdout) < expected_size:
            raise SceneExtractionError(f"이미지 분석 실패: {result.stderr.decode(errors='ignore')[-300:]}")
        return result.stdout[:expected_size]

    def _analyze_frame_metrics(self, image_path: str) -> FrameMetrics:
        width, height = 160, 90
        pixels = self._read_grayscale_pixels(image_path, width, height)
        total_pixels = len(pixels)
        mean_luma = sum(pixels) / total_pixels if total_pixels else 0.0
        high_contrast = sum(1 for value in pixels if value <= 45 or value >= 210)
        bins = [0] * 16
        for value in pixels:
            bins[min(value // 16, 15)] += 1

        edge_count = 0
        edge_total = 0
        for y in range(height):
            row = y * width
            for x in range(width - 1):
                edge_total += 1
                if abs(pixels[row + x] - pixels[row + x + 1]) > 35:
                    edge_count += 1
        for y in range(height - 1):
            row = y * width
            next_row = (y + 1) * width
            for x in range(width):
                edge_total += 1
                if abs(pixels[row + x] - pixels[next_row + x]) > 35:
                    edge_count += 1

        return FrameMetrics(
            edge_density=edge_count / edge_total if edge_total else 0.0,
            high_contrast_ratio=high_contrast / total_pixels if total_pixels else 0.0,
            dominant_tone_ratio=max(bins) / total_pixels if total_pixels else 0.0,
            mean_luma=mean_luma,
        )

    def _filter_slide_like_candidates(self, candidates: List[SceneCandidate]) -> List[SceneCandidate]:
        kept = []
        for candidate in candidates:
            try:
                metrics = self._analyze_frame_metrics(candidate.path)
            except SceneExtractionError as exc:
                self._on_log(str(exc))
                kept.append(candidate)
                continue
            if is_slide_like_metrics(metrics):
                kept.append(candidate)
                continue
            try:
                os.remove(candidate.path)
            except OSError:
                pass
        return kept

    def _extract_frame(self, video_path: str, timestamp: float, output_path: str) -> None:
        cmd = [
            self.ffmpeg_path,
            "-y",
            "-loglevel",
            "error",
            "-ss",
            f"{timestamp:.3f}",
            "-i",
            video_path,
            "-frames:v",
            "1",
            output_path,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise SceneExtractionError(f"프레임 추출 실패: {result.stderr[-300:]}")
