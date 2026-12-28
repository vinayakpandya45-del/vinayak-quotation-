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

FPS = 12
SLIDE_DURATION = 3

$---------------- WEDDING THEMES ----------------

THEMES = {
"royal_gold": {
"background": (250, 246, 237),
"gold": (150, 108, 48),
"dark": (65, 49, 35)
},

"traditional": {
    "background": (255, 242, 220),
    "gold": (177, 105, 35),
    "dark": (105, 35, 25)
},

"floral": {
    "background": (255, 244, 245),
    "gold": (178, 116, 130),
    "dark": (85, 48, 65)
},

"luxury_maroon": {
    "background": (65, 20, 35),
    "gold": (220, 180, 110),
    "dark": (255, 245, 230)
},

"minimal_ivory": {
    "background": (250, 248, 240),
    "gold": (160, 135, 95),
    "dark": (65, 55, 45)
}

}

#---------------- DATA HELPERS ----------------

def get_value(data, key, default=""):

if not isinstance(data, dict):
    return default

value = data.get(key, default)

if isinstance(value, list):
    return str(value[0]) if value else default

if value is None:
    return default

return str(value)

def get_design(invitation, data):

design = invitation.get("design", {})

if not isinstance(design, dict):
    design = {}

if not design:
    design = data.get("design", {})

if not isinstance(design, dict):
    design = {}

return design

def get_font(size):

paths = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
]

for path in paths:

    if os.path.exists(path):

        try:
            return ImageFont.truetype(path, size)
        except Exception:
            pass

return ImageFont.load_default()

def get_color(value, default):

try:

    value = str(value).strip().lstrip("#")

    if len(value) == 6:

        return tuple(
            int(value[i:i + 2], 16)
            for i in (0, 2, 4)
        )

except Exception:
    pass

return default

def wrap_text(draw, text, font, max_width):

words = str(text).split()

lines = []
current = ""

for word in words:

    test = (current + " " + word).strip()

    if draw.textbbox(
        (0, 0),
        test,
        font=font
    )[2] <= max_width:

        current = test

    else:

        if current:
            lines.append(current)

        current = word

if current:
    lines.append(current)

return lines

def draw_center(draw, text, y, font, fill, width):

lines = wrap_text(
    draw,
    text,
    font,
    width - 100
)

for line in lines:

    box = draw.textbbox(
        (0, 0),
        line,
        font=font
    )

    text_width = box[2] - box[0]

    draw.text(
        ((width - text_width) // 2, y),
        line,
        font=font,
        fill=fill
    )

    y += font.size + 10

return y

#---------------- COUPLE PHOTO ----------------

def download_photo(url, destination):

if not url:
    return False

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
            10 * 1024 * 1024 + 1
        )

    if len(content) > 10 * 1024 * 1024:
        return False

    with open(destination, "wb") as photo_file:
        photo_file.write(content)

    return True

except Exception:

    logging.exception(
        "COUPLE PHOTO DOWNLOAD FAILED"
    )

    return False

#---------------- CREATE VIDEO SLIDE ----------------

def create_slide(
lines,
width,
height,
theme,
photo_path=None
):

image = Image.new(
    "RGB",
    (width, height),
    theme["background"]
)

draw = ImageDraw.Draw(image)

margin = max(
    25,
    width // 35
)

draw.rounded_rectangle(
    (
        margin,
        margin,
        width - margin,
        height - margin
    ),
    radius=25,
    outline=theme["gold"],
    width=3
)

title_size = max(
    25,
    width // 30
)

normal_size = max(
    22,
    width // 35
)

draw_center(
    draw,
    "WEDDING INVITATION",
    int(height * 0.09),
    get_font(title_size),
    theme["gold"],
    width
)

current_y = int(height * 0.22)

if photo_path and os.path.exists(photo_path):

    try:

        photo = Image.open(
            photo_path
        ).convert("RGB")

        photo_size = (
            int(width * 0.35),
            int(height * 0.24)
        )

        photo = ImageOps.fit(
            photo,
            photo_size
        )

        photo_x = (
            width - photo_size[0]
        ) // 2

        image.paste(
            photo,
            (photo_x, current_y)
        )

        current_y += (
            photo_size[1] + 25
        )

        draw = ImageDraw.Draw(image)

    except Exception:

        logging.exception(
            "COUPLE PHOTO DISPLAY FAILED"
        )

available_height = int(
    height * 0.82
)

total_lines = max(
    len(lines),
    1
)

for text, size in lines:

    if not text:
        continue

    actual_size = max(
        20,
        int(size * width / 1280)
    )

    if total_lines > 4:

        actual_size = max(
            20,
            int(actual_size * 0.8)
        )

    font = get_font(actual_size)

    current_y = draw_center(
        draw,
        text,
        current_y,
        font,
        theme["dark"],
        width
    )

    current_y += max(
        8,
        int(height * 0.012)
    )

    if current_y > available_height:
        break

draw_center(
    draw,
    "With Love & Blessings",
    int(height * 0.91),
    get_font(normal_size),
    theme["gold"],
    width
)

return image

#---------------- PREPARE SLIDES ----------------

def make_slides(data, design):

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

slides = []

# Couple introduction

slides.append([
    ("You Are Invited", 48),
    (groom or "Groom", 65),
    ("&", 45),
    (bride or "Bride", 65)
])

# Family invitation

slides.append([
    ("Together With Their Families", 42),
    ("Request The Pleasure", 38),
    ("Of Your Company", 38)
])

# Wedding details

slides.append([
    ("Wedding Celebration", 48),
    (
        get_value(wedding, "wedding_date"),
        42
    ),
    (
        get_value(wedding, "wedding_time"),
        35
    ),
    (
        get_value(wedding, "wedding_venue"),
        38
    ),
    (
        get_value(wedding, "wedding_address")[:100],
        25
    )
])

# Events

if isinstance(events, dict):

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

    for index, name in enumerate(
        event_names[:5]
    ):

        if not str(name).strip():
            continue

        slides.append([
            (str(name), 48),

            (
                str(event_dates[index])
                if index < len(event_dates)
                else "",
                38
            ),

            (
                str(event_times[index])
                if index < len(event_times)
                else "",
                32
            ),

            (
                str(event_venues[index])
                if index < len(event_venues)
                else "",
                32
            )
        ])

# Our story

story_text = get_value(
    story,
    "story_text"
)

if story_text:

    slides.append([
        ("Our Story", 48),
        (story_text[:250], 30)
    ])

# Closing slide

slides.append([
    ("We Look Forward", 45),
    ("To Celebrating With You", 42),
    (
        (groom + " & " + bride).strip(" &"),
        50
    )
])

return slides

#---------------- VIDEO ENCODING ----------------

def encode_video(
slides,
output_path,
width,
height,
theme,
photo_path
):

container = av.open(
    output_path,
    mode="w"
)

stream = container.add_stream(
    "libx264",
    rate=FPS
)

stream.width = width
stream.height = height
stream.pix_fmt = "yuv420p"

stream.options = {
    "preset": "ultrafast",
    "crf": "26"
}

frame_number = 0

try:

    for lines in slides:

        image = create_slide(
            lines,
            width,
            height,
            theme,
            photo_path
        )

        array = np.asarray(image)

        total_frames = (
            FPS * SLIDE_DURATION
        )

        for _ in range(total_frames):

            frame = av.VideoFrame.from_ndarray(
                array,
                format="rgb24"
            )

            frame.pts = frame_number

            for packet in stream.encode(frame):
                container.mux(packet)

            frame_number += 1

    for packet in stream.encode():
        container.mux(packet)

finally:

    container.close()

#---------------- ADD BACKGROUND MUSIC ----------------

def add_music(
video_path,
music_path,
duration
):

if not os.path.isfile(music_path):

    logging.error(
        "MUSIC FILE NOT FOUND: %s",
        music_path
    )

    return False

temp_output = video_path + ".audio.mp4"

try:

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    command = [
        ffmpeg,

        "-y",
        "-hide_banner",
        "-loglevel",
        "error",

        "-i",
        video_path,

        "-stream_loop",
        "-1",

        "-i",
        str(music_path),

        "-map",
        "0:v:0",

        "-map",
        "1:a:0",

        "-c:v",
        "libx264",

        "-preset",
        "ultrafast",

        "-pix_fmt",
        "yuv420p",

        "-c:a",
        "aac",

        "-b:a",
        "128k",

        "-af",
        "volume=0.22,afade=t=in:st=0:d=2",

        "-t",
        str(duration),

        "-movflags",
        "+faststart",

        temp_output
    ]

    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=180
    )

    if result.returncode != 0:

        error_text = result.stderr.decode(
            "utf-8",
            errors="replace"
        )

        logging.error(
            "FFMPEG MUSIC ERROR: %s",
            error_text[-5000:]
        )

        raise RuntimeError(
            "FFmpeg music processing failed"
        )

    if not os.path.exists(temp_output):

        raise RuntimeError(
            "Music output video was not created"
        )

    if os.path.getsize(temp_output) == 0:

        raise RuntimeError(
            "Music output video is empty"
        )

    os.replace(
        temp_output,
        video_path
    )

    logging.info(
        "INVITATION MUSIC ADDED SUCCESSFULLY"
    )

    return True

except Exception:

    logging.exception(
        "MUSIC COULD NOT BE ADDED"
    )

    try:

        if os.path.exists(temp_output):
            os.remove(temp_output)

    except Exception:
        pass

    return False

#---------------- MAIN VIDEO GENERATOR ----------------

def generate_invitation_video(invitation):

cloudinary.config(
    secure=True
)

data = invitation.get(
    "data",
    {}
)

if not isinstance(data, dict):
    data = {}

design = get_design(
    invitation,
    data
)

# Video orientation

orientation = str(
    design.get(
        "orientation",
        "horizontal"
    )
).lower()

if orientation in (
    "vertical",
    "portrait",
    "9:16"
):

    width, height = 720, 1280

else:

    width, height = 1280, 720

# Wedding theme

theme_name = str(
    design.get(
        "theme",
        "royal_gold"
    )
).lower().replace(
    "-",
    "_"
).replace(
    " ",
    "_"
)

theme = THEMES.get(
    theme_name,
    THEMES["royal_gold"]
).copy()

# Custom colors

theme["background"] = get_color(
    design.get("background_color"),
    theme["background"]
)

theme["gold"] = get_color(
    design.get("accent_color"),
    theme["gold"]
)

theme["dark"] = get_color(
    design.get("text_color"),
    theme["dark"]
)

# Couple photo

photo_url = (
    design.get("couple_photo_url")
    or invitation.get("couple_photo_url")
)

# Music ON/OFF

music_enabled = design.get(
    "music_enabled",
    True
)

if isinstance(music_enabled, str):

    music_enabled = music_enabled.lower() in (
        "true",
        "1",
        "yes",
        "on"
    )

# Prepare slides

slides = make_slides(
    data,
    design
)

duration = (
    len(slides) * SLIDE_DURATION
)

logging.info(
    "INVITATION VIDEO GENERATION STARTED"
)

logging.info(
    "VIDEO FORMAT: %s x %s",
    width,
    height
)

logging.info(
    "VIDEO DURATION: %s seconds",
    duration
)

logging.info(
    "BACKGROUND MUSIC ENABLED: %s",
    music_enabled
)

try:

    with tempfile.TemporaryDirectory() as temp_dir:

        output_path = os.path.join(
            temp_dir,
            "invitation.mp4"
        )

        photo_path = os.path.join(
            temp_dir,
            "couple_photo.jpg"
        )

        # Download couple photo

        if not download_photo(
            photo_url,
            photo_path
        ):

            photo_path = None

        # Generate silent video first

        encode_video(
            slides,
            output_path,
            width,
            height,
            theme,
            photo_path
        )

        # Add background music

        if music_enabled:

            music_added = add_music(
                output_path,
                MUSIC_FILE,
                duration
            )

            if not music_added:

                logging.error(
                    "VIDEO GENERATED WITHOUT MUSIC "
                    "BECAUSE MUSIC PROCESSING FAILED"
                )

        else:

            logging.info(
                "BACKGROUND MUSIC DISABLED BY ADMIN"
            )

        # Upload final MP4 to Cloudinary

        result = cloudinary.uploader.upload(
            output_path,

            resource_type="video",

            folder="vinayak-photography/invitations",

            public_id=(
                "invitation_"
                + str(invitation["id"])
            ),

            overwrite=True
        )

        logging.info(
            "INVITATION VIDEO CREATED SUCCESSFULLY"
        )

        return {
            "url": result["secure_url"],
            "public_id": result["public_id"]
        }

except Exception:

    logging.exception(
        "INVITATION VIDEO GENERATION FAILED"
    )

    raise
