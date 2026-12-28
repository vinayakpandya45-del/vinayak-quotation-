import uuid
import secrets
from datetime import datetime

from flask import (
Blueprint,
render_template,
request,
redirect,
url_for,
abort,
flash
)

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

def get_invitations(db):
    if "invitations" not in db:
        db["invitations"] = []
    return db["invitations"]

def find_invitation(db, invitation_id):
    for invitation in get_invitations(db):
        if invitation.get("id") == invitation_id:
            return invitation
    return None

@invitation_bp.route("/invitations")
@login_required
def invitation_list():

    db = load()
    invitations = get_invitations(db)

    return render_template(
        "invitations.html",
        invitations=invitations
    )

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
        "music": "",
        "data": {
            "couple": {},
            "wedding": {},
            "events": {},
            "story": {},
            "family": {}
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
                "template", "classic"
            )

            invitation["rsvp_enabled"] = (
                request.form.get("rsvp_enabled") == "on"
            )

            invitation["music"] = request.form.get("music", "")

            if request.form.get("publish") == "yes":
                invitation["published"] = True
                invitation["status"] = "Published"
                invitation["published_at"] = (
                    datetime.utcnow().isoformat()
                )

            else:
                invitation["published"] = False
                invitation["status"] = "Draft"

        invitation["current_step"] = min(step + 1, 6)

        if step == 1:
            couple = invitation["data"]["couple"]
            groom = " ".join(couple.get("groom_first_name", [])).strip()
            bride = " ".join(couple.get("bride_first_name", [])).strip()

            if groom or bride:
                invitation["title"] = (
                    (groom or "Groom") + " & " +
                    (bride or "Bride")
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

@invitation_bp.route(
    "/invitations/<invitation_id>/delete",
    methods=["POST"]
)
@login_required
def invitation_delete(invitation_id):

    db = load()
    invitations = get_invitations(db)

    db["invitations"] = [
        item for item in invitations
        if item.get("id") != invitation_id
    ]

    save(db)

    return redirect(url_for("invitations.invitation_list"))

@invitation_bp.route("/invite/<token>")
def public_invitation(token):

    db = load()

    invitation = next(
        (
            item for item in get_invitations(db)
            if item.get("token") == token
            and item.get("published") is True
        ),
        None
    )

    if not invitation:
        abort(404)

    return render_template(
        "public_invitation.html",
        invitation=invitation
    )

return invitation_bp
