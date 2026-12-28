import os
import subprocess
import tempfile
import logging
import textwrap
import urllib.request

from pathlib import Path

import cloudinary
import cloudinary.uploader
import imageio_ffmpeg

from PIL import Image, ImageDraw, ImageFont, ImageOps


# ---------------- BASIC CONFIGURATION ----------------

BASE_DIR = Path(__file__).resolve().parent

WIDTH_HORIZONTAL = 1280
HEIGHT_HORIZONTAL = 720

WIDTH_VERTICAL = 720
HEIGHT_VERTICAL = 1280

FPS = 24
SLIDE_DURATION = 3

OUTPUT_FOLDER = "vinayak-photography/invitations"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ---------------- THEME CONFIGURATION ----------------

THEMES = {
    "royal_gold": {
        "background": (45, 29, 23),
        "gold": (212, 175, 95),
        "text": (255, 245, 220)
    },

    "traditional": {
        "background": (105, 22, 35),
        "gold": (245, 190, 90),
        "text": (255, 245, 220)
    },

    "floral": {
        "background": (250, 235, 235),
        "gold": (180, 105, 115),
        "text": (75, 45, 55)
    },

    "luxury_maroon": {
        "background": (65, 12, 28),
        "gold": (220, 175, 105),
        "text": (255, 240, 220)
    },

    "minimal_ivory": {
        "background": (250, 246, 237),
        "gold": (150, 108, 48),
        "text": (65, 49, 35)
    }
}


# ---------------- DATA HELPERS ----------------

def get_value(data, *keys, default=""):
    if not isinstance(data, dict):
        return default

    for key in keys:
        value = data.get(key)

        if value is not None and value != "":
            return value

    return default


def get_font(size, bold=False):
    font_names = []

    if bold:
        font_names.extend([
            "DejaVuSans-Bold.ttf",
            "Arial Bold.ttf"
        ])
    else:
        font_names.extend([
            "DejaVuSans.ttf",
            "Arial.ttf"
        ])

    font_locations = [
        "/usr/share/fonts/truetype/dejavu/",
        "/usr/share/fonts/truetype/liberation2/",
        "C:/Windows/Fonts/"
    ]

    for folder in font_locations:
        for name in font_names:
            path = Path(folder) / name

            if path.exists():
                try:
                    return ImageFont.truetype(str(path), size)
                except Exception:
                    pass

    return ImageFont.load_default()


def get_design(invitation):
    theme_name = str(
        get_value(
            invitation,
            "theme",
            "design",
            "template",
            default="royal_gold"
        )
    ).lower().replace(" ", "_")

    aliases = {
        "royal": "royal_gold",
        "gold": "royal_gold",
        "traditional_indian": "traditional",
        "maroon": "luxury_maroon",
        "ivory": "minimal_ivory",
        "minimal": "minimal_ivory"
    }

    theme_name = aliases.get(theme_name, theme_name)

    return THEMES.get(theme_name, THEMES["royal_gold"])


def get_color(value, default):
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            return tuple(
                max(0, min(255, int(v)))
                for v in value[:3]
            )
        except Exception:
            return default

    if isinstance(value, str):
        value = value.strip().lstrip("#")

        if len(value) == 6:
            try:
                return tuple(
                    int(value[i:i + 2], 16)
                    for i in (0, 2, 4)
                )
            except Exception:
                pass

    return default


# ---------------- TEXT DRAWING ----------------

def draw_center(draw, text, y, font, fill, width):
    text = str(text or "").strip()

    if not text:
        return

    bbox = draw.textbbox((0, 0), text, font=font)
    text_width = bbox[2] - bbox[0]

    x = (width - text_width) // 2

    draw.text(
        (x, y),
        text,
        font=font,
        fill=fill
    )


def wrap_text(text, max_chars=35):
    text = str(text or "").strip()

    if not text:
        return []

    return textwrap.wrap(
        text,
        width=max_chars,
        break_long_words=False
    )


def draw_wrapped_center(
    draw,
    text,
    y,
    font,
    fill,
    width,
    max_chars=35,
    line_gap=12
):
    for line in wrap_text(text, max_chars):
        draw_center(
            draw,
            line,
            y,
            font,
            fill,
            width
        )

        y += font.size + line_gap

    return y


# ---------------- PHOTO DOWNLOAD ----------------

def download_photo(photo_url, destination):
    if not photo_url:
        return None

    try:
        request = urllib.request.Request(
            str(photo_url),
            headers={
                "User-Agent": "Mozilla/5.0"
            }
        )

        with urllib.request.urlopen(
            request,
            timeout=30
        ) as response:
            image_data = response.read()

        with open(destination, "wb") as file:
            file.write(image_data)

        image = Image.open(destination)
        image.verify()

        return destination

    except Exception as error:
        logger.warning("Couple photo download failed: %s", error)
        return None


# ---------------- SLIDE DESIGN ----------------

def create_slide(
    title,
    subtitle,
    details,
    width,
    height,
    design,
    photo_path=None
):
    background = design["background"]
    gold = design["gold"]
    text_color = design["text"]

    image = Image.new(
        "RGB",
        (width, height),
        background
    )

    draw = ImageDraw.Draw(image)

    margin = int(width * 0.07)

    border_width = max(2, width // 400)

    draw.rectangle(
        (
            margin,
            margin,
            width - margin,
            height - margin
        ),
        outline=gold,
        width=border_width
    )

    draw.rectangle(
        (
            margin + 12,
            margin + 12,
            width - margin - 12,
            height - margin - 12
        ),
        outline=gold,
        width=1
    )

    title_font = get_font(
        max(32, int(width * 0.055)),
        bold=True
    )

    subtitle_font = get_font(
        max(24, int(width * 0.035))
    )

    detail_font = get_font(
        max(20, int(width * 0.027))
    )

    small_font = get_font(
        max(18, int(width * 0.022))
    )

    current_y = int(height * 0.13)

    draw_center(
        draw,
        title,
        current_y,
        title_font,
        gold,
        width
    )

    current_y += int(height * 0.11)

    if photo_path and os.path.exists(photo_path):
        try:
            photo = Image.open(photo_path).convert("RGB")

            photo_width = int(width * 0.42)
            photo_height = int(height * 0.32)

            photo = ImageOps.fit(
                photo,
                (photo_width, photo_height)
            )

            photo_x = (width - photo_width) // 2

            image.paste(
                photo,
                (photo_x, current_y)
            )

            draw.rectangle(
                (
                    photo_x - 4,
                    current_y - 4,
                    photo_x + photo_width + 4,
                    current_y + photo_height + 4
                ),
                outline=gold,
                width=4
            )

            current_y += photo_height + int(height * 0.07)

        except Exception as error:
            logger.warning("Photo placement failed: %s", error)

    draw_center(
        draw,
        subtitle,
        current_y,
        subtitle_font,
        text_color,
        width
    )

    current_y += int(height * 0.09)

    for detail in details:
        if not detail:
            continue

        current_y = draw_wrapped_center(
            draw,
            detail,
            current_y,
            detail_font,
            text_color,
            width,
            max_chars=32 if width < height else 55
        )

        current_y += int(height * 0.025)

        if current_y > height - int(height * 0.16):
            break

    footer_y = height - int(height * 0.12)

    draw_center(
        draw,
        "With Love & Blessings",
        footer_y,
        small_font,
        gold,
        width
    )

    return image


# ---------------- INVITATION SLIDES ----------------

def make_slides(
    invitation,
    width,
    height,
    design,
    photo_path=None
):
    bride = get_value(
        invitation,
        "bride_name",
        "bride",
        default="Bride"
    )

    groom = get_value(
        invitation,
        "groom_name",
        "groom",
        default="Groom"
    )

    wedding_date = get_value(
        invitation,
        "wedding_date",
        "date",
        default=""
    )

    wedding_time = get_value(
        invitation,
        "wedding_time",
        "time",
        default=""
    )

    venue = get_value(
        invitation,
        "venue",
        "location",
        "address",
        default=""
    )

    message = get_value(
        invitation,
        "message",
        "invitation_message",
        default="You are cordially invited to celebrate our special day."
    )

    event_name = get_value(
        invitation,
        "event_name",
        "function_name",
        default="Wedding Celebration"
    )

    events = get_value(
        invitation,
        "events",
        "functions",
        default=[]
    )

    slides = []

    slides.append(
        create_slide(
            "Wedding Invitation",
            "Together Forever",
            [
                str(groom),
                "&",
                str(bride),
                str(wedding_date)
            ],
            width,
            height,
            design,
            photo_path
        )
    )

    slides.append(
        create_slide(
            "You Are Invited",
            str(event_name),
            [
                str(message),
                "Date: " + str(wedding_date),
                "Time: " + str(wedding_time),
                "Venue: " + str(venue)
            ],
            width,
            height,
            design
        )
    )

    event_details = []

    if isinstance(events, list):
        for event in events[:8]:
            if isinstance(event, dict):
                name = get_value(
                    event,
                    "name",
                    "title",
                    "event",
                    default="Wedding Function"
                )

                date = get_value(
                    event,
                    "date",
                    default=""
                )

                time = get_value(
                    event,
                    "time",
                    default=""
                )

                event_details.append(
                    " • ".join(
                        str(value)
                        for value in (name, date, time)
                        if value
                    )
                )

            else:
                event_details.append(str(event))

    if event_details:
        slides.append(
            create_slide(
                "Wedding Celebrations",
                "Our Special Events",
                event_details,
                width,
                height,
                design
            )
        )

    slides.append(
        create_slide(
            "Save The Date",
            str(wedding_date),
            [
                str(groom) + " & " + str(bride),
                str(venue),
                "We look forward to celebrating with you."
            ],
            width,
            height,
            design,
            photo_path
        )
    )

    return slides


# ---------------- VIDEO ENCODING ----------------

def encode_video(slides, output_path, width, height):
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    command = [
        ffmpeg,
        "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{width}x{height}",
        "-r", str(FPS),
        "-i", "-",
        "-an",
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        output_path
    ]

    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE
    )

    try:
        for slide in slides:
            slide = slide.convert("RGB").resize(
                (width, height)
            )

            frame_data = slide.tobytes()

            for _ in range(FPS * SLIDE_DURATION):
                process.stdin.write(frame_data)

        process.stdin.close()

        error_output = process.stderr.read().decode(
            "utf-8",
            errors="ignore"
        )

        return_code = process.wait()

        if return_code != 0:
            raise RuntimeError(
                "FFmpeg video encoding failed: " + error_output[-2000:]
            )

    except Exception:
        if process.poll() is None:
            process.kill()

        raise


# ---------------- OPTIONAL BACKGROUND MUSIC ----------------

def add_music(video_path, music_path, output_path):
    if not music_path or not os.path.exists(music_path):
        return False

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    command = [
        ffmpeg,
        "-y",
        "-i", video_path,
        "-stream_loop", "-1",
        "-i", music_path,
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-movflags", "+faststart",
        output_path
    ]

    try:
        result = subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=180
        )

        if result.returncode == 0 and os.path.exists(output_path):
            if os.path.getsize(output_path) > 1000:
                return True

        logger.warning(
            "Music processing failed: %s",
            result.stderr.decode(
                "utf-8",
                errors="ignore"
            )[-1500:]
        )

    except Exception as error:
        logger.warning("Music processing error: %s", error)

    return False


# ---------------- CLOUDINARY CONFIGURATION ----------------

def configure_cloudinary():
    cloudinary_url = os.environ.get("CLOUDINARY_URL")

    if cloudinary_url:
        cloudinary.config(
            cloudinary_url=cloudinary_url,
            secure=True
        )
        return

    cloudinary.config(
        cloud_name=os.environ.get("CLOUDINARY_CLOUD_NAME"),
        api_key=os.environ.get("CLOUDINARY_API_KEY"),
        api_secret=os.environ.get("CLOUDINARY_API_SECRET"),
        secure=True
    )


# ---------------- MAIN VIDEO GENERATOR ----------------

def generate_invitation_video(invitation):

    if not isinstance(invitation, dict):
        raise ValueError("Invitation data must be a dictionary.")

    configure_cloudinary()

    if not cloudinary.config().cloud_name:
        raise RuntimeError("Cloudinary configuration is missing.")

    layout = str(
        get_value(
            invitation,
            "layout",
            "orientation",
            default="vertical"
        )
    ).lower()

    if layout in ("horizontal", "landscape", "16:9"):
        width = WIDTH_HORIZONTAL
        height = HEIGHT_HORIZONTAL
    else:
        width = WIDTH_VERTICAL
        height = HEIGHT_VERTICAL

    design = get_design(invitation)

    design["background"] = get_color(
        get_value(
            invitation,
            "background_color",
            "bg_color"
        ),
        design["background"]
    )

    design["gold"] = get_color(
        get_value(
            invitation,
            "accent_color",
            "gold_color"
        ),
        design["gold"]
    )

    design["text"] = get_color(
        get_value(
            invitation,
            "text_color"
        ),
        design["text"]
    )

    photo_url = get_value(
        invitation,
        "couple_photo",
        "photo_url",
        "image_url",
        "photo",
        default=""
    )

    music_enabled = get_value(
        invitation,
        "music_enabled",
        "music",
        default=True
    )

    if isinstance(music_enabled, str):
        music_enabled = music_enabled.lower() in (
            "true",
            "1",
            "yes",
            "on"
        )

    with tempfile.TemporaryDirectory() as temp_dir:

        photo_path = None

        if photo_url:
            photo_destination = os.path.join(
                temp_dir,
                "couple_photo.jpg"
            )

            photo_path = download_photo(
                photo_url,
                photo_destination
            )

        video_path = os.path.join(
            temp_dir,
            "invitation.mp4"
        )

        final_path = os.path.join(
            temp_dir,
            "invitation_final.mp4"
        )

        slides = make_slides(
            invitation,
            width,
            height,
            design,
            photo_path
        )

        if not slides:
            raise RuntimeError("No invitation slides were generated.")

        logger.info("Generating invitation video.")

        encode_video(
            slides,
            video_path,
            width,
            height
        )

        upload_path = video_path

        if music_enabled:
            music_path = BASE_DIR / "static" / "wedding_music.mp3"

            music_success = add_music(
                video_path,
                str(music_path),
                final_path
            )

            if music_success:
                upload_path = final_path
            else:
                logger.warning(
                    "Uploading invitation video without music."
                )

        logger.info("Uploading invitation video to Cloudinary.")

        result = cloudinary.uploader.upload(
            upload_path,
            resource_type="video",
            folder=OUTPUT_FOLDER,
            format="mp4",
            timeout=300
        )

        if not isinstance(result, dict):
            raise RuntimeError("Cloudinary upload returned an invalid result.")

        video_url = result.get("secure_url")
        public_id = result.get("public_id")

        if not video_url or not public_id:
            raise RuntimeError("Cloudinary upload did not return video details.")

        logger.info("Invitation video uploaded successfully.")

        return {
            "url": video_url,
            "public_id": public_id
        }
