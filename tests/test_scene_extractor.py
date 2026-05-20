#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scene_extractor.py 순수 로직 테스트"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scene_extractor import (
    FrameMetrics,
    SceneCandidate,
    dedupe_candidates_by_content,
    hamming_distance,
    is_slide_like_metrics,
    make_candidate_filename,
    parse_scene_timestamps,
    score_slide_frame_metrics,
    scene_timestamps_with_initial_frame,
)


def test_parse_scene_timestamps_from_showinfo_stderr():
    stderr = """
    [Parsed_showinfo_1 @ 0x123] n:   0 pts: 12800 pts_time:0.426667 pos:123 fmt:yuv420p
    [Parsed_showinfo_1 @ 0x123] n:   1 pts: 94600 pts_time:3.153333 pos:456 fmt:yuv420p
    [Parsed_showinfo_1 @ 0x123] n:   2 pts: 154800 pts_time:5.160000 pos:789 fmt:yuv420p
    """
    assert parse_scene_timestamps(stderr) == [0.426667, 3.153333, 5.16]


def test_parse_scene_timestamps_deduplicates_repeated_values():
    stderr = "pts_time:1.000 pts_time:1.000 pts_time:2.500"
    assert parse_scene_timestamps(stderr) == [1.0, 2.5]


def test_scene_timestamps_with_initial_frame_keeps_all_scene_changes():
    assert scene_timestamps_with_initial_frame([3.4, 0.2, 4.0, 7.1, 11.0]) == [
        0.0,
        0.2,
        3.4,
        4.0,
        7.1,
        11.0,
    ]


def test_scene_timestamps_with_initial_frame_deduplicates_zero():
    assert scene_timestamps_with_initial_frame([0.0, 0.0, 2.5]) == [0.0, 2.5]


def test_dedupe_candidates_by_content_removes_identical_images(tmp_path):
    first = tmp_path / "scene_001.png"
    duplicate = tmp_path / "scene_002.png"
    different = tmp_path / "scene_003.png"
    first.write_bytes(b"same-image")
    duplicate.write_bytes(b"same-image")
    different.write_bytes(b"different-image")

    unique = dedupe_candidates_by_content([
        SceneCandidate(str(first), 0.0, 1),
        SceneCandidate(str(duplicate), 1.0, 2),
        SceneCandidate(str(different), 2.0, 3),
    ])

    assert [candidate.index for candidate in unique] == [1, 3]
    assert first.exists()
    assert not duplicate.exists()
    assert different.exists()


def test_hamming_distance_counts_different_bits():
    assert hamming_distance(0b1010, 0b0011) == 2


def test_slide_like_metrics_accept_text_heavy_plain_background():
    metrics = FrameMetrics(
        edge_density=0.08,
        high_contrast_ratio=0.42,
        dominant_tone_ratio=0.62,
        mean_luma=205.0,
    )
    assert score_slide_frame_metrics(metrics) >= 0.55
    assert is_slide_like_metrics(metrics)


def test_slide_like_metrics_reject_blank_frame():
    metrics = FrameMetrics(
        edge_density=0.001,
        high_contrast_ratio=0.03,
        dominant_tone_ratio=0.96,
        mean_luma=250.0,
    )
    assert not is_slide_like_metrics(metrics)


def test_slide_like_metrics_reject_noisy_photographic_frame():
    metrics = FrameMetrics(
        edge_density=0.34,
        high_contrast_ratio=0.18,
        dominant_tone_ratio=0.12,
        mean_luma=128.0,
    )
    assert not is_slide_like_metrics(metrics)


def test_make_candidate_filename_includes_index_and_timestamp():
    assert make_candidate_filename(7, 65.4321) == "scene_007_00-01-05.432.png"
