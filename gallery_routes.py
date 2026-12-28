
import os
import uuid
import logging
import math
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import cloudinary
import cloudinary.uploader

from flask import (
    Blueprint,
    render_template,
    render_template_string,
    request,
    redirect,
    url_for,
    flash,
    abort,
    session
)

logging.basicConfig(level=logging.INFO)

gallery_bp = Blueprint("gallery", __name__)

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

MAX_PHOTO_SIZE = 20 * 1024 * 1024
MAX_LOGO_SIZE = 5 * 1024 * 1024

MAX_BATCH_PHOTOS = 5
MAX_GALLERY_PHOTOS = 5000
PHOTOS_PER_PAGE = 50

INSTAGRAM_URL = "https://www.instagram.com/vinayak_photography_13/"

POSITIONS = [
    "top_left", "top_center", "top_right",
    "center_left", "center", "center_right",
    "bottom_left", "bottom_center", "bottom_right"
]

SIZES = {
    "small": "0.15",
    "medium": "0.25",
    "large": "0.35"
}

OPACITIES = [25, 50, 75, 100]


def setup_gallery(load, save, login_required):

    cloudinary.config(secure=True)

    # ---------------- HELPERS ----------------

    def find_gallery(db, gallery_id):
        return next(
            (
                x for x in db.get("galleries", [])
                if x.get("id") == gallery_id
            ),
            None
        )

    def find_gallery_by_token(db, token):
        return next(
            (
                x for x in db.get("galleries", [])
                if x.get("token") == token
            ),
            None
        )

    def has_gallery_access(token):
        allowed = session.get("gallery_access_tokens", [])

        if not isinstance(allowed, list):
            allowed = []

        return token in allowed

    def grant_gallery_access(token):
        allowed = session.get("gallery_access_tokens", [])

        if not isinstance(allowed, list):
            allowed = []

        if token not in allowed:
            allowed.append(token)

        # Keep session cookie reasonably small.
        session["gallery_access_tokens"] = allowed[-50:]
        session.modified = True

    def get_folder_names(gallery):
        names = []

        for name in gallery.get("folders", []):
            if isinstance(name, str) and name.strip():
                if name.strip() not in names:
                    names.append(name.strip())

        for photo in gallery.get("photos", []):
            name = photo.get("folder", "").strip()
            if name and name not in names:
                names.append(name)

        return names

    def clean_folder_name(name):
        name = " ".join((name or "").split())

        if not name or len(name) > 50:
            return None

        return name

    # ---------------- INSTAGRAM GATE ----------------

    FOLLOW_PAGE = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport"
              content="width=device-width, initial-scale=1">

        <title>Unlock Gallery | VINAYAK PHOTOGRAPHY</title>

        <style>
            * {
                box-sizing: border-box;
            }

            body {
                margin: 0;
                min-height: 100vh;
                display: flex;
                align-items: center;
                justify-content: center;
                padding: 20px;
                background:
                    radial-gradient(
                        circle at top,
                        #493523,
                        #17120f 65%
                    );
                color: #fff;
                font-family: Arial, sans-serif;
            }

            .card {
                width: 100%;
                max-width: 420px;
                padding: 35px 25px;
                text-align: center;
                background: #211a16;
                border: 1px solid #80613c;
                border-radius: 22px;
                box-shadow: 0 20px 60px #0008;
            }

            .logo {
                width: 75px;
                height: 75px;
                margin: 0 auto 18px;
                display: flex;
                align-items: center;
                justify-content: center;
                border-radius: 50%;
                background: #b38b55;
                color: #211a16;
                font-size: 34px;
                font-weight: bold;
            }

            h1 {
                margin: 0 0 10px;
                font-size: 25px;
            }

            .brand {
                color: #c9a675;
                font-size: 13px;
                letter-spacing: 2px;
                margin-bottom: 25px;
            }

            .event {
                color: #e8d5bc;
                font-size: 18px;
                margin-bottom: 10px;
            }

            .description {
                color: #c1b5aa;
                font-size: 14px;
                line-height: 1.7;
                margin: 15px 0 25px;
            }

            .instagram {
                display: block;
                padding: 15px;
                border-radius: 12px;
                color: white;
                text-decoration: none;
                font-weight: bold;
                background:
                    linear-gradient(
                        45deg,
                        #f09433,
                        #dc2743,
                        #bc1888,
                        #515bd4
                    );
            }

            .confirm {
                width: 100%;
                margin-top: 15px;
                padding: 15px;
                border: 0;
                border-radius: 12px;
                background: #b38b55;
                color: #17120f;
                font-size: 15px;
                font-weight: bold;
                cursor: pointer;
            }

            .note {
                color: #998b7e;
                font-size: 11px;
                line-height: 1.6;
                margin-top: 22px;
            }

            footer {
                margin-top: 25px;
                color: #a99b8e;
                font-size: 12px;
            }
        </style>
    </head>

    <body>

        <div class="card">

            <div class="logo">V</div>

            <h1>Unlock Your Gallery</h1>

            <div class="brand">
                VINAYAK PHOTOGRAPHY
            </div>

            <div class="event">
                {{ gallery_name }}
            </div>

            <p class="description">
                Follow our Instagram page to support our work
                and enjoy your event memories.
                <br><br>
                Step 1: Follow our Instagram page.
                <br>
                Step 2: Come back here.
                <br>
                Step 3: Confirm to open your Gallery.
            </p>

            <a class="instagram"
               href="{{ instagram_url }}"
               target="_blank"
               rel="noopener noreferrer">
                📷 FOLLOW ON INSTAGRAM
            </a>

            <form method="POST"
                  action="{{ confirm_url }}">

                <button class="confirm" type="submit">
                    I HAVE FOLLOWED — OPEN GALLERY
                </button>

            </form>

            <p class="note">
                By continuing, you confirm that you have
                followed our Instagram page.
                Instagram does not provide automatic
                follow verification on this page.
            </p>

            <footer>
                The Wedding Storyteller
            </footer>

        </div>

    </body>
    </html>
    """

    @gallery_bp.route("/gallery/<token>/follow")
    def gallery_follow_gate(token):

        db = load()
        gallery = find_gallery_by_token(db, token)

        if not gallery or gallery.get("status") != "Published":
            abort(404)

        if has_gallery_access(token):
            return redirect(url_for(
                "gallery.public_gallery",
                token=token
            ))

        return render_template_string(
            FOLLOW_PAGE,
            gallery_name=gallery.get("name", "Event Gallery"),
            instagram_url=INSTAGRAM_URL,
            confirm_url=url_for(
                "gallery.gallery_follow_confirm",
                token=token
            )
        )

    @gallery_bp.route(
        "/gallery/<token>/follow/confirm",
        methods=["POST"]
    )
    def gallery_follow_confirm(token):

        db = load()
        gallery = find_gallery_by_token(db, token)

        if not gallery or gallery.get("status") != "Published":
            abort(404)

        # This is a visitor confirmation, not Instagram verification.
        grant_gallery_access(token)

        return redirect(url_for(
            "gallery.public_gallery",
            token=token
        ))

    # ---------------- WATERMARK URL ----------------

    def watermark_url(photo, gallery, download=False):

        original_url = photo.get("url", "")

        if not original_url:
            return ""

        if not gallery.get("watermark"):

            if download:
                return original_url.replace(
                    "/upload/",
                    "/upload/f_jpg,fl_attachment/",
                    1
                )

            return original_url

        logo_id = gallery.get("watermark_logo_id")

        if not logo_id:
            return original_url

        position = gallery.get(
            "watermark_position", "bottom_right"
        )

        size = gallery.get(
            "watermark_size", "medium"
        )

        opacity = gallery.get(
            "watermark_opacity", 75
        )

        gravity = {
            "top_left": "north_west",
            "top_center": "north",
            "top_right": "north_east",
            "center_left": "west",
            "center": "center",
            "center_right": "east",
            "bottom_left": "south_west",
            "bottom_center": "south",
            "bottom_right": "south_east"
        }.get(position, "south_east")

        logo_width = SIZES.get(size, "0.25")

        try:
            opacity = int(opacity)
        except (TypeError, ValueError):
            opacity = 75

        if opacity not in OPACITIES:
            opacity = 75

        safe_logo_id = logo_id.replace("/", ":")

        transformation = (
            f"l_{safe_logo_id}/"
            f"c_scale,fl_relative,w_{logo_width}/"
            f"o_{opacity}/"
            f"fl_layer_apply,g_{gravity},x_20,y_20"
        )

        if download:
            transformation += "/f_jpg,fl_attachment"

        return original_url.replace(
            "/upload/",
            "/upload/c_limit,w_4500,h_4500/" + transformation + "/",
            1
        )

    # ---------------- GALLERY LIST ----------------

    @gallery_bp.route("/galleries")
    @login_required
    def gallery_list():

        db = load()
        db.setdefault("galleries", [])

        galleries = sorted(
            db["galleries"],
            key=lambda x: x.get("created", ""),
            reverse=True
        )

        return render_template(
            "galleries.html",
            galleries=galleries
        )

    # ---------------- CREATE GALLERY ----------------

    @gallery_bp.route("/galleries/new", methods=["GET", "POST"])
    @login_required
    def gallery_new():

        if request.method == "POST":

            name = request.form.get("name", "").strip()
            event_date = request.form.get("event_date", "").strip()
            location = request.form.get("location", "").strip()

            if not name:
                flash("Please enter event name.")
                return redirect(url_for("gallery.gallery_new"))

            db = load()
            db.setdefault("galleries", [])

            gallery = {
                "id": uuid.uuid4().hex,
                "token": uuid.uuid4().hex[:16],
                "name": name,
                "event_date": event_date,
                "location": location,
                "status": "Unpublished",

                "watermark": False,
                "watermark_logo_id": "",
                "watermark_logo_url": "",
                "watermark_position": "bottom_right",
                "watermark_size": "medium",
                "watermark_opacity": 75,

                "photos": [],
                "highlights": [],
                "folders": [],

                "created": datetime.now().isoformat()
            }

            db["galleries"].append(gallery)
            save(db)

            flash("Event Gallery created successfully.")

            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery["id"]
            ))

        return render_template("gallery_new.html")

    # ---------------- GALLERY DETAIL ----------------

    @gallery_bp.route("/galleries/<gallery_id>")
    @login_required
    def gallery_detail(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        gallery.setdefault("folders", [])
        folders = get_folder_names(gallery)

        public_url = ""
        qr_image_url = ""

        if gallery.get("status") == "Published":

            # QR now opens Instagram Follow Gate first.
            public_url = request.url_root.rstrip("/") + url_for(
                "gallery.gallery_follow_gate",
                token=gallery["token"]
            )

            qr_image_url = (
                "https://api.qrserver.com/v1/create-qr-code/"
                "?size=600x600&data="
                + quote(public_url, safe="")
            )

        return render_template(
            "gallery_detail.html",
            gallery=gallery,
            folders=folders,
            public_url=public_url,
            qr_image_url=qr_image_url
        )

    # ---------------- CREATE FOLDER ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/folder/create",
        methods=["POST"]
    )
    @login_required
    def gallery_folder_create(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        name = clean_folder_name(
            request.form.get("folder_name")
        )

        if not name:
            flash("Please enter a valid folder name.")
            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            ))

        folders = get_folder_names(gallery)

        if name.casefold() in [x.casefold() for x in folders]:
            flash("This folder already exists.")
            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            ))

        gallery["folders"] = folders
        gallery["folders"].append(name)

        save(db)

        flash(name + " folder created successfully.")

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ---------------- RENAME FOLDER ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/folder/rename",
        methods=["POST"]
    )
    @login_required
    def gallery_folder_rename(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        old_name = request.form.get("old_name", "").strip()

        new_name = clean_folder_name(
            request.form.get("new_name")
        )

        folders = get_folder_names(gallery)

        if old_name not in folders or not new_name:
            flash("Invalid folder name.")
            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            ))

        if new_name.casefold() != old_name.casefold():

            if new_name.casefold() in [x.casefold() for x in folders]:
                flash("A folder with this name already exists.")
                return redirect(url_for(
                    "gallery.gallery_detail",
                    gallery_id=gallery_id
                ))

        gallery["folders"] = [
            new_name if x == old_name else x
            for x in folders
        ]

        for photo in gallery.get("photos", []):
            if photo.get("folder", "").strip() == old_name:
                photo["folder"] = new_name

        save(db)

        flash("Folder renamed successfully.")

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ---------------- DELETE FOLDER ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/folder/delete",
        methods=["POST"]
    )
    @login_required
    def gallery_folder_delete(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        name = request.form.get("folder_name", "").strip()
        folders = get_folder_names(gallery)

        if name not in folders:
            flash("Folder not found.")
            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            ))

        for photo in gallery.get("photos", []):
            if photo.get("folder", "").strip() == name:
                photo["folder"] = ""

        gallery["folders"] = [
            x for x in folders if x != name
        ]

        save(db)

        flash(
            "Folder deleted. Its photos have not been deleted."
        )

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ---------------- PHOTO UPLOAD ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/upload",
        methods=["POST"]
    )
    @login_required
    def gallery_upload(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        files = request.files.getlist("photos")
        folder_name = request.form.get("folder", "").strip()

        folders = get_folder_names(gallery)

        if folder_name and folder_name not in folders:
            flash("Please select a valid folder.")
            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            ))

        selected_files = [
            photo for photo in files
            if photo and photo.filename
        ]

        if not selected_files:
            flash("Please select at least one photo.")
            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            ))

        if len(selected_files) > MAX_BATCH_PHOTOS:
            flash("You can upload maximum 5 photos at a time.")
            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            ))

        remaining = MAX_GALLERY_PHOTOS - len(
            gallery.get("photos", [])
        )

        if remaining <= 0 or len(selected_files) > remaining:
            flash("Gallery photo limit reached.")
            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            ))

        valid_files = []

        for photo in selected_files:

            filename = Path(photo.filename).name
            extension = Path(filename).suffix.lower()

            if extension not in ALLOWED_EXTENSIONS:
                flash(filename + ": Unsupported file format.")
                continue

            photo.stream.seek(0, 2)
            file_size = photo.stream.tell()
            photo.stream.seek(0)

            if file_size <= 0 or file_size > MAX_PHOTO_SIZE:
                flash(filename + ": Maximum photo size is 20 MB.")
                continue

            valid_files.append((photo, filename))

        uploaded = 0
        failed = 0

        for photo, filename in valid_files:

            try:

                photo.stream.seek(0)

                result = cloudinary.uploader.upload(
                    photo.stream,
                    folder="vinayak-photography/" + gallery["token"],
                    resource_type="image",
                    overwrite=False,
                    unique_filename=True
                )

                photo_data = {
                    "id": uuid.uuid4().hex,
                    "name": filename,
                    "url": result["secure_url"],
                    "public_id": result["public_id"],
                    "folder": folder_name,
                    "highlight": False,
                    "uploaded": datetime.now().isoformat()
                }

                gallery.setdefault("photos", []).append(photo_data)

                uploaded += 1

            except Exception:

                failed += 1

                logging.exception("PHOTO UPLOAD FAILED")

                flash(filename + " upload failed.")

        if uploaded:
            save(db)
            flash(str(uploaded) + " photo(s) uploaded successfully.")

        if failed:
            flash(str(failed) + " photo(s) could not be uploaded.")

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ---------------- LOGO UPLOAD ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/watermark/logo",
        methods=["POST"]
    )
    @login_required
    def gallery_watermark_logo(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        logo = request.files.get("logo")

        if not logo or not logo.filename:
            flash("Please select a Logo.")
            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            ))

        extension = Path(logo.filename).suffix.lower()

        if extension != ".png":
            flash("Please upload a transparent PNG Logo.")
            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            ))

        logo.stream.seek(0, 2)
        size = logo.stream.tell()
        logo.stream.seek(0)

        if size <= 0 or size > MAX_LOGO_SIZE:
            flash("Logo size must be under 5 MB.")
            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            ))

        try:

            result = cloudinary.uploader.upload(
                logo.stream,
                folder="vinayak-photography/watermarks",
                public_id="logo_" + gallery["id"],
                resource_type="image",
                overwrite=True,
                unique_filename=False
            )

            gallery["watermark_logo_id"] = result["public_id"]
            gallery["watermark_logo_url"] = result["secure_url"]

            save(db)

            flash("Watermark Logo uploaded successfully.")

        except Exception:

            logging.exception("WATERMARK LOGO UPLOAD FAILED")

            flash("Logo upload failed. Please try again.")

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ---------------- WATERMARK SETTINGS ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/watermark/settings",
        methods=["POST"]
    )
    @login_required
    def gallery_watermark_settings(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        position = request.form.get("position", "bottom_right")
        size = request.form.get("size", "medium")

        try:
            opacity = int(request.form.get("opacity", 75))
        except (TypeError, ValueError):
            opacity = 75

        if position not in POSITIONS:
            position = "bottom_right"

        if size not in SIZES:
            size = "medium"

        if opacity not in OPACITIES:
            opacity = 75

        gallery["watermark_position"] = position
        gallery["watermark_size"] = size
        gallery["watermark_opacity"] = opacity

        save(db)

        flash("Watermark settings saved.")

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ---------------- WATERMARK ON/OFF ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/watermark",
        methods=["POST"]
    )
    @login_required
    def gallery_watermark(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        if not gallery.get("watermark_logo_id"):

            flash("Please upload a Logo first.")

        else:

            gallery["watermark"] = not gallery.get(
                "watermark", False
            )

            save(db)

            flash("Watermark setting updated.")

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ---------------- PUBLISH GALLERY ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/publish",
        methods=["POST"]
    )
    @login_required
    def gallery_publish(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        gallery["status"] = (
            "Published"
            if gallery.get("status") != "Published"
            else "Unpublished"
        )

        save(db)

        flash("Gallery status updated.")

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ---------------- DELETE EVENT ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/delete",
        methods=["POST"]
    )
    @login_required
    def gallery_delete(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        try:

            for photo in gallery.get("photos", []):

                public_id = photo.get("public_id")

                if public_id:
                    cloudinary.uploader.destroy(
                        public_id,
                        resource_type="image"
                    )

            logo_id = gallery.get("watermark_logo_id")

            if logo_id:
                cloudinary.uploader.destroy(
                    logo_id,
                    resource_type="image"
                )

            db["galleries"] = [
                x for x in db.get("galleries", [])
                if x.get("id") != gallery_id
            ]

            save(db)

            flash("Event and its photos deleted successfully.")

        except Exception:

            logging.exception("EVENT DELETE FAILED")

            flash("Event deletion failed. Please check Cloudinary.")

        return redirect(url_for("gallery.gallery_list"))

    # ---------------- HIGHLIGHT PHOTO ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/highlight/<photo_id>",
        methods=["POST"]
    )
    @login_required
    def gallery_highlight(gallery_id, photo_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        photo = next(
            (
                x for x in gallery.get("photos", [])
                if x.get("id") == photo_id
            ),
            None
        )

        if not photo:
            abort(404)

        photo["highlight"] = not photo.get("highlight", False)

        save(db)

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ---------------- DELETE PHOTO ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/delete/<photo_id>",
        methods=["POST"]
    )
    @login_required
    def gallery_delete_photo(gallery_id, photo_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        photo = next(
            (
                x for x in gallery.get("photos", [])
                if x.get("id") == photo_id
            ),
            None
        )

        if not photo:
            abort(404)

        public_id = photo.get("public_id")

        if public_id:
            try:

                result = cloudinary.uploader.destroy(
                    public_id,
                    resource_type="image"
                )

                if result.get("result") not in ("ok", "not found"):
                    raise Exception("Cloudinary could not delete photo.")

            except Exception:

                logging.exception("PHOTO DELETE FAILED")

                flash("Cloudinary photo deletion failed.")

                return redirect(url_for(
                    "gallery.gallery_detail",
                    gallery_id=gallery_id
                ))

        gallery["photos"] = [
            x for x in gallery.get("photos", [])
            if x.get("id") != photo_id
        ]

        save(db)

        flash("Photo deleted.")

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ---------------- PUBLIC CLIENT GALLERY ----------------

    @gallery_bp.route("/gallery/<token>")
    def public_gallery(token):

        db = load()

        gallery = find_gallery_by_token(db, token)

        if not gallery or gallery.get("status") != "Published":
            abort(404)

        # Block direct gallery access without confirmation.
        if not has_gallery_access(token):
            return redirect(url_for(
                "gallery.gallery_follow_gate",
                token=token
            ))

        all_photos = gallery.get("photos", [])

        folders = get_folder_names(gallery)

        view = request.args.get("view", "all")

        if view not in ("all", "highlights"):
            view = "all"

        selected_folder = request.args.get(
            "folder", ""
        ).strip()

        if selected_folder and selected_folder not in folders:
            selected_folder = ""

        if view == "highlights":

            filtered_photos = [
                photo for photo in all_photos
                if photo.get("highlight", False)
            ]

        else:

            filtered_photos = list(all_photos)

        all_count = len(all_photos)

        highlight_count = sum(
            1 for photo in all_photos
            if photo.get("highlight", False)
        )

        folder_counts = {
            name: sum(
                1 for photo in all_photos
                if photo.get("folder", "").strip() == name
            )
            for name in folders
        }

        if selected_folder:

            filtered_photos = [
                photo for photo in filtered_photos
                if photo.get("folder", "").strip() == selected_folder
            ]

        total_photos = len(filtered_photos)

        total_pages = max(
            1,
            math.ceil(total_photos / PHOTOS_PER_PAGE)
        )

        try:
            page = int(request.args.get("page", 1))
        except (TypeError, ValueError):
            page = 1

        page = max(1, min(page, total_pages))

        start = (page - 1) * PHOTOS_PER_PAGE
        end = start + PHOTOS_PER_PAGE

        page_photos = [
            dict(photo)
            for photo in filtered_photos[start:end]
        ]

        for photo in page_photos:

            photo["display_url"] = watermark_url(
                photo,
                gallery,
                download=False
            )

            photo["download_url"] = watermark_url(
                photo,
                gallery,
                download=True
            )

        page_gallery = dict(gallery)
        page_gallery["photos"] = page_photos

        return render_template(
            "gallery_public.html",
            gallery=page_gallery,
            page=page,
            total_pages=total_pages,
            all_count=all_count,
            highlight_count=highlight_count,
            view=view,
            folders=folders,
            folder_counts=folder_counts,
            selected_folder=selected_folder
        )

    return gallery_bp
