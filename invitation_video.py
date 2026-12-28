import os
import logging
import tempfile
import urllib.request
import traceback

from pathlib import Path
from fractions import Fraction
from urllib.parse import urlparse

import av
import numpy as np
import cloudinary
import cloudinary.uploader

from PIL import Image, ImageDraw, ImageFont, ImageOps


BASE_DIR = Path(__file__).resolve().parent
MUSIC_FILE = BASE_DIR / "static" / "wedding_music.mp3"

FPS = 25
SLIDE_SECONDS = 4

logging.basicConfig(level=logging.INFO)


THEMES = {
    "royal_gold": {
        "background": (250, 246, 237),
        "text": (65, 49, 35),
        "accent": (150, 108, 48)
    },
    "traditional": {
        "background": (250, 235, 210),
        "text": (110, 45, 25),
        "accent": (175, 95, 30)
    },
    "floral": {
        "background": (255, 244, 247),
        "text": (105, 58, 75),
        "accent": (190, 115, 140)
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


def draw_center(draw, text, y, font, fill, width, max_width):

    for line in wrap_text(draw, text, font, max_width):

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


def download_photo(url, destination):

    if not url:
        return False

    try:

        parsed = urlparse(url)

        if (
            parsed.scheme != "https"
            or parsed.hostname != "res.cloudinary.com"
        ):
            return False

        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"}
        )

        with urllib.request.urlopen(
            request,
            timeout=25
        ) as response:

            content = response.read(
                15 * 1024 * 1024 + 1
            )

        if len(content) > 15 * 1024 * 1024:
            return False

        with open(destination, "wb") as file:
            file.write(content)

        with Image.open(destination) as image:
            image.verify()

        return True

    except Exception:

        logging.exception("COUPLE PHOTO DOWNLOAD FAILED")
        return False


def draw_photo(image, photo_path, accent):

    if not photo_path or not os.path.exists(photo_path):
        return

    try:

        width, height = image.size
        size = int(min(width, height) * 0.30)

        with Image.open(photo_path) as original:

            photo = ImageOps.fit(
                original.convert("RGB"),
                (size, size),
                method=Image.Resampling.LANCZOS
            )

        mask = Image.new("L", (size, size), 0)
        mask_draw = ImageDraw.Draw(mask)

        mask_draw.ellipse(
            (0, 0, size - 1, size - 1),
            fill=255
        )

        x = (width - size) // 2
        y = int(height * 0.19)

        image.paste(photo, (x, y), mask)

        draw = ImageDraw.Draw(image)

        draw.ellipse(
            (x - 5, y - 5, x + size + 5, y + size + 5),
            outline=accent,
            width=5
        )

    except Exception:

        logging.exception("COUPLE PHOTO RENDER FAILED")


def create_slide(
    lines,
    path,
    width,
    height,
    theme,
    photo_path=None,
    show_photo=False
):

    image = Image.new(
        "RGB",
        (width, height),
        theme["background"]
    )

    draw = ImageDraw.Draw(image)

    margin = int(width * 0.045)

    draw.rounded_rectangle(
        (margin, margin, width - margin, height - margin),
        radius=25,
        outline=theme["accent"],
        width=max(2, int(width * 0.003))
    )

    draw_center(
        draw,
        "WEDDING INVITATION",
        int(height * 0.09),
        get_font(max(22, int(width * 0.032))),
        theme["accent"],
        width,
        width - margin * 4
    )

    if show_photo:
        draw_photo(image, photo_path, theme["accent"])

    draw = ImageDraw.Draw(image)

    y = int(height * 0.56) if show_photo else int(height * 0.30)

    for text, size in lines:

        if not text:
            continue

        y = draw_center(
            draw,
            text,
            y,
            get_font(max(18, int(size * width / 1280))),
            theme["text"],
            width,
            width - margin * 4
        )

        y += int(height * 0.018)

    draw_center(
        draw,
        "With Love & Blessings",
        int(height * 0.90),
        get_font(max(18, int(width * 0.022))),
        theme["accent"],
        width,
        width - margin * 4
    )

    image.save(path, "PNG")


def get_events(events):

    if isinstance(events, list):
        return events[:6]

    if not isinstance(events, dict):
        return []

    names = events.get("event_name[]", [])
    dates = events.get("event_date[]", [])
    times = events.get("event_time[]", [])
    venues = events.get("event_venue[]", [])

    if not isinstance(names, list):
        names = [names]

    if not isinstance(dates, list):
        dates = [dates]

    if not isinstance(times, list):
        times = [times]

    if not isinstance(venues, list):
        venues = [venues]

    result = []

    for index, name in enumerate(names[:6]):

        result.append({
            "name": str(name),
            "date": str(dates[index]) if index < len(dates) else "",
            "time": str(times[index]) if index < len(times) else "",
            "venue": str(venues[index]) if index < len(venues) else ""
        })

    return result


def build_slides(data):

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
            (get_value(wedding, "wedding_date"), 42),
            (get_value(wedding, "wedding_time"), 35),
            (get_value(wedding, "wedding_venue"), 38),
            (get_value(wedding, "wedding_address"), 25)
        ]
    ]

    for event in get_events(events):

        slides.append([
            (event["name"], 48),
            (event["date"], 38),
            (event["time"], 32),
            (event["venue"], 32)
        ])

    story_text = get_value(story, "story_text")

    if story_text:
        slides.append([
            ("Our Story", 48),
            (story_text[:250], 30)
        ])

    slides.append([
        ("We Look Forward", 45),
        ("To Celebrating With You", 42),
        ((groom + " & " + bride).strip(" &"), 50)
    ])

    return slides


def load_music_samples(duration):

    if not MUSIC_FILE.is_file():
        logging.warning("WEDDING MUSIC FILE NOT FOUND")
        return None

    try:

        container = av.open(str(MUSIC_FILE))

        audio_stream = next(
            (
                stream for stream in container.streams
                if stream.type == "audio"
            ),
            None
        )

        if audio_stream is None:
            container.close()
            return None

        resampler = av.AudioResampler(
            format="fltp",
            layout="stereo",
            rate=44100
        )

        chunks = []

        for frame in container.decode(audio_stream):

            converted_frames = resampler.resample(frame)

            for converted in converted_frames:

                array = converted.to_ndarray()

                if array.ndim == 1:
                    array = np.vstack([array, array])

                chunks.append(array.astype(np.float32))

        for converted in resampler.resample(None):

            array = converted.to_ndarray()

            if array.ndim == 1:
                array = np.vstack([array, array])

            chunks.append(array.astype(np.float32))

        container.close()

        if not chunks:
            return None

        samples = np.concatenate(chunks, axis=1)

        required = int(duration * 44100)

        if samples.shape[1] == 0:
            return None

        repeats = (required // samples.shape[1]) + 1

        samples = np.tile(samples, (1, repeats))

        return samples[:, :required]

    except Exception:

        logging.exception("MUSIC DECODING FAILED")
        return None


def add_video_frames(
    container,
    stream,
    slides,
    width,
    height,
    theme,
    photo_path
):

    frame_number = 0

    for index, lines in enumerate(slides):

        with tempfile.NamedTemporaryFile(
            suffix=".png",
            delete=False
        ) as temporary:

            slide_path = temporary.name

        try:

            create_slide(
                lines,
                slide_path,
                width,
                height,
                theme,
                photo_path,
                show_photo=(index == 0 and bool(photo_path))
            )

            with Image.open(slide_path) as image:
                array = np.asarray(
                    image.convert("RGB")
                ).copy()

            for _ in range(SLIDE_SECONDS * FPS):

                frame = av.VideoFrame.from_ndarray(
                    array,
                    format="rgb24"
                )

                frame.pts = frame_number
                frame.time_base = Fraction(1, FPS)

                for packet in stream.encode(frame):
                    container.mux(packet)

                frame_number += 1

        finally:

            if os.path.exists(slide_path):
                os.remove(slide_path)

    for packet in stream.encode():
        container.mux(packet)


def add_audio(container, audio_stream, samples):

    if samples is None:
        return

    chunk_size = 1024
    sample_position = 0

    while sample_position < samples.shape[1]:

        chunk = samples[
            :,
            sample_position:sample_position + chunk_size
        ]

        if chunk.shape[1] == 0:
            break

        frame = av.AudioFrame.from_ndarray(
            np.ascontiguousarray(chunk),
            format="fltp",
            layout="stereo"
        )

        frame.sample_rate = 44100
        frame.pts = sample_position
        frame.time_base = Fraction(1, 44100)

        for packet in audio_stream.encode(frame):
            container.mux(packet)

        sample_position += chunk.shape[1]

    for packet in audio_stream.encode():
        container.mux(packet)


def render_mp4(
    output_path,
    slides,
    width,
    height,
    theme,
    photo_path,
    music_enabled
):

    duration = len(slides) * SLIDE_SECONDS

    music = None

    if music_enabled:
        music = load_music_samples(duration)

    logging.info("PYAV VIDEO RENDER STARTED")

    with av.open(
        output_path,
        mode="w",
        format="mp4"
    ) as container:

        video = container.add_stream(
            "mpeg4",
            rate=FPS
        )

        video.width = width
        video.height = height
        video.pix_fmt = "yuv420p"
        video.bit_rate = 2500000

        audio = None

        if music is not None:

            audio = container.add_stream(
                "aac",
                rate=44100
            )

            audio.layout = "stereo"
            audio.bit_rate = 128000

        add_video_frames(
            container,
            video,
            slides,
            width,
            height,
            theme,
            photo_path
        )

        if audio is not None:
            add_audio(container, audio, music)

    if not os.path.exists(output_path):
        raise RuntimeError("MP4 FILE WAS NOT CREATED")

    if os.path.getsize(output_path) < 10000:
        raise RuntimeError("GENERATED MP4 FILE IS TOO SMALL")

    logging.info(
        "PYAV VIDEO RENDER SUCCESSFUL: %s bytes",
        os.path.getsize(output_path)
    )


def generate_invitation_video(invitation):

    logging.info("INVITATION VIDEO GENERATION STARTED")

    try:

        cloudinary.config(secure=True)

        data = invitation.get("data", {})

        if not isinstance(data, dict):
            data = {}

        design = data.get("design", {})

        if not isinstance(design, dict):
            design = {}

        orientation = get_value(
            design,
            "orientation",
            "horizontal"
        ).lower()

        if orientation == "vertical":
            width, height = 720, 1280
        else:
            width, height = 1280, 720

        theme_name = get_value(
            design,
            "template",
            "royal_gold"
        )

        theme = THEMES.get(
            theme_name,
            THEMES["royal_gold"]
        ).copy()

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

        music_enabled = (
            design.get("music_enabled") is True
        )

        photo_url = design.get(
            "couple_photo_url",
            ""
        )

        slides = build_slides(data)

        if not slides:
            raise RuntimeError("NO INVITATION SLIDES CREATED")

        with tempfile.TemporaryDirectory() as temp_dir:

            photo_path = os.path.join(
                temp_dir,
                "couple_photo.jpg"
            )

            has_photo = download_photo(
                photo_url,
                photo_path
            )

            if not has_photo:
                photo_path = None

            output_path = os.path.join(
                temp_dir,
                "invitation.mp4"
            )

            render_mp4(
                output_path,
                slides,
                width,
                height,
                theme,
                photo_path,
                music_enabled
            )

            logging.info("UPLOADING VIDEO TO CLOUDINARY")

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
                    "CLOUDINARY VIDEO URL MISSING"
                )

            logging.info(
                "INVITATION VIDEO UPLOADED SUCCESSFULLY"
            )

            return {
                "url": video_url,
                "public_id": result["public_id"]
            }

    except Exception as exc:

        logging.error(
            "INVITATION VIDEO ERROR: %s: %s",
            type(exc).__name__,
            str(exc)
        )

        logging.error(
            "INVITATION VIDEO TRACEBACK:\n%s",
            traceback.format_exc()
        )

        raise
