import os
import logging
import tempfile
import subprocess
import urllib.request
from pathlib import Path

import av
import numpy as np
import cloudinary
import cloudinary.uploader
import imageio_ffmpeg

from PIL import Image, ImageDraw, ImageFont, ImageOps

#---------------- BASIC CONFIGURATION ----------------

BASE_DIR = Path(file).resolve().parent

MUSIC_FILE = BASE_DIR / "static" / "wedding_music.mp3"

WIDTH = 1280
HEIGHT = 720

FPS = 12
SLIDE_DURATION = 3

MAX_PHOTO_SIZE = 10 * 1024 * 1024

logging.basicConfig(level=logging.INFO)

#---------------- WEDDING THEMES ----------------

THEMES = {
"royal_gold": {
"background": (35, 24, 22),
"gold": (210, 170, 85),
"text": (255, 245, 220)
},

"traditional": {
    "background": (92, 25, 35),
    "gold": (238, 190, 90),
    "text": (255, 240, 215)
},

"floral": {
    "background": (250, 235, 228),
    "gold": (180, 110, 110),
    "text": (75, 48, 55)
},

"luxury_maroon": {
    "background": (55, 10, 25),
    "gold": (220, 175, 105),
    "text": (255, 240, 220)
},

"minimal_ivory": {
    "background": (250, 246, 237),
    "gold": (160, 120, 65),
    "text": (65, 49, 35)
}

}

#---------------- DATA HELPERS ----------------

def get_value(data, key, default=""):

if not isinstance(data, dict):
    return default

value = data.get(key, default)

if isinstance(value, list):
    if value:
        return str(value[0])
    return default

if value is None:
    return default

return str(value)

def get_section(invitation, section):

data = invitation.get("data", {})

if not isinstance(data, dict):
    return {}

result = data.get(section, {})

if not isinstance(result, dict):
    return {}

return result

def get_design(invitation):

data = invitation.get("data", {})

if not isinstance(data, dict):
    return {}

design = data.get("design", {})

if not isinstance(design, dict):
    return {}

return design

def get_font(size=42):

font_paths = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSerif-Regular.ttf"
]

for font_path in font_paths:
    if os.path.exists(font_path):
        try:
            return ImageFont.truetype(font_path, size)
        except Exception:
            pass

return ImageFont.load_default()

def get_color(value, default):

if not value:
    return default

try:
    value = str(value).replace("#", "").strip()

    if len(value) == 6:
        return tuple(
            int(value[index:index + 2], 16)
            for index in (0, 2, 4)
        )

except Exception:
    pass

return default

#---------------- TEXT DESIGN ----------------

def wrap_text(draw, text, font, max_width):

words = str(text).split()

lines = []
current_line = ""

for word in words:

    test_line = (
        current_line + " " + word
    ).strip()

    box = draw.textbbox(
        (0, 0),
        test_line,
        font=font
    )

    if box[2] - box[0] <= max_width:
        current_line = test_line

    else:
        if current_line:
            lines.append(current_line)

        current_line = word

if current_line:
    lines.append(current_line)

return lines

def draw_center(draw, text, y, font, color, width):

lines = wrap_text(
    draw,
    text,
    font,
    width - 100
)

line_height = font.size + 12

for line in lines:

    box = draw.textbbox(
        (0, 0),
        line,
        font=font
    )

    text_width = box[2] - box[0]

    x = (width - text_width) // 2

    draw.text(
        (x, y),
        line,
        font=font,
        fill=color
    )

    y += line_height

return y

#---------------- PHOTO DOWNLOAD ----------------

def download_photo(url):

if not url:
    return None

try:

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0"
        }
    )

    with urllib.request.urlopen(
        request,
        timeout=20
    ) as response:

        content = response.read(
            MAX_PHOTO_SIZE + 1
        )

    if len(content) > MAX_PHOTO_SIZE:
        logging.warning("Couple photo is too large")
        return None

    import io

    image = Image.open(
        io.BytesIO(content)
    ).convert("RGB")

    return image

except Exception:
    logging.exception("Couple photo download failed")
    return None

#---------------- CREATE VIDEO SLIDE ----------------

def create_slide(
lines,
width,
height,
background,
gold,
text_color,
couple_photo=None
):

image = Image.new(
    "RGB",
    (width, height),
    background
)

draw = ImageDraw.Draw(image)

margin = int(width * 0.06)

draw.rectangle(
    (
        margin,
        margin,
        width - margin,
        height - margin
    ),
    outline=gold,
    width=3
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

y = int(height * 0.12)

if couple_photo is not None:

    photo_width = int(width * 0.30)
    photo_height = int(height * 0.38)

    photo = ImageOps.fit(
        couple_photo,
        (photo_width, photo_height)
    )

    photo_x = (width - photo_width) // 2

    image.paste(
        photo,
        (photo_x, y)
    )

    draw.rectangle(
        (
            photo_x - 3,
            y - 3,
            photo_x + photo_width + 3,
            y + photo_height + 3
        ),
        outline=gold,
        width=4
    )

    y += photo_height + 35

total_lines = len(lines)

if total_lines:
    available_height = height - y - int(height * 0.12)

    font_size = min(
        58,
        max(
            24,
            int(available_height / max(total_lines, 1) * 0.55)
        )
    )

    for index, line in enumerate(lines):

        if not line:
            continue

        if index == 0:
            font = get_font(font_size)
            color = gold

        else:
            font = get_font(max(24, font_size - 8))
            color = text_color

        y = draw_center(
            draw,
            line,
            y,
            font,
            color,
            width
        )

        y += 15

return np.array(image)

#---------------- PREPARE INVITATION SLIDES ----------------

def make_slides(invitation, width, height):

couple = get_section(invitation, "couple")
wedding = get_section(invitation, "wedding")
events = get_section(invitation, "events")
story = get_section(invitation, "story")

design = get_design(invitation)

theme_name = get_value(
    design,
    "theme",
    "royal_gold"
)

theme = THEMES.get(
    theme_name,
    THEMES["royal_gold"]
)

background = get_color(
    design.get("background_color"),
    theme["background"]
)

gold = get_color(
    design.get("accent_color"),
    theme["gold"]
)

text_color = get_color(
    design.get("text_color"),
    theme["text"]
)

photo_url = get_value(
    design,
    "couple_photo",
    ""
)

if not photo_url:
    photo_url = get_value(
        story,
        "couple_photo",
        ""
    )

couple_photo = download_photo(photo_url)

slides = []

# ---------------- COUPLE SLIDE ----------------

groom = get_value(
    couple,
    "groom_name",
    "Groom"
)

bride = get_value(
    couple,
    "bride_name",
    "Bride"
)

slides.append(
    create_slide(
        [
            "Wedding Invitation",
            groom + " & " + bride,
            "Together with their families",
            "Request the pleasure of your presence"
        ],
        width,
        height,
        background,
        gold,
        text_color,
        couple_photo
    )
)

# ---------------- WEDDING DETAILS SLIDE ----------------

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
    "venue"
)

address = get_value(
    wedding,
    "address"
)

slides.append(
    create_slide(
        [
            "Wedding Ceremony",
            wedding_date,
            wedding_time,
            venue,
            address
        ],
        width,
        height,
        background,
        gold,
        text_color
    )
)

# ---------------- EVENTS SLIDES ----------------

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

for index, event_name in enumerate(event_names[:5]):

    if not event_name:
        continue

    event_date = (
        event_dates[index]
        if index < len(event_dates)
        else ""
    )

    event_time = (
        event_times[index]
        if index < len(event_times)
        else ""
    )

    event_venue = (
        event_venues[index]
        if index < len(event_venues)
        else ""
    )

    slides.append(
        create_slide(
            [
                "Wedding Celebration",
                str(event_name),
                str(event_date),
                str(event_time),
                str(event_venue)
            ],
            width,
            height,
            background,
            gold,
            text_color
        )
    )

# ---------------- LOVE STORY SLIDE ----------------

story_text = get_value(
    story,
    "story_text"
)

if story_text:

    slides.append(
        create_slide(
            [
                "Our Story",
                story_text,
                groom + " & " + bride
            ],
            width,
            height,
            background,
            gold,
            text_color
        )
    )

# ---------------- CLOSING SLIDE ----------------

slides.append(
    create_slide(
        [
            "Your Presence",
            "Will Make Our Celebration Special",
            groom + " & " + bride,
            "With Love and Blessings"
        ],
        width,
        height,
        background,
        gold,
        text_color,
        couple_photo
    )
)

return slides

#---------------- VIDEO ENCODING ----------------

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
    str(output_path)
]

process = subprocess.Popen(
    command,
    stdin=subprocess.PIPE,
    stdout=subprocess.DEVNULL,
    stderr=subprocess.PIPE
)

try:

    for slide in slides:

        frame = np.ascontiguousarray(
            slide,
            dtype=np.uint8
        )

        for _ in range(FPS * SLIDE_DURATION):
            process.stdin.write(
                frame.tobytes()
            )

    process.stdin.close()

    stderr = process.stderr.read()

    return_code = process.wait(
        timeout=180
    )

    if return_code != 0:
        raise RuntimeError(
            stderr.decode(
                "utf-8",
                errors="replace"
            )
        )

except Exception:

    if process.poll() is None:
        process.kill()

    raise

#---------------- ADD BACKGROUND MUSIC ----------------

def add_music(video_path, output_path, duration):

if not MUSIC_FILE.exists():

    logging.warning(
        "Wedding music file not found: %s",
        MUSIC_FILE
    )

    return False

ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

command = [
    ffmpeg,
    "-y",
    "-loglevel", "error",
    "-i", str(video_path),
    "-stream_loop", "-1",
    "-i", str(MUSIC_FILE),
    "-map", "0:v:0",
    "-map", "1:a:0",
    "-c:v", "copy",
    "-c:a", "aac",
    "-b:a", "128k",
    "-af", "volume=0.22,afade=t=in:st=0:d=2",
    "-t", str(duration),
    "-movflags", "+faststart",
    str(output_path)
]

try:

    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=180
    )

    if result.returncode != 0:

        logging.error(
            "Music FFmpeg error: %s",
            result.stderr.decode(
                "utf-8",
                errors="replace"
            )
        )

        return False

    return True

except Exception:

    logging.exception(
        "Background music could not be added"
    )

    return False

#---------------- MAIN VIDEO GENERATOR ----------------

def generate_invitation_video(invitation):

try:

    design = get_design(invitation)

    orientation = get_value(
        design,
        "orientation",
        "horizontal"
    ).lower()

    if orientation in [
        "vertical",
        "portrait",
        "9:16"
    ]:

        width = 720
        height = 1280

    else:

        width = 1280
        height = 720

    slides = make_slides(
        invitation,
        width,
        height
    )

    if not slides:
        raise ValueError(
            "No invitation slides were created"
        )

    duration = len(slides) * SLIDE_DURATION

    music_setting = get_value(
        design,
        "music_enabled",
        "true"
    ).lower()

    music_enabled = music_setting not in [
        "false",
        "0",
        "off",
        "no"
    ]

    with tempfile.TemporaryDirectory() as temp_dir:

        temp_dir = Path(temp_dir)

        silent_video = temp_dir / "invitation_silent.mp4"

        final_video = temp_dir / "invitation_final.mp4"

        # ---------------- CREATE SILENT VIDEO ----------------

        encode_video(
            slides,
            silent_video,
            width,
            height
        )

        video_to_upload = silent_video

        # ---------------- ADD MUSIC IF ENABLED ----------------

        if music_enabled:

            music_added = add_music(
                silent_video,
                final_video,
                duration
            )

            if music_added:
                video_to_upload = final_video

            else:
                logging.warning(
                    "Music could not be added. Uploading silent video."
                )

        # ---------------- UPLOAD VIDEO TO CLOUDINARY ----------------

        upload_result = cloudinary.uploader.upload(
            str(video_to_upload),
            resource_type="video",
            folder="vinayak-photography/invitations",
            public_id="invitation_" + str(invitation["id"]),
            overwrite=True
        )

        video_url = upload_result.get(
            "secure_url"
        )

        if not video_url:
            raise RuntimeError(
                "Cloudinary did not return video URL"
            )

        return {
            "video_url": video_url,
            "public_id": upload_result.get(
                "public_id"
            )
        }

except Exception:

    logging.exception(
        "Invitation video generation failed"
    )

    raise
