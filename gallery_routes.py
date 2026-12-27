import os
import uuid
import logging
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

ALLOWED_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp"
}

MAX_PHOTO_SIZE = 20 * 1024 * 1024
MAX_BATCH_PHOTOS = 5
MAX_GALLERY_PHOTOS = 5000


def setup_gallery(load, save, login_required):

    cloudinary.config(secure=True)

    cloudinary_url = os.environ.get("CLOUDINARY_URL", "")

    if not cloudinary_url.startswith("cloudinary://"):
        logging.error("CLOUDINARY_URL is missing or invalid.")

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

        gallery = next(
            (
                x for x in db.get("galleries", [])
                if x.get("id") == gallery_id
            ),
            None
        )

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

        gallery = next(
            (
                x for x in db.get("galleries", [])
                if x.get("id") == gallery_id
            ),
            None
        )

        if not gallery:
            abort(404)

        files = request.files.getlist("photos")

        folder_name = request.form.get("folder", "").strip()

        if not files:
            flash("Please select at least one photo.")
            return redirect(
                url_for("gallery.gallery_detail", gallery_id=gallery_id)
            )

        selected_files = [
            photo for photo in files
            if photo and photo.filename
        ]

        if len(selected_files) > MAX_BATCH_PHOTOS:
            flash("You can upload maximum 5 photos at a time.")
            return redirect(
                url_for("gallery.gallery_detail", gallery_id=gallery_id)
            )

        current_count = len(gallery.get("photos", []))

        remaining = MAX_GALLERY_PHOTOS - current_count

        if remaining <= 0:
            flash("This gallery has reached its 5000 photo limit.")
            return redirect(
                url_for("gallery.gallery_detail", gallery_id=gallery_id)
            )

        if len(selected_files) > remaining:
            flash(
                "Only "
                + str(remaining)
                + " more photos can be uploaded to this gallery."
            )
            return redirect(
                url_for("gallery.gallery_detail", gallery_id=gallery_id)
            )

        # Check all selected file sizes before uploading

        valid_files = []

        for photo in selected_files:

            filename = Path(photo.filename).name
            extension = Path(filename).suffix.lower()

            if extension not in ALLOWED_EXTENSIONS:
                flash(filename + ": Unsupported file format.")
                continue

            try:
                photo.stream.seek(0, 2)
                file_size = photo.stream.tell()
                photo.stream.seek(0)

            except Exception:
                flash(filename + ": Could not read file size.")
                continue

            if file_size <= 0:
                flash(filename + ": Empty file is not allowed.")
                continue

            if file_size > MAX_PHOTO_SIZE:
                flash(filename + ": Maximum photo size is 20 MB.")
                continue

            valid_files.append((photo, filename))

        if not valid_files:
            flash("No valid photos available for upload.")
            return redirect(
                url_for("gallery.gallery_detail", gallery_id=gallery_id)
            )

        uploaded = 0
        failed = 0

        for photo, filename in valid_files:

            try:

                logging.info(
                    "Starting Cloudinary upload: %s",
                    filename
                )

                photo.stream.seek(0)

                result = cloudinary.uploader.upload(
                    photo.stream,
                    folder=(
                        "vinayak-photography/"
                        + gallery["token"]
                    ),
                    resource_type="image",
                    overwrite=False,
                    unique_filename=True
                )

                image_url = result.get("secure_url")
                public_id = result.get("public_id")

                if not image_url or not public_id:
                    raise Exception(
                        "Cloudinary did not return image URL."
                    )

                photo_data = {
                    "id": uuid.uuid4().hex,
                    "name": filename,
                    "url": image_url,
                    "public_id": public_id,
                    "folder": folder_name,
                    "highlight": False,
                    "uploaded": datetime.now().isoformat()
                }

                gallery.setdefault("photos", []).append(photo_data)

                uploaded += 1

                logging.info(
                    "Photo uploaded successfully: %s",
                    public_id
                )

            except Exception as e:

                failed += 1

                logging.exception(
                    "CLOUDINARY UPLOAD FAILED: %s",
                    filename
                )

                flash(filename + " upload failed: " + str(e))

        if uploaded:

            try:
                save(db)

                flash(
                    str(uploaded)
                    + " photo(s) uploaded successfully."
                )

            except Exception as e:

                logging.exception("DATABASE SAVE FAILED")

                flash(
                    "Photos uploaded but database save failed: "
                    + str(e)
                )

        if failed:
            flash(str(failed) + " photo(s) could not be uploaded.")

        if not uploaded and not failed:
            flash("No photos were selected.")

        elif not uploaded:
            flash("No photos were uploaded. Please check the error above.")

        return redirect(
            url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            )
        )

    # ---------------- PUBLISH GALLERY ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/publish",
        methods=["POST"]
    )
    @login_required
    def gallery_publish(gallery_id):

        db = load()

        gallery = next(
            (
                x for x in db.get("galleries", [])
                if x.get("id") == gallery_id
            ),
            None
        )

        if not gallery:
            abort(404)

        gallery["status"] = (
            "Published"
            if gallery.get("status") != "Published"
            else "Unpublished"
        )

        save(db)

        flash("Gallery status updated.")

        return redirect(
            url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            )
        )

    # ---------------- DELETE EVENT ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/delete",
        methods=["POST"]
    )
    @login_required
    def gallery_delete(gallery_id):

        db = load()

        gallery = next(
            (
                x for x in db.get("galleries", [])
                if x.get("id") == gallery_id
            ),
            None
        )

        if not gallery:
            abort(404)

        photos = gallery.get("photos", [])

        try:

            for photo in photos:

                public_id = photo.get("public_id")

                if public_id:

                    result = cloudinary.uploader.destroy(
                        public_id,
                        resource_type="image"
                    )

                    if result.get("result") not in ("ok", "not found"):
                        raise Exception(
                            "Could not delete Cloudinary photo: "
                            + public_id
                        )

            db["galleries"] = [
                x for x in db.get("galleries", [])
                if x.get("id") != gallery_id
            ]

            save(db)

            flash(
                "Event and its photos deleted successfully."
            )

        except Exception:

            logging.exception("EVENT DELETE FAILED")

            flash(
                "Event deletion failed. Please check Cloudinary."
            )

        return redirect(url_for("gallery.gallery_list"))

    # ---------------- WATERMARK ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/watermark",
        methods=["POST"]
    )
    @login_required
    def gallery_watermark(gallery_id):

        db = load()

        gallery = next(
            (
                x for x in db.get("galleries", [])
                if x.get("id") == gallery_id
            ),
            None
        )

        if not gallery:
            abort(404)

        gallery["watermark"] = not gallery.get("watermark", False)

        save(db)

        flash("Watermark setting updated.")

        return redirect(
            url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            )
        )

    # ---------------- HIGHLIGHT PHOTO ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/highlight/<photo_id>",
        methods=["POST"]
    )
    @login_required
    def gallery_highlight(gallery_id, photo_id):

        db = load()

        gallery = next(
            (
                x for x in db.get("galleries", [])
                if x.get("id") == gallery_id
            ),
            None
        )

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

        return redirect(
            url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            )
        )

    # ---------------- DELETE PHOTO ----------------

    @gallery_bp.route(
        "/galleries/<gallery_id>/delete/<photo_id>",
        methods=["POST"]
    )
    @login_required
    def gallery_delete_photo(gallery_id, photo_id):

        db = load()

        gallery = next(
            (
                x for x in db.get("galleries", [])
                if x.get("id") == gallery_id
            ),
            None
        )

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

                logging.exception(
                    "CLOUDINARY PHOTO DELETE FAILED"
                )

                flash("Cloudinary photo deletion failed.")

                return redirect(
                    url_for(
                        "gallery.gallery_detail",
                        gallery_id=gallery_id
                    )
                )

        gallery["photos"] = [
            x for x in gallery.get("photos", [])
            if x.get("id") != photo_id
        ]

        save(db)

        flash("Photo deleted.")

        return redirect(
            url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            )
        )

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

        if not gallery:
            abort(404)

        if gallery.get("status") != "Published":
            abort(404)

        return render_template(
            "gallery_public.html",
            gallery=gallery
        )

    return gallery_bp
