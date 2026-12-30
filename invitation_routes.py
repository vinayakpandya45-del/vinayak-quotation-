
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

    CARD_CATEGORIES = [
        "Wedding Invitation",
        "Save the Date",
        "Royal Wedding",
        "Floral Wedding",
        "Traditional Wedding",
        "Haldi / Mehndi",
        "Engagement",
        "Reception",
        "Birthday"
    ]

    CARD_DESIGNS = [
        "floral_pink",
        "luxury_maroon",
        "traditional_red",
        "peacock_blue",
        "pastel_elegant"
    ]

    # =====================================================
    # OLD INVITATION HELPERS
    # =====================================================

    def get_invitations(db):
        if not isinstance(db.get("invitations"), list):
            db["invitations"] = []
        return db["invitations"]

    def find_invitation(db, invitation_id):
        for invitation in get_invitations(db):
            if invitation.get("id") == invitation_id:
                return invitation
        return None

    def find_public_invitation(db, token):
        for invitation in get_invitations(db):
            if (
                invitation.get("token") == token
                and invitation.get("published")
            ):
                return invitation
        return None

    # =====================================================
    # NEW INVITATION CARD HELPERS
    # =====================================================

    def get_invitation_cards(db):
        if not isinstance(db.get("invitation_cards"), list):
            db["invitation_cards"] = []
        return db["invitation_cards"]

    def find_invitation_card(db, card_id):
        for card in get_invitation_cards(db):
            if card.get("id") == card_id:
                return card
        return None

    def upload_card_file(file, folder):
        if not file or not file.filename:
            return None

        result = cloudinary.uploader.upload(
            file,
            folder=folder,
            resource_type="image"
        )

        return {
            "url": result.get("secure_url", ""),
            "public_id": result.get("public_id", "")
        }

    def card_form_data(card=None):
        card = card or {}

        return {
            "title": request.form.get(
                "title", card.get("title", "My Invitation")
            ).strip(),

            "category": request.form.get(
                "category", card.get("category", "Wedding Invitation")
            ),

            "design": request.form.get(
                "design", card.get("design", "floral_pink")
            ),

            "orientation": request.form.get(
                "orientation", card.get("orientation", "portrait")
            ),

            "groom_name": request.form.get(
                "groom_name", card.get("groom_name", "")
            ).strip(),

            "bride_name": request.form.get(
                "bride_name", card.get("bride_name", "")
            ).strip(),

            "event_date": request.form.get(
                "event_date", card.get("event_date", "")
            ).strip(),

            "event_time": request.form.get(
                "event_time", card.get("event_time", "")
            ).strip(),

            "venue": request.form.get(
                "venue", card.get("venue", "")
            ).strip(),

            "message": request.form.get(
                "message", card.get("message", "")
            ).strip(),

            "host_name": request.form.get(
                "host_name", card.get("host_name", "")
            ).strip(),

            "phone": request.form.get(
                "phone", card.get("phone", "")
            ).strip()
        }

    # =====================================================
    # OLD INVITATIONS LIST
    # =====================================================

    @invitation_bp.route("/invitations")
    @login_required
    def invitation_list():

        db = load()
        invitations = get_invitations(db)

        for invitation in invitations:
            responses = invitation.get("rsvp_responses", [])
            invitation["rsvp_count"] = len(responses)

        return render_template(
            "invitations.html",
            invitations=invitations
        )

    # =====================================================
    # CREATE OLD VIDEO INVITATION
    # =====================================================

    @invitation_bp.route("/invitations/new")
    @login_required
    def invitation_new():

        db = load()

        invitation = {
            "id": uuid.uuid4().hex,
            "token": secrets.token_urlsafe(24),
            "title": "New Wedding Invitation",
            "created_at": datetime.utcnow().isoformat(),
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

    # =====================================================
    # OLD INVITATION DESIGNER
    # =====================================================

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
                "orientation", "horizontal"
            )

            if orientation not in ["horizontal", "vertical"]:
                orientation = "horizontal"

            template = request.form.get(
                "template", "royal_gold"
            )

            if template not in ALLOWED_TEMPLATES:
                template = "royal_gold"

            design["orientation"] = orientation
            design["template"] = template

            for field, default in [
                ("background_color", "#faf6ed"),
                ("text_color", "#413123"),
                ("accent_color", "#966c30")
            ]:
                value = request.form.get(field, default)

                if (
                    isinstance(value, str)
                    and len(value) == 7
                    and value.startswith("#")
                ):
                    design[field] = value

            design["music_enabled"] = (
                request.form.get("music_enabled") == "on"
            )

            photo = request.files.get("couple_photo")

            if photo and photo.filename:
                try:
                    uploaded = cloudinary.uploader.upload(
                        photo,
                        folder="vinayak-photography/invitations/couples",
                        resource_type="image"
                    )

                    design["couple_photo_url"] = uploaded.get(
                        "secure_url", ""
                    )

                    design["couple_photo_public_id"] = uploaded.get(
                        "public_id", ""
                    )

                except Exception:
                    logging.exception(
                        "INVITATION PHOTO UPLOAD ERROR"
                    )
                    flash("Couple photo upload failed.")

            save(db)

            flash("Invitation design saved successfully.")

        return render_template(
            "invitation_designer.html",
            invitation=invitation,
            design=design
        )

    # =====================================================
    # OLD INVITATION STEPS
    # =====================================================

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

        for section in [
            "couple",
            "wedding",
            "events",
            "story",
            "family",
            "design"
        ]:
            invitation["data"].setdefault(section, {})

        if request.method == "POST":

            if step == 1:
                invitation["data"]["couple"] = (
                    request.form.to_dict(flat=False)
                )

            elif step == 2:
                invitation["data"]["wedding"] = (
                    request.form.to_dict(flat=False)
                )

            elif step == 3:
                invitation["data"]["events"] = (
                    request.form.to_dict(flat=False)
                )

            elif step == 4:
                invitation["data"]["story"] = (
                    request.form.to_dict(flat=False)
                )

            elif step == 5:
                invitation["data"]["family"] = (
                    request.form.to_dict(flat=False)
                )

            elif step == 6:

                invitation["template"] = request.form.get(
                    "template", "classic"
                )

                invitation["rsvp_enabled"] = (
                    request.form.get("rsvp_enabled") == "on"
                )

                invitation["music"] = request.form.get(
                    "music", ""
                )

                if request.form.get("publish") == "yes":

                    try:
                        video = generate_invitation_video(
                            invitation
                        )

                        invitation["video_url"] = video.get(
                            "url", ""
                        )

                        invitation["video_public_id"] = video.get(
                            "public_id", ""
                        )

                        invitation["video_error"] = ""
                        invitation["published"] = True
                        invitation["status"] = "Published"
                        invitation["published_at"] = (
                            datetime.utcnow().isoformat()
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
                            "Video generation failed. "
                            "Please try again."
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

            save(db)

            if step == 6:
                flash("Invitation saved successfully.")

                return redirect(
                    url_for("invitations.invitation_list")
                )

            return redirect(
                url_for(
                    "invitations.invitation_step",
                    invitation_id=invitation_id,
                    step=step + 1
                )
            )

        return render_template(
            "invitation_step.html",
            invitation=invitation,
            step=step,
            steps=STEPS,
            step_title=STEPS[step]
        )

    # =====================================================
    # DELETE OLD INVITATION
    # =====================================================

    @invitation_bp.route(
        "/invitations/<invitation_id>/delete",
        methods=["POST"]
    )
    @login_required
    def invitation_delete(invitation_id):

        db = load()
        invitations = get_invitations(db)

        invitation = find_invitation(db, invitation_id)

        if not invitation:
            abort(404)

        db["invitations"] = [
            item for item in invitations
            if item.get("id") != invitation_id
        ]

        save(db)

        flash("Invitation deleted successfully.")

        return redirect(
            url_for("invitations.invitation_list")
        )

    # =====================================================
    # PUBLIC INVITATION
    # =====================================================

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

    # =====================================================
    # PUBLIC INVITATION VIDEO DOWNLOAD
    # =====================================================

    @invitation_bp.route("/invite/<token>/video")
    def invitation_video_download(token):

        db = load()
        invitation = find_public_invitation(db, token)

        if not invitation:
            abort(404)

        video_url = invitation.get("video_url")

        if not video_url:
            abort(404)

        from flask import redirect

        return redirect(video_url)

    # =====================================================
    # PUBLIC RSVP
    # =====================================================

    @invitation_bp.route(
        "/invite/<token>/rsvp",
        methods=["POST"]
    )
    def invitation_rsvp(token):

        db = load()
        invitation = find_public_invitation(db, token)

        if not invitation:
            abort(404)

        if not invitation.get("rsvp_enabled", True):
            abort(404)

        guest_name = request.form.get(
            "guest_name", ""
        ).strip()

        guest_phone = request.form.get(
            "guest_phone", ""
        ).strip()

        attendance = request.form.get(
            "attendance", ""
        ).strip().lower()

        guests_raw = request.form.get("guests", "1")

        message = request.form.get(
            "message", ""
        ).strip()

        if not guest_name:
            flash("Please enter your name.")
            return redirect(
                url_for(
                    "invitations.public_invitation",
                    token=token
                )
            )

        if attendance not in ["yes", "no", "maybe"]:
            flash("Please select your attendance.")
            return redirect(
                url_for(
                    "invitations.public_invitation",
                    token=token
                )
            )

        try:
            guests = int(guests_raw)
        except (TypeError, ValueError):
            guests = 1

        guests = max(1, min(guests, 20))

        invitation.setdefault("rsvp_responses", [])

        invitation["rsvp_responses"].append({
            "id": uuid.uuid4().hex,
            "guest_name": guest_name[:100],
            "guest_phone": guest_phone[:30],
            "attendance": attendance,
            "guests": guests,
            "message": message[:1000],
            "submitted_at": datetime.utcnow().isoformat()
        })

        save(db)

        flash("Your RSVP has been submitted successfully.")

        return redirect(
            url_for(
                "invitations.public_invitation",
                token=token
            )
        )

    # =====================================================
    # RSVP REPORT
    # =====================================================

    @invitation_bp.route(
        "/invitations/<invitation_id>/rsvp"
    )
    @login_required
    def invitation_rsvps(invitation_id):

        db = load()
        invitation = find_invitation(db, invitation_id)

        if not invitation:
            abort(404)

        responses = invitation.get("rsvp_responses", [])

        attending = [
            item for item in responses
            if item.get("attendance") == "yes"
        ]

        not_attending = [
            item for item in responses
            if item.get("attendance") == "no"
        ]

        maybe = [
            item for item in responses
            if item.get("attendance") == "maybe"
        ]

        total_guests = sum(
            int(item.get("guests", 1) or 1)
            for item in attending
        )

        return render_template(
            "invitation_rsvps.html",
            invitation=invitation,
            responses=responses,
            total=len(responses),
            attending=len(attending),
            not_attending=len(not_attending),
            maybe=len(maybe),
            total_guests=total_guests
        )

    # =====================================================
    # INVITATION CARD LIST
    # =====================================================

    @invitation_bp.route("/invitation-cards")
    @login_required
    def invitation_card_list():

        db = load()
        cards = get_invitation_cards(db)

        return render_template(
            "invitation_cards.html",
            cards=cards
        )

    # =====================================================
    # CREATE INVITATION CARD
    # =====================================================

    @invitation_bp.route(
        "/invitation-cards/new",
        methods=["GET", "POST"]
    )
    @login_required
    def invitation_card_new():

        db = load()

        if request.method == "POST":

            card_data = card_form_data()

            if not card_data["title"]:
                flash("Please enter invitation title.")

                return render_template(
                    "invitation_card_form.html",
                    card=card_data,
                    categories=CARD_CATEGORIES,
                    designs=CARD_DESIGNS
                )

            if card_data["category"] not in CARD_CATEGORIES:
                card_data["category"] = "Wedding Invitation"

            if card_data["design"] not in CARD_DESIGNS:
                card_data["design"] = "floral_pink"

            if card_data["orientation"] not in [
                "portrait",
                "landscape"
            ]:
                card_data["orientation"] = "portrait"

            card_data["id"] = uuid.uuid4().hex

            card_data["created_at"] = (
                datetime.utcnow().isoformat()
            )

            card_data["photo_url"] = ""
            card_data["photo_public_id"] = ""
            card_data["logo_url"] = ""
            card_data["logo_public_id"] = ""

            try:

                photo = upload_card_file(
                    request.files.get("card_photo"),
                    "vinayak-photography/invitation-cards/photos"
                )

                if photo:
                    card_data["photo_url"] = photo["url"]
                    card_data["photo_public_id"] = photo["public_id"]

                logo = upload_card_file(
                    request.files.get("card_logo"),
                    "vinayak-photography/invitation-cards/logos"
                )

                if logo:
                    card_data["logo_url"] = logo["url"]
                    card_data["logo_public_id"] = logo["public_id"]

            except Exception:

                logging.exception(
                    "INVITATION CARD UPLOAD ERROR"
                )

                flash("Photo or logo upload failed.")

                return render_template(
                    "invitation_card_form.html",
                    card=card_data,
                    categories=CARD_CATEGORIES,
                    designs=CARD_DESIGNS
                )

            get_invitation_cards(db).append(card_data)
            save(db)

            flash("Invitation card created successfully.")

            return redirect(
                url_for(
                    "invitations.invitation_card_preview",
                    card_id=card_data["id"]
                )
            )

        return render_template(
            "invitation_card_form.html",
            card={},
            categories=CARD_CATEGORIES,
            designs=CARD_DESIGNS
        )

    # =====================================================
    # EDIT INVITATION CARD
    # =====================================================

    @invitation_bp.route(
        "/invitation-cards/<card_id>/edit",
        methods=["GET", "POST"]
    )
    @login_required
    def invitation_card_edit(card_id):

        db = load()
        card = find_invitation_card(db, card_id)

        if not card:
            abort(404)

        if request.method == "POST":

            updated = card_form_data(card)

            if not updated["title"]:
                flash("Please enter invitation title.")

                return render_template(
                    "invitation_card_form.html",
                    card=card,
                    categories=CARD_CATEGORIES,
                    designs=CARD_DESIGNS
                )

            if updated["category"] not in CARD_CATEGORIES:
                updated["category"] = "Wedding Invitation"

            if updated["design"] not in CARD_DESIGNS:
                updated["design"] = "floral_pink"

            if updated["orientation"] not in [
                "portrait",
                "landscape"
            ]:
                updated["orientation"] = "portrait"

            card.update(updated)

            try:

                photo = upload_card_file(
                    request.files.get("card_photo"),
                    "vinayak-photography/invitation-cards/photos"
                )

                if photo:
                    card["photo_url"] = photo["url"]
                    card["photo_public_id"] = photo["public_id"]

                logo = upload_card_file(
                    request.files.get("card_logo"),
                    "vinayak-photography/invitation-cards/logos"
                )

                if logo:
                    card["logo_url"] = logo["url"]
                    card["logo_public_id"] = logo["public_id"]

            except Exception:

                logging.exception(
                    "INVITATION CARD UPDATE UPLOAD ERROR"
                )

                flash("Photo or logo upload failed.")

                return render_template(
                    "invitation_card_form.html",
                    card=card,
                    categories=CARD_CATEGORIES,
                    designs=CARD_DESIGNS
                )

            card["updated_at"] = datetime.utcnow().isoformat()

            save(db)

            flash("Invitation card updated successfully.")

            return redirect(
                url_for(
                    "invitations.invitation_card_preview",
                    card_id=card_id
                )
            )

        return render_template(
            "invitation_card_form.html",
            card=card,
            categories=CARD_CATEGORIES,
            designs=CARD_DESIGNS
        )

    # =====================================================
    # INVITATION CARD PREVIEW
    # =====================================================

    @invitation_bp.route(
        "/invitation-cards/<card_id>/preview"
    )
    @login_required
    def invitation_card_preview(card_id):

        db = load()
        card = find_invitation_card(db, card_id)

        if not card:
            abort(404)

        return render_template(
            "invitation_card_preview.html",
            card=card
        )

    # =====================================================
    # DELETE INVITATION CARD
    # =====================================================

    @invitation_bp.route(
        "/invitation-cards/<card_id>/delete",
        methods=["POST"]
    )
    @login_required
    def invitation_card_delete(card_id):

        db = load()
        cards = get_invitation_cards(db)

        card = find_invitation_card(db, card_id)

        if not card:
            abort(404)

        db["invitation_cards"] = [
            item for item in cards
            if item.get("id") != card_id
        ]

        save(db)

        flash("Invitation card deleted successfully.")

        return redirect(
            url_for("invitations.invitation_card_list")
        )

    # =====================================================
    # RETURN BLUEPRINT
    # =====================================================

    return invitation_bp
