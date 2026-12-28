import os
import subprocess
import tempfile
import logging
import urllib.request

from urllib.parse import urlparse
from pathlib import Path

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

        y += text_height + 15

    return y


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

        y = int(height * 0.22)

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


def run_ffmpeg(command):

    logging.info(
        "Starting invitation video rendering"
    )

    try:

        result = subprocess.run(
            command,
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=600
        )

        logging.info(
            "FFMPEG VIDEO CREATED SUCCESSFULLY"
        )

        return result

    except subprocess.CalledProcessError as error:

        logging.error(
            "FFMPEG RETURN CODE: %s",
            error.returncode
        )

        logging.error(
            "FFMPEG ERROR OUTPUT:\n%s",
            error.stderr[-8000:] if error.stderr else "No stderr"
        )

        logging.error(
            "FFMPEG COMMAND: %s",
            command
        )

        raise RuntimeError(
            "FFmpeg video generation failed"
        ) from error

    except subprocess.TimeoutExpired as error:

        logging.error(
            "FFMPEG VIDEO GENERATION TIMEOUT"
        )

        raise RuntimeError(
            "Video generation timed out"
        ) from error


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

    # VIDEO FORMAT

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

    # THEME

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

    # COUPLE PHOTO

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

    # SLIDES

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

            # COUPLE PHOTO DOWNLOAD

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

                "-framerate", "1/4",

                "-start_number", "0",

                "-i",
                os.path.join(
                    temp_dir,
                    "slide_%03d.png"
                )

            ]

            # CHECK MUSIC FILE

            has_music = (
                music_enabled
                and MUSIC_FILE.is_file()
                and MUSIC_FILE.stat().st_size > 1000
            )

            if has_music:

                logging.info(
                    "Wedding music enabled: %s",
                    MUSIC_FILE
                )

                command.extend(
                    [
                        "-stream_loop", "-1",
                        "-i", str(MUSIC_FILE)
                    ]
                )

            else:

                logging.info(
                    "Wedding music disabled or file missing"
                )

            # VIDEO OUTPUT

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
                        "-af", "volume=0.22,afade=t=in:st=0:d=2"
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

            # RUN FFMPEG

            run_ffmpeg(command)

            # CHECK VIDEO FILE

            if (
                not os.path.exists(output_path)
                or os.path.getsize(output_path) < 10000
            ):

                raise RuntimeError(
                    "Generated MP4 file is missing or too small"
                )

            logging.info(
                "Invitation MP4 size: %s bytes",
                os.path.getsize(output_path)
            )

            # UPLOAD TO CLOUDINARY

            result = cloudinary.uploader.upload(
                output_path,
                resource_type="video",
                folder="vinayak-photography/invitations",
                public_id="invitation_" + str(invitation["id"]),
                overwrite=True,
                timeout=180
            )

            video_url = result.get("secure_url")

            if not video_url:

                raise RuntimeError(
                    "Cloudinary did not return video URL"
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
