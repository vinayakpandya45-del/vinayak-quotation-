
import os
import uuid
import hmac
import io
import logging
import math
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlparse

import cv2
import cloudinary
import cloudinary.uploader

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort,
    jsonify
)

from face_engine import (
    extract_face_embeddings,
    find_matching_embeddings
)

from face_db import (
    init_face_database,
    save_photo_faces,
    get_gallery_faces,
    delete_photo_faces,
    delete_gallery_faces
)


logging.basicConfig(level=logging.INFO)

gallery_bp = Blueprint("gallery", __name__)

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

MAX_PHOTO_SIZE = 20 * 1024 * 1024
MAX_LOGO_SIZE = 5 * 1024 * 1024
MAX_FACE_IMAGE_SIZE = 5 * 1024 * 1024

MAX_BATCH_PHOTOS = 5
MAX_GALLERY_PHOTOS = 5000
PHOTOS_PER_PAGE = 50
FACE_INDEX_BATCH = 5
FACE_MATCH_THRESHOLD = 0.363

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

    # ==========================================
    # FACE DATABASE INITIALIZATION
    # ==========================================

    try:
        init_face_database()
        logging.info("FACE DATABASE READY")
    except Exception:
        logging.exception("FACE DATABASE INITIALIZATION FAILED")

    # ==========================================
    # FACE MODEL PATHS
    # ==========================================

    BASE_DIR = Path(__file__).resolve().parent
    MODEL_DIR = BASE_DIR / "models"

    YUNET_MODEL = (
        MODEL_DIR / "face_detection_yunet_2023mar.onnx"
    )

    SFACE_MODEL = (
        MODEL_DIR / "face_recognition_sface_2021dec_int8.onnx"
    )

    # ==========================================
    # HELPERS
    # ==========================================

    def find_gallery(db, gallery_id):

        return next(
            (
                item for item in db.get("galleries", [])
                if item.get("id") == gallery_id
            ),
            None
        )

    def find_gallery_by_token(db, token):

        return next(
            (
                item for item in db.get("galleries", [])
                if item.get("token") == token
            ),
            None
        )

    def get_folder_names(gallery):

        names = []

        for name in gallery.get("folders", []):

            if isinstance(name, str) and name.strip():

                name = name.strip()

                if name not in names:
                    names.append(name)

        for photo in gallery.get("photos", []):

            name = (photo.get("folder") or "").strip()

            if name and name not in names:
                names.append(name)

        return names

    def clean_folder_name(name):

        name = " ".join((name or "").split())

        if not name or len(name) > 50:
            return None

        return name

    # ==========================================
    # FACE INDEX HELPER
    # ==========================================

    def index_photo_faces(gallery_token, photo_id, image_bytes):

        try:

            count = save_photo_faces(
                gallery_token,
                photo_id,
                image_bytes
            )

            logging.info(
                "FACE INDEX COMPLETE: photo=%s faces=%s",
                photo_id,
                count
            )

            return count

        except Exception:

            logging.exception(
                "FACE INDEX FAILED FOR PHOTO: %s",
                photo_id
            )

            return 0

    def download_cloudinary_image(image_url):

        """
        Download an existing Cloudinary photo for indexing.
        Only Cloudinary image URLs are accepted.
        """

        try:

            parsed = urlparse(image_url or "")

            if parsed.scheme != "https":
                return None

            if parsed.hostname != "res.cloudinary.com":
                return None

            req = urllib.request.Request(
                image_url,
                headers={
                    "User-Agent": "VINAYAK-PHOTOGRAPHY-FaceIndexer"
                }
            )

            with urllib.request.urlopen(
                req,
                timeout=20
            ) as response:

                image_bytes = response.read(
                    MAX_PHOTO_SIZE + 1
                )

            if not image_bytes:
                return None

            if len(image_bytes) > MAX_PHOTO_SIZE:
                return None

            return image_bytes

        except Exception:

            logging.exception(
                "CLOUDINARY IMAGE DOWNLOAD FAILED"
            )

            return None

    # ==========================================
    # WATERMARK URL
    # ==========================================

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

            if download:
                return original_url.replace(
                    "/upload/",
                    "/upload/f_jpg,fl_attachment/",
                    1
                )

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
            "/upload/c_limit,w_4500,h_4500/"
            + transformation + "/",
            1
        )

    # ==========================================
    # GALLERY LIST
    # ==========================================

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

    # ==========================================
    # CREATE GALLERY
    # ==========================================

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

                return redirect(url_for(
                    "gallery.gallery_new"
                ))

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

                "download_enabled": True,
                "screenshot_protection": False,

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

    # ==========================================
    # GALLERY DETAIL
    # ==========================================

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

            public_url = (
                request.url_root.rstrip("/")
                + url_for(
                    "gallery.public_gallery",
                    token=gallery["token"]
                )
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

    # ==========================================
    # CLIENT SETTINGS
    # ==========================================

    @gallery_bp.route(
        "/galleries/<gallery_id>/client-settings",
        methods=["POST"]
    )
    @login_required
    def gallery_client_settings(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        gallery["download_enabled"] = (
            request.form.get("download_enabled") == "on"
        )

        gallery["screenshot_protection"] = (
            request.form.get("screenshot_protection") == "on"
        )

        save(db)

        flash("Client Gallery settings updated successfully.")

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ==========================================
    # CREATE FOLDER
    # ==========================================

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

        if name.casefold() in [
            item.casefold() for item in folders
        ]:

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

    # ==========================================
    # RENAME FOLDER
    # ==========================================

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

        old_name = request.form.get(
            "old_name", ""
        ).strip()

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

            if new_name.casefold() in [
                item.casefold() for item in folders
            ]:

                flash("A folder with this name already exists.")

                return redirect(url_for(
                    "gallery.gallery_detail",
                    gallery_id=gallery_id
                ))

        gallery["folders"] = [
            new_name if item == old_name else item
            for item in folders
        ]

        for photo in gallery.get("photos", []):

            if (photo.get("folder") or "").strip() == old_name:
                photo["folder"] = new_name

        save(db)

        flash("Folder renamed successfully.")

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ==========================================
    # DELETE FOLDER
    # ==========================================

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

        name = request.form.get(
            "folder_name", ""
        ).strip()

        folders = get_folder_names(gallery)

        if name not in folders:

            flash("Folder not found.")

            return redirect(url_for(
                "gallery.gallery_detail",
                gallery_id=gallery_id
            ))

        for photo in gallery.get("photos", []):

            if (photo.get("folder") or "").strip() == name:
                photo["folder"] = ""

        gallery["folders"] = [
            item for item in folders if item != name
        ]

        save(db)

        flash(
            "Folder deleted. Its photos have not been deleted."
        )

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ==========================================
    # NORMAL PHOTO UPLOAD + FACE INDEX
    # ==========================================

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

        folder_name = request.form.get(
            "folder", ""
        ).strip()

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

                image_bytes = photo.stream.read(
                    MAX_PHOTO_SIZE + 1
                )

                result = cloudinary.uploader.upload(
                    io.BytesIO(image_bytes),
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

                gallery.setdefault(
                    "photos", []
                ).append(photo_data)

                uploaded += 1

                # Face indexing must not interrupt photo upload.
                index_photo_faces(
                    gallery["token"],
                    photo_data["id"],
                    image_bytes
                )

            except Exception:

                failed += 1

                logging.exception("PHOTO UPLOAD FAILED")

                flash(filename + " upload failed.")

        if uploaded:

            save(db)

            flash(
                str(uploaded)
                + " photo(s) uploaded successfully."
            )

        if failed:

            flash(
                str(failed)
                + " photo(s) could not be uploaded."
            )

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ==========================================
    # OLD PHOTO FACE INDEXING - 5 AT A TIME
    # ==========================================

    @gallery_bp.route(
        "/galleries/<gallery_id>/face-index",
        methods=["GET", "POST"]
    )
    @login_required
    def gallery_face_index(gallery_id):

        db = load()
        gallery = find_gallery(db, gallery_id)

        if not gallery:
            abort(404)

        try:
            offset = int(
                request.values.get("offset", 0)
            )
        except (TypeError, ValueError):
            offset = 0

        offset = max(0, offset)

        photos = gallery.get("photos", [])

        batch = photos[
            offset:offset + FACE_INDEX_BATCH
        ]

        indexed = 0
        skipped = 0

        for photo in batch:

            photo_id = photo.get("id")
            image_url = photo.get("url")

            if not photo_id or not image_url:
                skipped += 1
                continue

            image_bytes = download_cloudinary_image(
                image_url
            )

            if not image_bytes:
                skipped += 1
                continue

            try:

                index_photo_faces(
                    gallery["token"],
                    photo_id,
                    image_bytes
                )

                indexed += 1

            except Exception:

                skipped += 1

                logging.exception(
                    "OLD PHOTO INDEX FAILED"
                )

        next_offset = offset + len(batch)

        return jsonify({

            "success": True,

            "gallery": gallery.get("name"),

            "processed": len(batch),

            "indexed": indexed,

            "skipped": skipped,

            "total_photos": len(photos),

            "next_offset": (
                next_offset
                if next_offset < len(photos)
                else None
            ),

            "complete": next_offset >= len(photos)

        })

    # ==========================================
    # WATERMARK LOGO UPLOAD
    # ==========================================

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

    # ==========================================
    # WATERMARK SETTINGS
    # ==========================================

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

        position = request.form.get(
            "position", "bottom_right"
        )

        size = request.form.get(
            "size", "medium"
        )

        try:

            opacity = int(
                request.form.get("opacity", 75)
            )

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

    # ==========================================
    # WATERMARK ON / OFF
    # ==========================================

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

    # ==========================================
    # PUBLISH / UNPUBLISH
    # ==========================================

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

    # ==========================================
    # DELETE EVENT
    # ==========================================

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
                item for item in db.get("galleries", [])
                if item.get("id") != gallery_id
            ]

            save(db)

            try:
                delete_gallery_faces(gallery["token"])
            except Exception:
                logging.exception(
                    "EVENT FACE RECORD DELETE FAILED"
                )

            flash(
                "Event and its photos deleted successfully."
            )

        except Exception:

            logging.exception("EVENT DELETE FAILED")

            flash(
                "Event deletion failed. Please check Cloudinary."
            )

        return redirect(url_for("gallery.gallery_list"))

    # ==========================================
    # HIGHLIGHT PHOTO
    # ==========================================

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
                item for item in gallery.get("photos", [])
                if item.get("id") == photo_id
            ),
            None
        )

        if not photo:
            abort(404)

        photo["highlight"] = not photo.get(
            "highlight", False
        )

        save(db)

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ==========================================
    # DELETE PHOTO
    # ==========================================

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
                item for item in gallery.get("photos", [])
                if item.get("id") == photo_id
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

                if result.get("result") not in (
                    "ok", "not found"
                ):

                    raise Exception(
                        "Cloudinary could not delete photo."
                    )

            except Exception:

                logging.exception("PHOTO DELETE FAILED")

                flash("Cloudinary photo deletion failed.")

                return redirect(url_for(
                    "gallery.gallery_detail",
                    gallery_id=gallery_id
                ))

        gallery["photos"] = [
            item for item in gallery.get("photos", [])
            if item.get("id") != photo_id
        ]

        save(db)

        try:
            delete_photo_faces(
                gallery["token"],
                photo_id
            )
        except Exception:
            logging.exception(
                "PHOTO FACE RECORD DELETE FAILED"
            )

        flash("Photo deleted.")

        return redirect(url_for(
            "gallery.gallery_detail",
            gallery_id=gallery_id
        ))

    # ==========================================
    # PUBLIC PHOTO DOWNLOAD
    # ==========================================

    @gallery_bp.route(
        "/gallery/<token>/download/<photo_id>"
    )
    def public_gallery_download(token, photo_id):

        db = load()
        gallery = find_gallery_by_token(db, token)

        if not gallery or gallery.get("status") != "Published":
            abort(404)

        if not gallery.get("download_enabled", True):
            abort(403)

        photo = next(
            (
                item for item in gallery.get("photos", [])
                if item.get("id") == photo_id
            ),
            None
        )

        if not photo:
            abort(404)

        download_url = watermark_url(
            photo,
            gallery,
            download=True
        )

        if not download_url:
            abort(404)

        return redirect(download_url)

    # ==========================================
    # PUBLIC CLIENT GALLERY
    # ==========================================

    @gallery_bp.route("/gallery/<token>")
    def public_gallery(token):

        db = load()
        gallery = find_gallery_by_token(db, token)

        if not gallery or gallery.get("status") != "Published":
            abort(404)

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
                if (photo.get("folder") or "").strip() == name
            )

            for name in folders
        }

        if selected_folder:

            filtered_photos = [
                photo for photo in filtered_photos
                if (photo.get("folder") or "").strip()
                == selected_folder
            ]

        total_photos = len(filtered_photos)

        total_pages = max(
            1,
            math.ceil(total_photos / PHOTOS_PER_PAGE)
        )

        try:

            page = int(
                request.args.get("page", 1)
            )

        except (TypeError, ValueError):

            page = 1

        page = max(1, min(page, total_pages))

        start = (page - 1) * PHOTOS_PER_PAGE
        end = start + PHOTOS_PER_PAGE

        page_photos = [
            dict(photo)
            for photo in filtered_photos[start:end]
        ]

        download_enabled = gallery.get(
            "download_enabled", True
        )

        for photo in page_photos:

            photo["display_url"] = watermark_url(
                photo,
                gallery,
                download=False
            )

            if download_enabled:

                photo["download_url"] = url_for(
                    "gallery.public_gallery_download",
                    token=token,
                    photo_id=photo.get("id")
                )

            else:

                photo["download_url"] = ""

        page_gallery = dict(gallery)
        page_gallery["photos"] = page_photos

        screenshot_protection = gallery.get(
            "screenshot_protection", False
        )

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

            selected_folder=selected_folder,

            download_enabled=download_enabled,
            screenshot_protection=screenshot_protection
        )

    # ==========================================
    # PUBLIC FACE SEARCH API
    # ==========================================

    @gallery_bp.route(
        "/api/face-search/<token>",
        methods=["POST"]
    )
    def public_face_search(token):

        db = load()

        gallery = find_gallery_by_token(
            db,
            token
        )

        if not gallery or gallery.get("status") != "Published":

            return jsonify({
                "success": False,
                "message": "Gallery not found."
            }), 404

        if request.content_length and (
            request.content_length > MAX_FACE_IMAGE_SIZE + 1024 * 1024
        ):

            return jsonify({
                "success": False,
                "message": "Image is too large."
            }), 413

        face_file = (
            request.files.get("frame")
            or request.files.get("selfie")
        )

        if not face_file:

            return jsonify({
                "success": False,
                "message": "Camera frame is missing."
            }), 400

        image_bytes = face_file.stream.read(
            MAX_FACE_IMAGE_SIZE + 1
        )

        if not image_bytes:

            return jsonify({
                "success": False,
                "message": "Empty camera frame."
            }), 400

        if len(image_bytes) > MAX_FACE_IMAGE_SIZE:

            return jsonify({
                "success": False,
                "message": "Camera frame must be under 5 MB."
            }), 413

        try:

            # Customer camera image is processed in memory only.
            # It is not uploaded to Cloudinary or saved to disk.

            customer_embeddings = extract_face_embeddings(
                image_bytes,
                max_faces=1
            )

            if not customer_embeddings:

                return jsonify({
                    "success": False,
                    "message": "No clear face detected. Please face the camera."
                }), 200

            stored_embeddings = get_gallery_faces(
                gallery["token"]
            )

            if not stored_embeddings:

                return jsonify({
                    "success": True,
                    "message": "Photos are not indexed yet. Please try again later.",
                    "matches": [],
                    "indexing_required": True
                }), 200

            raw_matches = find_matching_embeddings(
                customer_embeddings[0],
                stored_embeddings,
                threshold=FACE_MATCH_THRESHOLD
            )

            # Keep only the best score for each photo.
            best_by_photo = {}

            for match in raw_matches:

                photo_id = match["photo_id"]
                score = match["score"]

                if (
                    photo_id not in best_by_photo
                    or score > best_by_photo[photo_id]
                ):

                    best_by_photo[photo_id] = score

            photo_lookup = {
                photo.get("id"): photo
                for photo in gallery.get("photos", [])
            }

            matches = []

            for photo_id, score in sorted(
                best_by_photo.items(),
                key=lambda item: item[1],
                reverse=True
            ):

                photo = photo_lookup.get(photo_id)

                if not photo:
                    continue

                display_url = watermark_url(
                    photo,
                    gallery,
                    download=False
                )

                if not display_url:
                    continue

                matches.append({

                    "id": photo_id,

                    "name": photo.get(
                        "name", "Event Photo"
                    ),

                    "url": display_url,

                    "score": round(score, 3)

                })

            return jsonify({

                "success": True,

                "message": (
                    "Matching photos found."
                    if matches
                    else "No matching photos found. Please try again."
                ),

                "matches": matches[:100]

            }), 200

        except Exception:

            logging.exception("PUBLIC FACE SEARCH FAILED")

            return jsonify({

                "success": False,

                "message": "Face search temporarily unavailable."

            }), 500

    # ==========================================
    # CANON CAMERA AUTO UPLOAD + FACE INDEX
    # ==========================================

    @gallery_bp.route(
        "/api/camera-upload/<token>",
        methods=["POST"]
    )
    def camera_auto_upload(token):

        api_key = os.environ.get(
            "CAMERA_UPLOAD_API_KEY", ""
        )

        if not api_key:

            return jsonify({
                "success": False,
                "message": "Camera API is not configured."
            }), 503

        authorization = request.headers.get(
            "Authorization", ""
        )

        supplied_key = authorization

        if supplied_key.startswith("Bearer "):
            supplied_key = supplied_key[7:]

        supplied_key = supplied_key.strip()

        if not hmac.compare_digest(
            supplied_key,
            api_key
        ):

            return jsonify({
                "success": False,
                "message": "Unauthorized."
            }), 401

        db = load()

        gallery = find_gallery_by_token(
            db,
            token
        )

        if not gallery:

            return jsonify({
                "success": False,
                "message": "Gallery not found."
            }), 404

        current_photos = gallery.get(
            "photos", []
        )

        if len(current_photos) >= MAX_GALLERY_PHOTOS:

            return jsonify({
                "success": False,
                "message": "Gallery photo limit reached."
            }), 400

        photo_file = request.files.get("photo")

        if not photo_file or not photo_file.filename:

            return jsonify({
                "success": False,
                "message": "Photo file is missing."
            }), 400

        filename = Path(
            photo_file.filename
        ).name

        extension = Path(filename).suffix.lower()

        if extension not in ALLOWED_EXTENSIONS:

            return jsonify({
                "success": False,
                "message": "Unsupported photo format."
            }), 400

        photo_bytes = photo_file.stream.read(
            MAX_PHOTO_SIZE + 1
        )

        if not photo_bytes:

            return jsonify({
                "success": False,
                "message": "Empty photo file."
            }), 400

        if len(photo_bytes) > MAX_PHOTO_SIZE:

            return jsonify({
                "success": False,
                "message": "Photo must be under 20 MB."
            }), 413

        folder_name = request.form.get(
            "folder", ""
        ).strip()

        if folder_name:

            if folder_name not in get_folder_names(gallery):

                return jsonify({
                    "success": False,
                    "message": "Invalid gallery folder."
                }), 400

        try:

            result = cloudinary.uploader.upload(
                io.BytesIO(photo_bytes),

                folder=(
                    "vinayak-photography/"
                    + gallery["token"]
                ),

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

            gallery.setdefault(
                "photos", []
            ).append(photo_data)

            save(db)

            # Index faces from original camera image bytes.
            index_photo_faces(
                gallery["token"],
                photo_data["id"],
                photo_bytes
            )

            logging.info(
                "CANON CAMERA PHOTO UPLOADED: %s",
                filename
            )

            return jsonify({

                "success": True,

                "message": "Photo uploaded successfully.",

                "photo_id": photo_data["id"],

                "filename": filename

            }), 201

        except Exception:

            logging.exception(
                "CANON CAMERA AUTO UPLOAD FAILED"
            )

            return jsonify({

                "success": False,

                "message": "Photo upload failed."

            }), 500

    # ==========================================
    # AI FACE MODEL STATUS
    # ==========================================

    @gallery_bp.route(
        "/api/face-model-status",
        methods=["GET"]
    )
    @login_required
    def face_model_status():

        try:

            if not YUNET_MODEL.exists():

                return jsonify({
                    "success": False,
                    "message": "YuNet model file not found.",
                    "path": str(YUNET_MODEL)
                }), 500

            if not SFACE_MODEL.exists():

                return jsonify({
                    "success": False,
                    "message": "SFace model file not found.",
                    "path": str(SFACE_MODEL)
                }), 500

            detector = cv2.FaceDetectorYN.create(
                str(YUNET_MODEL),
                "",
                (320, 320)
            )

            recognizer = cv2.FaceRecognizerSF.create(
                str(SFACE_MODEL),
                ""
            )

            if detector is None or recognizer is None:

                raise RuntimeError(
                    "OpenCV could not initialize AI models."
                )

            return jsonify({

                "success": True,

                "message": "AI Face Models loaded successfully.",

                "yunet": "Ready",

                "sface": "Ready",

                "opencv_version": cv2.__version__

            }), 200

        except Exception as error:

            logging.exception(
                "FACE MODEL INITIALIZATION FAILED"
            )

            return jsonify({

                "success": False,

                "message": "AI model initialization failed.",

                "error": str(error)

            }), 500

    # ==========================================
    # END
    # ==========================================

    return gallery_bp
