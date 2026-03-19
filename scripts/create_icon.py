#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
YouTube Downloader App Icon Generator

Generates a professional .icns icon for the macOS .app bundle.
Uses Python's built-in tkinter to draw the icon, then converts
to .icns using macOS native tools (sips + iconutil).

Icon design: Red rounded rectangle background with white play button
triangle and a blue download arrow overlay.
"""

import tkinter as tk
import os
import subprocess
import sys
import math
import tempfile


def create_icon_png(size=1024, output_path="icon_1024.png"):
    """
    Draw the YouTube Downloader icon using tkinter Canvas and save as PNG.

    Design:
    - Red rounded-rectangle background (YouTube-style)
    - White play triangle
    - Blue/cyan download arrow at bottom-right
    """
    # Create a hidden tkinter root
    root = tk.Tk()
    root.withdraw()

    canvas = tk.Canvas(root, width=size, height=size, highlightthickness=0)
    canvas.pack()

    # --- Background: rounded rectangle (red) ---
    margin = int(size * 0.06)
    radius = int(size * 0.18)
    x0, y0 = margin, margin
    x1, y1 = size - margin, size - margin

    # Draw rounded rectangle using arcs and rectangles
    bg_color = "#CC0000"
    # Four corner arcs
    canvas.create_arc(x0, y0, x0 + 2 * radius, y0 + 2 * radius,
                      start=90, extent=90, fill=bg_color, outline=bg_color)
    canvas.create_arc(x1 - 2 * radius, y0, x1, y0 + 2 * radius,
                      start=0, extent=90, fill=bg_color, outline=bg_color)
    canvas.create_arc(x0, y1 - 2 * radius, x0 + 2 * radius, y1,
                      start=180, extent=90, fill=bg_color, outline=bg_color)
    canvas.create_arc(x1 - 2 * radius, y1 - 2 * radius, x1, y1,
                      start=270, extent=90, fill=bg_color, outline=bg_color)
    # Fill center rectangles
    canvas.create_rectangle(x0 + radius, y0, x1 - radius, y1,
                            fill=bg_color, outline=bg_color)
    canvas.create_rectangle(x0, y0 + radius, x1, y1 - radius,
                            fill=bg_color, outline=bg_color)

    # --- Shadow layer for depth ---
    shadow_color = "#AA0000"
    shadow_h = int(size * 0.03)
    canvas.create_rectangle(x0 + radius, y1 - shadow_h, x1 - radius, y1,
                            fill=shadow_color, outline=shadow_color)
    canvas.create_rectangle(x0, y1 - radius, x0 + radius, y1 - shadow_h,
                            fill=bg_color, outline=bg_color)
    canvas.create_rectangle(x1 - radius, y1 - radius, x1, y1 - shadow_h,
                            fill=bg_color, outline=bg_color)

    # --- White play triangle (centered, slightly left to make room for arrow) ---
    cx = size * 0.46
    cy = size * 0.46
    tri_size = size * 0.28

    # Equilateral-ish play triangle pointing right
    p1 = (cx - tri_size * 0.4, cy - tri_size * 0.55)
    p2 = (cx - tri_size * 0.4, cy + tri_size * 0.55)
    p3 = (cx + tri_size * 0.55, cy)

    # Shadow for triangle
    offset = int(size * 0.008)
    canvas.create_polygon(
        p1[0] + offset, p1[1] + offset,
        p2[0] + offset, p2[1] + offset,
        p3[0] + offset, p3[1] + offset,
        fill="#990000", outline="#990000"
    )
    # Main triangle
    canvas.create_polygon(
        p1[0], p1[1], p2[0], p2[1], p3[0], p3[1],
        fill="white", outline="white"
    )

    # --- Download arrow (bottom-right area) ---
    arrow_cx = size * 0.72
    arrow_cy = size * 0.72
    arrow_scale = size * 0.18

    # Arrow shaft (vertical line)
    shaft_w = arrow_scale * 0.22
    shaft_top = arrow_cy - arrow_scale * 0.55
    shaft_bot = arrow_cy + arrow_scale * 0.15

    # Arrow color - bright cyan/blue
    arrow_color = "#00BFFF"
    arrow_shadow = "#0088BB"

    # Shadow
    so = int(size * 0.006)
    canvas.create_rectangle(
        arrow_cx - shaft_w / 2 + so, shaft_top + so,
        arrow_cx + shaft_w / 2 + so, shaft_bot + so,
        fill=arrow_shadow, outline=arrow_shadow
    )

    # Shaft
    canvas.create_rectangle(
        arrow_cx - shaft_w / 2, shaft_top,
        arrow_cx + shaft_w / 2, shaft_bot,
        fill=arrow_color, outline=arrow_color
    )

    # Arrowhead (downward pointing triangle)
    ah_w = arrow_scale * 0.55
    ah_h = arrow_scale * 0.35
    ah_top = shaft_bot - shaft_w * 0.3

    # Shadow
    canvas.create_polygon(
        arrow_cx - ah_w / 2 + so, ah_top + so,
        arrow_cx + ah_w / 2 + so, ah_top + so,
        arrow_cx + so, ah_top + ah_h + so,
        fill=arrow_shadow, outline=arrow_shadow
    )
    # Main arrowhead
    canvas.create_polygon(
        arrow_cx - ah_w / 2, ah_top,
        arrow_cx + ah_w / 2, ah_top,
        arrow_cx, ah_top + ah_h,
        fill=arrow_color, outline=arrow_color
    )

    # Base line (horizontal line under arrow)
    base_y = ah_top + ah_h + arrow_scale * 0.08
    base_w = ah_w * 0.9
    base_h = arrow_scale * 0.08

    canvas.create_rectangle(
        arrow_cx - base_w / 2 + so, base_y + so,
        arrow_cx + base_w / 2 + so, base_y + base_h + so,
        fill=arrow_shadow, outline=arrow_shadow
    )
    canvas.create_rectangle(
        arrow_cx - base_w / 2, base_y,
        arrow_cx + base_w / 2, base_y + base_h,
        fill=arrow_color, outline=arrow_color
    )

    # --- Render and save ---
    root.update()

    # Save as PostScript first, then convert
    ps_path = output_path.replace(".png", ".ps")
    canvas.postscript(file=ps_path, colormode="color",
                      width=size, height=size,
                      pagewidth=size, pageheight=size)

    root.destroy()

    return ps_path


def ps_to_png(ps_path, png_path, size=1024):
    """Convert PostScript to PNG using sips or other available tools."""
    # Try using Python's built-in approach with ImageMagick or sips
    # First check if 'convert' (ImageMagick) is available
    try:
        result = subprocess.run(
            ["which", "magick"], capture_output=True, text=True
        )
        if result.returncode == 0:
            subprocess.run([
                "magick", ps_path,
                "-resize", f"{size}x{size}",
                "-background", "none",
                "-flatten",
                png_path
            ], check=True)
            return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass

    # Try convert (older ImageMagick)
    try:
        result = subprocess.run(
            ["which", "convert"], capture_output=True, text=True
        )
        if result.returncode == 0:
            subprocess.run([
                "convert", ps_path,
                "-resize", f"{size}x{size}",
                "-background", "none",
                "-flatten",
                png_path
            ], check=True)
            return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass

    return False


def create_icon_with_pil(size=1024, output_path="icon_1024.png"):
    """
    Fallback: Create icon using PIL/Pillow if available.
    This produces better quality than the tkinter approach.
    """
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return False

    # Create a fully opaque working layer and a separate alpha mask
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    content = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(content)

    margin = int(size * 0.06)
    radius = int(size * 0.18)

    # Background rounded rectangle
    bg_color = (204, 0, 0, 255)
    draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin],
        radius=radius,
        fill=bg_color
    )

    # Subtle gradient effect - darker at bottom (drawn within the shape)
    gradient_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad_draw = ImageDraw.Draw(gradient_layer)
    gradient_height = int(size * 0.25)
    for i in range(gradient_height):
        y = size - margin - 1 - i
        if y < margin:
            break
        alpha = int(35 * (1 - i / gradient_height))
        grad_draw.line(
            [(margin, y), (size - margin, y)],
            fill=(0, 0, 0, alpha)
        )

    # Composite gradient onto content using the rounded rect as mask
    # Create mask from the rounded rectangle shape
    mask = Image.new("L", (size, size), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin],
        radius=radius,
        fill=255
    )

    content = Image.composite(
        Image.alpha_composite(content, gradient_layer),
        content,
        mask
    )
    draw = ImageDraw.Draw(content)

    # White play triangle (centered slightly left and up to make room for arrow)
    cx = size * 0.45
    cy = size * 0.44
    tri_size = size * 0.30

    triangle = [
        (cx - tri_size * 0.38, cy - tri_size * 0.55),
        (cx - tri_size * 0.38, cy + tri_size * 0.55),
        (cx + tri_size * 0.52, cy),
    ]

    # Triangle shadow
    shadow_offset = int(size * 0.01)
    shadow_tri = [(x + shadow_offset, y + shadow_offset) for x, y in triangle]
    draw.polygon(shadow_tri, fill=(120, 0, 0, 100))

    # Main triangle
    draw.polygon(triangle, fill=(255, 255, 255, 255))

    # Download arrow (bottom-right quadrant)
    arrow_cx = size * 0.73
    arrow_cy = size * 0.70
    arrow_scale = size * 0.20

    # Arrow color - bright cyan/blue
    arrow_color = (0, 200, 255, 255)
    arrow_outline = (255, 255, 255, 200)
    arrow_shadow_color = (0, 80, 140, 160)

    # Shadow offset
    so = int(size * 0.008)

    # Arrow shaft
    shaft_w = arrow_scale * 0.24
    shaft_top = arrow_cy - arrow_scale * 0.52
    shaft_bot = arrow_cy + arrow_scale * 0.12

    # Shaft shadow
    draw.rectangle(
        [arrow_cx - shaft_w / 2 + so, shaft_top + so,
         arrow_cx + shaft_w / 2 + so, shaft_bot + so],
        fill=arrow_shadow_color
    )
    # Shaft main
    draw.rectangle(
        [arrow_cx - shaft_w / 2, shaft_top,
         arrow_cx + shaft_w / 2, shaft_bot],
        fill=arrow_color
    )

    # Arrowhead (downward pointing triangle)
    ah_w = arrow_scale * 0.60
    ah_h = arrow_scale * 0.38
    ah_top = shaft_bot - shaft_w * 0.25

    arrow_head = [
        (arrow_cx - ah_w / 2, ah_top),
        (arrow_cx + ah_w / 2, ah_top),
        (arrow_cx, ah_top + ah_h),
    ]
    # Shadow
    shadow_ah = [(x + so, y + so) for x, y in arrow_head]
    draw.polygon(shadow_ah, fill=arrow_shadow_color)
    # Main arrowhead
    draw.polygon(arrow_head, fill=arrow_color)

    # Base/tray line under arrow
    base_y = ah_top + ah_h + arrow_scale * 0.10
    base_w = ah_w * 1.0
    base_h = arrow_scale * 0.09

    # Shadow
    draw.rounded_rectangle(
        [arrow_cx - base_w / 2 + so, base_y + so,
         arrow_cx + base_w / 2 + so, base_y + base_h + so],
        radius=int(base_h / 2),
        fill=arrow_shadow_color
    )
    # Main base
    draw.rounded_rectangle(
        [arrow_cx - base_w / 2, base_y,
         arrow_cx + base_w / 2, base_y + base_h],
        radius=int(base_h / 2),
        fill=arrow_color
    )

    # Apply the rounded rectangle mask to the final image
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    img.paste(content, (0, 0), mask)

    img.save(output_path, "PNG")
    return True


def png_to_icns(png_path, icns_path):
    """
    Convert a 1024x1024 PNG to .icns using macOS native iconutil.
    Creates the required .iconset directory with all sizes.
    """
    iconset_dir = png_path.replace(".png", ".iconset")
    os.makedirs(iconset_dir, exist_ok=True)

    # Required icon sizes for macOS .iconset
    sizes = [
        ("icon_16x16.png", 16),
        ("icon_16x16@2x.png", 32),
        ("icon_32x32.png", 32),
        ("icon_32x32@2x.png", 64),
        ("icon_128x128.png", 128),
        ("icon_128x128@2x.png", 256),
        ("icon_256x256.png", 256),
        ("icon_256x256@2x.png", 512),
        ("icon_512x512.png", 512),
        ("icon_512x512@2x.png", 1024),
    ]

    for filename, target_size in sizes:
        out_file = os.path.join(iconset_dir, filename)
        subprocess.run([
            "sips", "-z", str(target_size), str(target_size),
            png_path, "--out", out_file
        ], check=True, capture_output=True)

    # Convert iconset to icns
    subprocess.run([
        "iconutil", "-c", "icns", iconset_dir, "-o", icns_path
    ], check=True, capture_output=True)

    # Cleanup iconset directory
    import shutil
    shutil.rmtree(iconset_dir, ignore_errors=True)

    print(f"  Created: {icns_path}")


def main():
    """Main entry point for icon generation."""
    # Determine paths
    script_dir = os.path.dirname(os.path.abspath(__file__))
    project_dir = os.path.dirname(script_dir)

    build_dir = os.path.join(project_dir, "build", "icon")
    os.makedirs(build_dir, exist_ok=True)

    png_path = os.path.join(build_dir, "icon_1024.png")
    icns_path = os.path.join(
        project_dir, "YouTubeDownloader.app", "Contents", "Resources", "app.icns"
    )

    # Ensure Resources directory exists
    os.makedirs(os.path.dirname(icns_path), exist_ok=True)

    print("Generating YouTube Downloader icon...")

    # Strategy 1: Try PIL/Pillow (best quality)
    if create_icon_with_pil(size=1024, output_path=png_path):
        print("  Used PIL/Pillow for icon generation.")
    else:
        # Strategy 2: Use tkinter + convert
        print("  PIL not available, trying tkinter approach...")
        ps_path = create_icon_png(size=1024, output_path=png_path)
        if not ps_to_png(ps_path, png_path, size=1024):
            print("  ERROR: Could not convert PS to PNG.")
            print("  Please install Pillow: pip install Pillow")
            sys.exit(1)
        # Cleanup PS file
        if os.path.exists(ps_path):
            os.remove(ps_path)
        print("  Used tkinter + ImageMagick for icon generation.")

    if not os.path.exists(png_path):
        print("ERROR: PNG file was not created.")
        sys.exit(1)

    print(f"  PNG created: {png_path}")

    # Convert to icns
    print("Converting to .icns format...")
    png_to_icns(png_path, icns_path)

    print("Icon generation complete!")
    return icns_path


if __name__ == "__main__":
    main()
