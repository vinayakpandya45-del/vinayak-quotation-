# VINAYAK PHOTOGRAPHY – Quotation Website
Responsive Flask starter website for desktop and mobile.

## Local run
1. Install Python 3.10+
2. `pip install -r requirements.txt`
3. `python app.py`
4. Open http://127.0.0.1:5000

Initial login: `admin` / `vinayak123`

## Deploy to Render
1. Create a NEW GitHub repository and upload all files/folders in this project.
2. In Render choose New + -> Web Service and connect that repository.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn app:app`
5. Add environment variables ADMIN_USER and a strong ADMIN_PASSWORD. SECRET_KEY should be a long random secret.
6. IMPORTANT: configure persistent disk mounted at `/opt/render/project/src/data` before using real customer quotations. Without persistent storage, local JSON data can be lost on redeploy/restart.

## Current scope
Dashboard, quotation creation, packages/add-ons, studio settings, public client quote link, status updates, browser print-to-PDF.
This is a starter build. It does not yet include secure multi-user accounts, client acceptance signatures, email/SMS delivery, payment gateway, invitation builder, event photo gallery, face recognition, or FTP camera receiver. Those need separate implementation and testing.
