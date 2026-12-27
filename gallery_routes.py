import os
import uuid
from datetime import datetime
from pathlib import Path

import cloudinary
import cloudinary.uploader

from flask import (
    Blueprint, render_template, request,
    redirect, url_for, flash, abort
)


gallery_bp = Blueprint("gallery", __name__)

ALLOWED_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp"
}


def setup_gallery(load, save, login_required):

    cloudinary.config(
        secure=True
    )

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

    @gallery_bp.route(
        "/galleries/new",
        methods=["GET", "POST"]
    )
    @login_required
    def gallery_new():

        if request.method == "POST":

            name = request.form.get(
                "name", ""
            ).strip()

            event_date = request.form.get(
                "event_date", ""
            ).strip()

            location = request.form.get(
                "location", ""
            ).strip()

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

    @gallery_bp.route(
        "/galleries/<gallery_id>"
    )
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

        return render_template(
            "gallery_detail.html",
            gallery=gallery
        )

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

        folder_name = request.form.get(
            "folder", ""
        ).strip()

        uploaded = 0

        for photo in files:

            if not photo or not photo.filename:
                continue

            extension = Path(
                photo.filename
            ).suffix.lower()

            if extension not in ALLOWED_EXTENSIONS:
                continue

            try:

                result = cloudinary.uploader.upload(
                    photo,
                    folder=(
                        "vinayak-photography/"
                        + gallery["token"]
                    ),
                    resource_type="image",
                    overwrite=False
                )

                photo_data = {
                    "id": uuid.uuid4().hex,
                    "name": Path(photo.filename).name,
                    "url": result.get("secure_url"),
                    "public_id": result.get("public_id"),
                    "folder": folder_name,
                    "highlight": False,
                    "uploaded": datetime.now().isoformat()
                }

                gallery.setdefault(
                    "photos", []
                ).append(photo_data)

                uploaded += 1

            except Exception:
                flash(
                    "Some photos could not be uploaded."
                )

        save(db)

        if uploaded:
            flash(
                str(uploaded)
                + " photo(s) uploaded successfully."
            )
        else:
            flash("No photos were uploaded.")

        return redirect(
            url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            )
        )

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

        flash(
            "Gallery status updated."
        )

        return redirect(
            url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            )
        )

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

        gallery["watermark"] = not gallery.get(
            "watermark", False
        )

        save(db)

        flash("Watermark setting updated.")

        return redirect(
            url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            )
        )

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

        photo["highlight"] = not photo.get(
            "highlight", False
        )

        save(db)

        return redirect(
            url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            )
        )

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
            cloudinary.uploader.destroy(
                public_id,
                resource_type="image"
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

    @gallery_bp.route(
        "/gallery/<token>"
    )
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

अभी क्या करना है?

1. GitHub में "gallery_routes.py" खोलें।
2. ऊपर का पूरा कोड डालें।
3. Commit changes दबाएँ।

अभी "app.py" में कोई बदलाव मत करना।

हो जाने पर Ho Gaya लिखें। फिर अगला काम करेंगे।
