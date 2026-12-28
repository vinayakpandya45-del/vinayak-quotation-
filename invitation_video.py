import os
import subprocess
import tempfile
import logging
import urllib.request

from pathlib import Path
from urllib.parse import urlparse

import cloudinary
import cloudinary.uploader
import imageio_ffmpeg

from PIL import Image, ImageDraw, ImageFont, ImageOps


BASE_DIR = Path(__file__).resolve().parent

MUSIC_FILE = BASE_DIR / "static" / "wedding_music.mp3"


THEMES = {
    "royal_gold": {
        "background": (250, 246, 237),
        "text": (65, 49, 35),
        "accent": (150, 108, 48)
    },
    "floral": {
        "background": (255, 244, 247),
        "text": (105, 58, 75),
        "accent": (190, 115, 140)
    },
    "traditional": {
        "background": (250, 235, 210),
        "text": (110, 45, 25),
        "accent": (175, 95, 30)
    },
    "luxury_maroon": {
        "background": (65, 15, 30),
        "text": (255, 240, 215),
        "accent": (220, 180, 105)
    },
    "minimal_ivory": {
        "background": (255, 253, 245),
        "text": (75, 75, 75),
        "accent": (170, 145, 105)
    }
}


# --------------------------------------------------
# BASIC HELPERS
# --------------------------------------------------

def get_value(data, key, default=""):

    if not isinstance(data, dict):
        return default

    value = data.get(key, default)

    if isinstance(value, list):
        return str(value[0]) if value else default

    return str(value) if value is not None else default


def get_font(size):

    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    ]

    for path in paths:

        if os.path.exists(path):
            return ImageFont.truetype(path, size)

    return ImageFont.load_default()


def get_color(value, default):

    try:

        if isinstance(value, str) and len(value) == 7:

            if value.startswith("#"):

                return tuple(
                    int(value[i:i + 2], 16)
                    for i in (1, 3, 5)
                )

    except (ValueError, TypeError):
        pass

    return default


# --------------------------------------------------
# TEXT HELPERS
# --------------------------------------------------

def wrap_text(draw, text, font, max_width):

    words = str(text).split()

    lines = []

    current = ""

    for word in words:

        test = current + " " + word if current else word

        box = draw.textbbox(
            (0, 0),
            test,
            font=font
        )

        if box[2] - box[0] <= max_width:

            current = test

        else:

            if current:
                lines.append(current)

            current = word

    if current:
        lines.append(current)

    return lines


def draw_center(
    draw,
    text,
    y,
    font,
    fill,
    width,
    max_width
):

    lines = wrap_text(
        draw,
        text,
        font,
        max_width
    )

    for line in lines:

        box = draw.textbbox(
            (0, 0),
            line,
            font=font
        )

        text_width = box[2] - box[0]

        text_height = box[3] - box[1]

        draw.text(
            ((width - text_width) // 2, y),
            line,
            font=font,
            fill=fill
        )

        y += text_height + 12

    return y


# --------------------------------------------------
# COUPLE PHOTO DOWNLOAD
# --------------------------------------------------

def download_couple_photo(photo_url, destination):

    if not photo_url:
        return False

    try:

        parsed = urlparse(photo_url)

        if (
            parsed.scheme != "https"
            or parsed.hostname != "res.cloudinary.com"
        ):

            logging.warning(
                "Invalid couple photo URL"
            )

            return False

        request = urllib.request.Request(
            photo_url,
            headers={
                "User-Agent": "Mozilla/5.0"
            }
        )

        with urllib.request.urlopen(
            request,
            timeout=20
        ) as response:

            content = response.read(
                15 * 1024 * 1024 + 1
            )

        if len(content) > 15 * 1024 * 1024:

            logging.warning(
                "Couple photo exceeds 15 MB"
            )

            return False

        with open(destination, "wb") as file:
            file.write(content)

        with Image.open(destination) as image:
            image.verify()

        return True

    except Exception:

        logging.exception(
            "COUPLE PHOTO DOWNLOAD ERROR"
        )

        return False


# --------------------------------------------------
# COUPLE PHOTO DESIGN
# --------------------------------------------------

def draw_couple_photo(
    image,
    photo_path,
    width,
    height,
    accent
):

    if not photo_path:
        return

    if not os.path.exists(photo_path):
        return

    try:

        size = int(min(width, height) * 0.30)

        photo_size = (size, size)

        with Image.open(photo_path) as original:

            photo = ImageOps.fit(
                original.convert("RGB"),
                photo_size,
                method=Image.Resampling.LANCZOS
            )

        mask = Image.new(
            "L",
            photo_size,
            0
        )

        mask_draw = ImageDraw.Draw(mask)

        mask_draw.ellipse(
            (0, 0, size - 1, size - 1),
            fill=255
        )

        x = (width - size) // 2

        y = int(height * 0.20)

        image.paste(
            photo,
            (x, y),
            mask
        )

        draw = ImageDraw.Draw(image)

        draw.ellipse(
            (
                x - 5,
                y - 5,
                x + size + 5,
                y + size + 5
            ),
            outline=accent,
            width=max(3, int(width * 0.004))
        )

    except Exception:

        logging.exception(
            "COUPLE PHOTO RENDER ERROR"
        )


# --------------------------------------------------
# CREATE VIDEO SLIDE
# --------------------------------------------------

def create_slide(
    lines,
    path,
    width,
    height,
    theme,
    photo_path=None,
    show_photo=False
):

    background = theme["background"]

    text_color = theme["text"]

    accent = theme["accent"]

    image = Image.new(
        "RGB",
        (width, height),
        background
    )

    draw = ImageDraw.Draw(image)

    margin = int(width * 0.045)

    draw.rounded_rectangle(
        (
            margin,
            margin,
            width - margin,
            height - margin
        ),
        radius=25,
        outline=accent,
        width=max(2, int(width * 0.003))
    )

    title_size = max(
        22,
        int(width * 0.032)
    )

    draw_center(
        draw,
        "WEDDING INVITATION",
        int(height * 0.10),
        get_font(title_size),
        accent,
        width,
        width - margin * 4
    )

    if show_photo and photo_path:

        draw_couple_photo(
            image,
            photo_path,
            width,
            height,
            accent
        )

    draw = ImageDraw.Draw(image)

    if show_photo and photo_path:

        y = int(height * 0.57)

    else:

        y = int(height * 0.30)

    for text, size in lines:

        if not text:
            continue

        actual_size = max(
            18,
            int(size * width / 1280)
        )

        font = get_font(actual_size)

        y = draw_center(
            draw,
            text,
            y,
            font,
            text_color,
            width,
            width - margin * 4
        )

        y += int(height * 0.018)

    draw_center(
        draw,
        "With Love & Blessings",
        int(height * 0.90),
        get_font(max(18, int(width * 0.022))),
        accent,
        width,
        width - margin * 4
    )

    image.save(
        path,
        format="PNG"
    )


# --------------------------------------------------
# FFMPEG DIAGNOSTIC
# --------------------------------------------------

def test_ffmpeg(ffmpeg):

    logging.info(
        "Starting FFmpeg diagnostic test"
    )

    version = subprocess.run(
        [ffmpeg, "-version"],
        capture_output=True,
        text=True,
        timeout=30
    )

    logging.info(
        "FFMPEG VERSION:\n%s",
        version.stdout[:2000]
    )

    encoder = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-encoders"
        ],
        capture_output=True,
        text=True,
        timeout=30
    )

    encoder_output = (
        encoder.stdout + "\n" + encoder.stderr
    )

    logging.info(
        "FFMPEG ENCODER TEST CODE: %s",
        encoder.returncode
    )

    logging.info(
        "FFMPEG LIBX264 AVAILABLE: %s",
        "libx264" in encoder_output
    )

    logging.info(
        "FFMPEG MPEG4 AVAILABLE: %s",
        "mpeg4" in encoder_output
    )

    if encoder.returncode != 0:

        logging.error(
            "FFMPEG ENCODER TEST ERROR:\n%s",
            encoder.stderr[-5000:]
        )

    return encoder_output


# --------------------------------------------------
# FFMPEG VIDEO RENDERING
# --------------------------------------------------

def run_ffmpeg(command):

    logging.info(
        "Starting invitation video rendering"
    )

    ffmpeg = command[0]

    encoder_output = test_ffmpeg(ffmpeg)

    encoders = encoder_output

    # FIRST TRY: LIBX264

    attempts = []

    if "libx264" in encoders:

        attempts.append(
            ("libx264", command)
        )

    # SECOND TRY: MPEG4

    if "mpeg4" in encoders:

        fallback = command.copy()

        for index, value in enumerate(fallback):

            if value == "libx264":
                fallback[index] = "mpeg4"

        fallback = [
            value for index, value in enumerate(fallback)
            if value != "-preset" and
            not (
                index > 0 and
                fallback[index - 1] == "-preset"
            )
        ]

        attempts.append(
            ("mpeg4", fallback)
        )

    if not attempts:

        raise RuntimeError(
            "No supported video encoder found in FFmpeg"
        )

    last_error = None

    for encoder_name, current_command in attempts:

        logging.info(
            "Trying video encoder: %s",
            encoder_name
        )

        try:

            result = subprocess.run(
                current_command,
                check=True,
                capture_output=True,
                text=True,
                timeout=600
            )

            logging.info(
                "VIDEO CREATED USING: %s",
                encoder_name
            )

            return result

        except subprocess.CalledProcessError as error:

            last_error = error

            logging.error(
                "ENCODER FAILED: %s",
                encoder_name
            )

            logging.error(
                "FFMPEG RETURN CODE: %s",
                error.returncode
            )

            logging.error(
                "FFMPEG STDOUT:\n%s",
                error.stdout or "EMPTY"
            )

            logging.error(
                "FFMPEG STDERR:\n%s",
                error.stderr or "EMPTY"
            )

            logging.error(
                "Trying next encoder if available"
            )

        except subprocess.TimeoutExpired:

            logging.exception(
                "FFMPEG TIMEOUT"
            )

            raise RuntimeError(
                "Video generation timed out"
            )

    if last_error:

        raise RuntimeError(
            "All available FFmpeg encoders failed"
        ) from last_error

    raise RuntimeError(
        "Video generation failed"
    )


# --------------------------------------------------
# MAIN VIDEO GENERATOR
# --------------------------------------------------

def generate_invitation_video(invitation):

    cloudinary.config(secure=True)

    data = invitation.get("data", {})

    if not isinstance(data, dict):
        data = {}

    couple = data.get("couple", {})

    wedding = data.get("wedding", {})

    story = data.get("story", {})

    events = data.get("events", {})

    design = data.get("design", {})

    if not isinstance(design, dict):
        design = {}

    # VIDEO ORIENTATION

    orientation = get_value(
        design,
        "orientation",
        "horizontal"
    ).lower()

    if orientation == "vertical":

        width = 720
        height = 1280

    else:

        width = 1280
        height = 720

    # DESIGN THEME

    theme_name = get_value(
        design,
        "template",
        "royal_gold"
    )

    theme = THEMES.get(
        theme_name,
        THEMES["royal_gold"]
    ).copy()

    # CUSTOM COLORS

    theme["background"] = get_color(
        design.get("background_color"),
        theme["background"]
    )

    theme["text"] = get_color(
        design.get("text_color"),
        theme["text"]
    )

    theme["accent"] = get_color(
        design.get("accent_color"),
        theme["accent"]
    )

    # MUSIC

    music_enabled = (
        design.get("music_enabled") is True
    )

    # PHOTO

    photo_url = design.get(
        "couple_photo_url",
        ""
    )

    # COUPLE DETAILS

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

    wedding_date = get_value(
        wedding,
        "wedding_date"
    )

    wedding_time = get_value(
        wedding,
        "wedding_time"
    )

    venue = get_value(
        wedding,
        "wedding_venue"
    )

    address = get_value(
        wedding,
        "wedding_address"
    )

    # VIDEO SLIDES

    slides = [

        [
            ("You Are Invited", 48),
            (groom or "Groom", 65),
            ("&", 45),
            (bride or "Bride", 65)
        ],

        [
            ("Together With Their Families", 42),
            ("Request The Pleasure", 38),
            ("Of Your Company", 38)
        ],

        [
            ("Wedding Celebration", 48),
            (wedding_date, 42),
            (wedding_time, 35),
            (venue, 38),
            (address, 25)
        ]

    ]

    # EVENTS

    event_names = events.get(
        "event_name[]",
        []
    )

    event_dates = events.get(
        "event_date[]",
        []
    )

    event_times = events.get(
        "event_time[]",
        []
    )

    event_venues = events.get(
        "event_venue[]",
        []
    )

    if not isinstance(event_names, list):
        event_names = [event_names]

    if not isinstance(event_dates, list):
        event_dates = [event_dates]

    if not isinstance(event_times, list):
        event_times = [event_times]

    if not isinstance(event_venues, list):
        event_venues = [event_venues]

    for index, name in enumerate(event_names[:6]):

        date = (
            event_dates[index]
            if index < len(event_dates)
            else ""
        )

        time = (
            event_times[index]
            if index < len(event_times)
            else ""
        )

        place = (
            event_venues[index]
            if index < len(event_venues)
            else ""
        )

        slides.append(
            [
                (str(name), 48),
                (str(date), 38),
                (str(time), 32),
                (str(place), 32)
            ]
        )

    # STORY

    story_text = get_value(
        story,
        "story_text"
    )

    if story_text:

        slides.append(
            [
                ("Our Story", 48),
                (story_text[:250], 30)
            ]
        )

    # FINAL SLIDE

    slides.append(
        [
            ("We Look Forward", 45),
            ("To Celebrating With You", 42),
            (
                (groom + " & " + bride).strip(" &"),
                50
            )
        ]
    )

    try:

        with tempfile.TemporaryDirectory() as temp_dir:

            # DOWNLOAD COUPLE PHOTO

            photo_path = os.path.join(
                temp_dir,
                "couple_photo.jpg"
            )

            has_photo = download_couple_photo(
                photo_url,
                photo_path
            )

            # CREATE SLIDE IMAGES

            for index, lines in enumerate(slides):

                slide_path = os.path.join(
                    temp_dir,
                    f"slide_{index:03d}.png"
                )

                create_slide(
                    lines,
                    slide_path,
                    width,
                    height,
                    theme,
                    photo_path if has_photo else None,
                    show_photo=(
                        index == 0 and has_photo
                    )
                )

            output_path = os.path.join(
                temp_dir,
                "invitation.mp4"
            )

            # FFMPEG

            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

            duration = len(slides) * 4

            command = [

                ffmpeg,
                "-y",

                "-hide_banner",

                "-loglevel", "warning",

                "-framerate", "1/4",

                "-start_number", "0",

                "-i",
                os.path.join(
                    temp_dir,
                    "slide_%03d.png"
                )

            ]

            # MUSIC FILE CHECK

            has_music = (
                music_enabled
                and MUSIC_FILE.is_file()
                and MUSIC_FILE.stat().st_size > 1000
            )

            if has_music:

                logging.info(
                    "WEDDING MUSIC ENABLED"
                )

                command.extend(
                    [
                        "-stream_loop", "-1",
                        "-i", str(MUSIC_FILE)
                    ]
                )

            else:

                logging.info(
                    "WEDDING MUSIC DISABLED OR FILE MISSING"
                )

            # VIDEO STREAM

            command.extend(
                [
                    "-map", "0:v:0"
                ]
            )

            if has_music:

                command.extend(
                    [
                        "-map", "1:a:0"
                    ]
                )

            command.extend(
                [
                    "-vf",
                    f"scale={width}:{height},format=yuv420p",

                    "-c:v", "libx264",

                    "-preset", "veryfast",

                    "-pix_fmt", "yuv420p",

                    "-r", "25"
                ]
            )

            if has_music:

                command.extend(
                    [
                        "-c:a", "aac",
                        "-b:a", "192k",
                        "-af",
                        "volume=0.22,afade=t=in:st=0:d=2"
                    ]
                )

            command.extend(
                [
                    "-t", str(duration),

                    "-movflags", "+faststart",

                    "-f", "mp4",

                    output_path
                ]
            )

            # RENDER VIDEO

            run_ffmpeg(command)

            # CHECK OUTPUT

            if not os.path.exists(output_path):

                raise RuntimeError(
                    "MP4 file was not created"
                )

            file_size = os.path.getsize(
                output_path
            )

            if file_size < 10000:

                raise RuntimeError(
                    "Generated MP4 file is too small"
                )

            logging.info(
                "INVITATION VIDEO SIZE: %s",
                file_size
            )

            # CLOUDINARY UPLOAD

            result = cloudinary.uploader.upload(
                output_path,
                resource_type="video",
                folder="vinayak-photography/invitations",
                public_id="invitation_" + str(invitation["id"]),
                overwrite=True,
                timeout=180
            )

            video_url = result.get(
                "secure_url"
            )

            if not video_url:

                raise RuntimeError(
                    "Cloudinary video URL missing"
                )

            logging.info(
                "INVITATION VIDEO UPLOADED SUCCESSFULLY"
            )

            return {
                "url": video_url,
                "public_id": result["public_id"]
            }

    except Exception:

        logging.exception(
            "INVITATION VIDEO GENERATION FAILED"
        )

        raise
