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
    Blueprint, render_template, request,
    redirect, url_for, flash, abort
)


# ---------------- CONFIGURATION ----------------

logging.basicConfig(level=logging.INFO)

gallery_bp = Blueprint("gallery", __name__)

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

MAX_PHOTO_SIZE = 20 * 1024 * 1024
MAX_LOGO_SIZE = 5 * 1024 * 1024

MAX_BATCH_PHOTOS = 5
MAX_GALLERY_PHOTOS = 5000

PHOTOS_PER_PAGE = 50

POSITIONS = [
    "top_left",
    "top_center",
    "top_right",
    "center_left",
    "center",
    "center_right",
    "bottom_left",
    "bottom_center",
    "bottom_right"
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
            "watermark_position",
            "bottom_right"
        )

        size = gallery.get(
            "watermark_size",
            "medium"
        )

        opacity = gallery.get(
            "watermark_opacity",
            75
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
            "/upload/" + transformation + "/",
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

            return redirect(
                url_for(
                    "gallery.gallery_detail",
                    gallery_id=gallery["id"]
                )
            )

        return render_template("gallery_new.html")

    # ---------------- GALLERY DETAIL ----------------

    @gallery_bp.route("/galleries/<gallery_id>")
    @login_required
    def gallery_detail(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        public_url = ""
        qr_image_url = ""

        if gallery.get("status") == "Published":

            public_url = request.url_root.rstrip("/") + url_for(
                "gallery.public_gallery",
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
            public_url=public_url,
            qr_image_url=qr_image_url
        )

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

        gallery = next(
            (
                x for x in db.get("galleries", [])
                if x.get("token") == token
            ),
            None
        )

        if not gallery or gallery.get("status") != "Published":
            abort(404)

        all_photos = gallery.get("photos", [])

        # Select gallery view

        view = request.args.get("view", "all")

        if view not in ("all", "highlights"):
            view = "all"

        if view == "highlights":
            filtered_photos = [
                photo for photo in all_photos
                if photo.get("highlight", False)
            ]
        else:
            filtered_photos = all_photos

        # Count photos

        all_count = len(all_photos)

        highlight_count = sum(
            1 for photo in all_photos
            if photo.get("highlight", False)
        )

        # Pagination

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

        page_photos = filtered_photos[start:end]

        # Prepare watermark and download URLs

        prepared_photos = []

        for photo in page_photos:

            photo_copy = dict(photo)

            photo_copy["display_url"] = watermark_url(
                photo_copy,
                gallery,
                download=False
            )

            photo_copy["download_url"] = watermark_url(
                photo_copy,
                gallery,
                download=True
            )

            prepared_photos.append(photo_copy)

        # Do not modify saved gallery data

        page_gallery = dict(gallery)
        page_gallery["photos"] = prepared_photos

        return render_template(
            "gallery_public.html",
            gallery=page_gallery,
            page=page,
            total_pages=total_pages,
            all_count=all_count,
            highlight_count=highlight_count,
            view=view
        )

    return gallery_bp
