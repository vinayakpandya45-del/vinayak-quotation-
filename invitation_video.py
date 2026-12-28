import os
import subprocess
import tempfile
import logging
from pathlib import Path

import cloudinary
import cloudinary.uploader
import imageio_ffmpeg

from PIL import Image, ImageDraw, ImageFont


WIDTH = 1280
HEIGHT = 720

BACKGROUND = (250, 246, 237)
GOLD = (150, 108, 48)
DARK = (65, 49, 35)


def get_value(data, key, default=""):
    value = data.get(key, default)

    if isinstance(value, list):
        return str(value[0]) if value else default

    return str(value)


def get_font(size):
    font_paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    ]

    for path in font_paths:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)

    return ImageFont.load_default()


def draw_center(draw, text, y, font, fill):
    text = str(text)

    box = draw.textbbox((0, 0), text, font=font)
    width = box[2] - box[0]

    draw.text(
        ((WIDTH - width) // 2, y),
        text,
        font=font,
        fill=fill
    )


def create_slide(lines, path):

    image = Image.new(
        "RGB",
        (WIDTH, HEIGHT),
        BACKGROUND
    )

    draw = ImageDraw.Draw(image)

    draw.rounded_rectangle(
        (35, 35, WIDTH - 35, HEIGHT - 35),
        radius=25,
        outline=GOLD,
        width=3
    )

    draw_center(
        draw,
        "WEDDING INVITATION",
        100,
        get_font(30),
        GOLD
    )

    y = 230

    for text, size in lines:

        if not text:
            continue

        draw_center(
            draw,
            text,
            y,
            get_font(size),
            DARK
        )

        y += size + 35

    draw_center(
        draw,
        "With Love & Blessings",
        590,
        get_font(25),
        GOLD
    )

    image.save(path, quality=95)


def generate_invitation_video(invitation):

    cloudinary.config(secure=True)

    data = invitation.get("data", {})

    couple = data.get("couple", {})
    wedding = data.get("wedding", {})
    story = data.get("story", {})
    events = data.get("events", {})

    groom = (
        get_value(couple, "groom_first_name")
        + " "
        + get_value(couple, "groom_last_name")
    ).strip()

    bride = (
        get_value(couple, "bride_first_name")
        + " "
        + get_value(couple, "bride_last_name")
    ).strip()

    wedding_date = get_value(wedding, "wedding_date")
    wedding_time = get_value(wedding, "wedding_time")
    venue = get_value(wedding, "wedding_venue")
    address = get_value(wedding, "wedding_address")

    slides = []

    slides.append([
        ("You Are Invited", 48),
        (groom or "Groom", 65),
        ("&", 45),
        (bride or "Bride", 65)
    ])

    slides.append([
        ("Together With Their Families", 42),
        ("Request The Pleasure", 38),
        ("Of Your Company", 38)
    ])

    slides.append([
        ("Wedding Celebration", 48),
        (wedding_date, 42),
        (wedding_time, 35),
        (venue, 38),
        (address[:65], 25)
    ])

    event_names = events.get("event_name[]", [])
    event_dates = events.get("event_date[]", [])
    event_times = events.get("event_time[]", [])
    event_venues = events.get("event_venue[]", [])

    if not isinstance(event_names, list):
        event_names = [event_names]

    if not isinstance(event_dates, list):
        event_dates = [event_dates]

    if not isinstance(event_times, list):
        event_times = [event_times]

    if not isinstance(event_venues, list):
        event_venues = [event_venues]

    for index, name in enumerate(event_names[:4]):

        date = event_dates[index] if index < len(event_dates) else ""
        time = event_times[index] if index < len(event_times) else ""
        place = event_venues[index] if index < len(event_venues) else ""

        slides.append([
            (str(name), 48),
            (str(date), 38),
            (str(time), 32),
            (str(place), 32)
        ])

    story_text = get_value(story, "story_text")

    if story_text:

        slides.append([
            ("Our Story", 48),
            (story_text[:75], 30)
        ])

    slides.append([
        ("We Look Forward", 45),
        ("To Celebrating With You", 42),
        (groom + " & " + bride, 50)
    ])

    try:

        with tempfile.TemporaryDirectory() as temp_dir:

            for index, lines in enumerate(slides):

                slide_path = os.path.join(
                    temp_dir,
                    f"slide_{index:03d}.png"
                )

                create_slide(lines, slide_path)

            output_path = os.path.join(
                temp_dir,
                "invitation.mp4"
            )

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

            command = [
                ffmpeg,
                "-y",
                "-framerate", "1/4",
                "-i", os.path.join(temp_dir, "slide_%03d.png"),
                "-vf", "scale=1280:720,format=yuv420p",
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                output_path
            ]

            subprocess.run(
                command,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )

            result = cloudinary.uploader.upload(
                output_path,
                resource_type="video",
                folder="vinayak-photography/invitations",
                public_id="invitation_" + invitation["id"],
                overwrite=True
            )

            return {
                "url": result["secure_url"],
                "public_id": result["public_id"]
            }

    except Exception:

        logging.exception("INVITATION VIDEO GENERATION FAILED")

        raise
