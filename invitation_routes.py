import uuid
import secrets
import logging
from datetime import datetime

import cloudinary.uploader

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    abort,
    flash
)

from invitation_video import generate_invitation_video


def setup_invitations(load, save, login_required):

    invitation_bp = Blueprint("invitations", __name__)

    STEPS = {
        1: "Couple",
        2: "Wedding",
        3: "Events & Celebrations",
        4: "Our Story",
        5: "Family & Contacts",
        6: "Review & Publish"
    }

    ALLOWED_TEMPLATES = [
        "royal_gold",
        "floral",
        "traditional",
        "luxury_maroon",
        "minimal_ivory"
    ]

    def get_invitations(db):
        db.setdefault("invitations", [])
        return db["invitations"]

    def find_invitation(db, invitation_id):
        return next(
            (
                item for item in get_invitations(db)
                if item.get("id") == invitation_id
            ),
            None
        )

    def find_public_invitation(db, token):
        return next(
            (
                item for item in get_invitations(db)
                if item.get("token") == token
                and item.get("published") is True
            ),
            None
        )

    # INVITATION LIST

    @invitation_bp.route("/invitations")
    @login_required
    def invitation_list():

        db = load()
        invitations = get_invitations(db)

        for invitation in invitations:
            invitation.setdefault("rsvp_responses", [])
            invitation["rsvp_count"] = len(
                invitation["rsvp_responses"]
            )

        return render_template(
            "invitations.html",
            invitations=invitations
        )

    # CREATE INVITATION

    @invitation_bp.route("/invitations/new")
    @login_required
    def invitation_new():

        db = load()

        invitation = {
            "id": uuid.uuid4().hex,
            "token": secrets.token_urlsafe(12),
            "title": "New Wedding Invitation",
            "created": datetime.utcnow().strftime("%Y-%m-%d"),
            "status": "Draft",
            "published": False,
            "current_step": 1,
            "template": "classic",
            "rsvp_enabled": True,
            "rsvp_responses": [],
            "music": "",
            "video_url": "",
            "video_public_id": "",
            "video_error": "",
            "data": {
                "couple": {},
                "wedding": {},
                "events": {},
                "story": {},
                "family": {},
                "design": {
                    "orientation": "horizontal",
                    "template": "royal_gold",
                    "background_color": "#faf6ed",
                    "text_color": "#413123",
                    "accent_color": "#966c30",
                    "music_enabled": True,
                    "couple_photo_url": "",
                    "couple_photo_public_id": ""
                }
            }
        }

        get_invitations(db).append(invitation)
        save(db)

        return redirect(
            url_for(
                "invitations.invitation_step",
                invitation_id=invitation["id"],
                step=1
            )
        )

    # ADMIN DESIGN EDITOR

    @invitation_bp.route(
        "/invitations/<invitation_id>/design",
        methods=["GET", "POST"]
    )
    @login_required
    def invitation_design(invitation_id):

        db = load()
        invitation = find_invitation(db, invitation_id)

        if not invitation:
            abort(404)

        invitation.setdefault("data", {})
        invitation["data"].setdefault("design", {})

        design = invitation["data"]["design"]

        design.setdefault("orientation", "horizontal")
        design.setdefault("template", "royal_gold")
        design.setdefault("background_color", "#faf6ed")
        design.setdefault("text_color", "#413123")
        design.setdefault("accent_color", "#966c30")
        design.setdefault("music_enabled", True)
        design.setdefault("couple_photo_url", "")
        design.setdefault("couple_photo_public_id", "")

        if request.method == "POST":

            orientation = request.form.get(
                "orientation",
                "horizontal"
            )

            if orientation not in ["horizontal", "vertical"]:
                orientation = "horizontal"

            design["orientation"] = orientation

            selected_template = request.form.get(
                "template",
                "royal_gold"
            )

            if selected_template not in ALLOWED_TEMPLATES:
                selected_template = "royal_gold"

            design["template"] = selected_template

            for field, default in [
                ("background_color", "#faf6ed"),
                ("text_color", "#413123"),
                ("accent_color", "#966c30")
            ]:

                value = request.form.get(field, default)

                if len(value) == 7 and value.startswith("#"):
                    try:
                        int(value[1:], 16)
                        design[field] = value
                    except ValueError:
                        design[field] = default
                else:
                    design[field] = default

            design["music_enabled"] = (
                request.form.get("music_enabled") == "on"
            )

            invitation["music"] = (
                "on" if design["music_enabled"] else "off"
            )

            # COUPLE PHOTO UPLOAD

            photo = request.files.get("couple_photo")

            if photo and photo.filename:

                allowed_extensions = (
                    ".jpg",
                    ".jpeg",
                    ".png",
                    ".webp"
                )

                filename = photo.filename.lower()

                if not filename.endswith(allowed_extensions):

                    flash(
                        "Only JPG, JPEG, PNG and WEBP photos are allowed."
                    )

                    return redirect(
                        url_for(
                            "invitations.invitation_design",
                            invitation_id=invitation_id
                        )
                    )

                try:

                    uploaded_photo = cloudinary.uploader.upload(
                        photo,
                        folder="vinayak-photography/invitations/couples",
                        resource_type="image"
                    )

                    design["couple_photo_url"] = (
                        uploaded_photo["secure_url"]
                    )

                    design["couple_photo_public_id"] = (
                        uploaded_photo["public_id"]
                    )

                except Exception:

                    logging.exception(
                        "COUPLE PHOTO UPLOAD ERROR"
                    )

                    save(db)

                    flash(
                        "Photo upload failed. Please check Render logs."
                    )

                    return redirect(
                        url_for(
                            "invitations.invitation_design",
                            invitation_id=invitation_id
                        )
                    )

            invitation["data"]["design"] = design

            save(db)

            flash("Invitation design saved successfully!")

            return redirect(
                url_for(
                    "invitations.invitation_design",
                    invitation_id=invitation_id
                )
            )

        return render_template(
            "invitation_designer.html",
            invitation=invitation,
            design=design
        )

    # INVITATION STEPS

    @invitation_bp.route(
        "/invitations/<invitation_id>/step/<int:step>",
        methods=["GET", "POST"]
    )
    @login_required
    def invitation_step(invitation_id, step):

        if step not in STEPS:
            abort(404)

        db = load()
        invitation = find_invitation(db, invitation_id)

        if not invitation:
            abort(404)

        invitation.setdefault("data", {})
        invitation.setdefault("rsvp_responses", [])

        if request.method == "POST":

            form_data = request.form.to_dict(flat=False)

            if step == 1:
                invitation["data"]["couple"] = form_data

            elif step == 2:
                invitation["data"]["wedding"] = form_data

            elif step == 3:
                invitation["data"]["events"] = form_data

            elif step == 4:
                invitation["data"]["story"] = form_data

            elif step == 5:
                invitation["data"]["family"] = form_data

            elif step == 6:

                invitation["template"] = request.form.get(
                    "template",
                    "classic"
                )

                invitation["rsvp_enabled"] = (
                    request.form.get("rsvp_enabled") == "on"
                )

                if request.form.get("publish") == "yes":

                    try:

                        video = generate_invitation_video(
                            invitation
                        )

                        invitation["video_url"] = video["url"]
                        invitation["video_public_id"] = video["public_id"]
                        invitation["video_error"] = ""
                        invitation["published"] = True
                        invitation["status"] = "Published"

                        invitation["published_at"] = (
                            datetime.utcnow().isoformat()
                        )

                        flash(
                            "Invitation video created successfully!"
                        )

                    except Exception:

                        logging.exception(
                            "INVITATION VIDEO GENERATION ERROR"
                        )

                        invitation["published"] = False
                        invitation["status"] = "Draft"

                        invitation["video_error"] = (
                            "Video could not be generated. "
                            "Please check Render logs."
                        )

                        save(db)

                        flash(
                            "Video could not be generated. "
                            "Please check Render logs."
                        )

                        return redirect(
                            url_for(
                                "invitations.invitation_step",
                                invitation_id=invitation_id,
                                step=6
                            )
                        )

                else:

                    invitation["published"] = False
                    invitation["status"] = "Draft"

            invitation["current_step"] = min(step + 1, 6)

            if step == 1:

                couple = invitation["data"]["couple"]

                groom = " ".join(
                    couple.get("groom_first_name", [])
                ).strip()

                bride = " ".join(
                    couple.get("bride_first_name", [])
                ).strip()

                if groom or bride:

                    invitation["title"] = (
                        (groom or "Groom")
                        + " & "
                        + (bride or "Bride")
                    )

            save(db)

            if step < 6:

                return redirect(
                    url_for(
                        "invitations.invitation_step",
                        invitation_id=invitation_id,
                        step=step + 1
                    )
                )

            return redirect(
                url_for("invitations.invitation_list")
            )

        return render_template(
            "invitation_step.html",
            invitation=invitation,
            step=step,
            steps=STEPS,
            step_title=STEPS[step]
        )

    # DELETE INVITATION

    @invitation_bp.route(
        "/invitations/<invitation_id>/delete",
        methods=["POST"]
    )
    @login_required
    def invitation_delete(invitation_id):

        db = load()

        db["invitations"] = [
            item for item in get_invitations(db)
            if item.get("id") != invitation_id
        ]

        save(db)

        flash("Invitation deleted successfully.")

        return redirect(
            url_for("invitations.invitation_list")
        )

    # PUBLIC INVITATION

    @invitation_bp.route("/invite/<token>")
    def public_invitation(token):

        db = load()
        invitation = find_public_invitation(db, token)

        if not invitation:
            abort(404)

        return render_template(
            "public_invitation.html",
            invitation=invitation
        )

    # VIDEO DOWNLOAD

    @invitation_bp.route("/invite/<token>/video")
    def public_invitation_video(token):

        db = load()
        invitation = find_public_invitation(db, token)

        if not invitation:
            abort(404)

        video_url = invitation.get("video_url", "")

        if not video_url:
            abort(404)

        download_url = video_url.replace(
            "/upload/",
            "/upload/fl_attachment/",
            1
        )

        return redirect(download_url)

    # RSVP SUBMISSION

    @invitation_bp.route(
        "/invite/<token>/rsvp",
        methods=["POST"]
    )
    def invitation_rsvp(token):

        db = load()
        invitation = find_public_invitation(db, token)

        if not invitation:
            abort(404)

        if not invitation.get("rsvp_enabled", False):
            abort(404)

        guest_name = request.form.get(
            "guest_name", ""
        ).strip()

        guest_phone = request.form.get(
            "guest_phone", ""
        ).strip()

        attendance = request.form.get(
            "attendance", ""
        ).strip()

        guests = request.form.get(
            "guests", "1"
        ).strip()

        message = request.form.get(
            "message", ""
        ).strip()

        if not guest_name or attendance not in [
            "yes", "no", "maybe"
        ]:

            flash(
                "Please enter your name and RSVP response."
            )

            return redirect(
                url_for(
                    "invitations.public_invitation",
                    token=token
                )
            )

        try:
            guest_count = max(
                1,
                min(int(guests), 20)
            )
        except (ValueError, TypeError):
            guest_count = 1

        invitation.setdefault("rsvp_responses", [])

        invitation["rsvp_responses"].append({
            "id": uuid.uuid4().hex,
            "guest_name": guest_name[:100],
            "guest_phone": guest_phone[:30],
            "attendance": attendance,
            "guests": guest_count,
            "message": message[:1000],
            "submitted_at": datetime.utcnow().isoformat()
        })

        save(db)

        flash(
            "Thank you! Your RSVP has been submitted."
        )

        return redirect(
            url_for(
                "invitations.public_invitation",
                token=token
            )
        )

    # ADMIN RSVP LIST

    @invitation_bp.route(
        "/invitations/<invitation_id>/rsvp"
    )
    @login_required
    def invitation_rsvp_list(invitation_id):

        db = load()
        invitation = find_invitation(db, invitation_id)

        if not invitation:
            abort(404)

        responses = invitation.get(
            "rsvp_responses",
            []
        )

        total = len(responses)

        attending = sum(
            1 for item in responses
            if item.get("attendance") == "yes"
        )

        not_attending = sum(
            1 for item in responses
            if item.get("attendance") == "no"
        )

        maybe = sum(
            1 for item in responses
            if item.get("attendance") == "maybe"
        )

        total_guests = sum(
            item.get("guests", 1)
            for item in responses
            if item.get("attendance") == "yes"
        )

        return render_template(
            "invitation_rsvps.html",
            invitation=invitation,
            responses=responses,
            total=total,
            attending=attending,
            not_attending=not_attending,
            maybe=maybe,
            total_guests=total_guests
        )

    return invitation_bp
