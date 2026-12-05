import os
import smtplib
import urllib.parse
import requests
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart


def send_email(subject: str, html_body: str):
    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER", "")
    pwd = os.getenv("SMTP_PASS", "")
    to_email = os.getenv("ALERT_EMAIL", user)
    if not (user and pwd and to_email):
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to_email
    msg.attach(MIMEText(html_body, "html"))

    with smtplib.SMTP(host, port) as srv:
        srv.starttls()
        srv.login(user, pwd)
        srv.sendmail(user, [to_email], msg.as_string())


def send_telegram(message: str):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not (token and chat_id):
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    requests.post(
        url,
        json={
            "chat_id": chat_id,
            "text": message,
            "disable_web_page_preview": True,
        },
        timeout=15,
    )


def send_whatsapp(message: str, provider: str = "callmebot", template_params: list[str] | None = None):
    if provider == "callmebot":
        phone = os.getenv("CALLMEBOT_PHONE", "")
        apikey = os.getenv("CALLMEBOT_APIKEY", "")
        if not (phone and apikey):
            return
        encoded = urllib.parse.quote(message)
        url = f"https://api.callmebot.com/whatsapp.php?phone={phone}&text={encoded}&apikey={apikey}"
        requests.get(url, timeout=15)

    elif provider == "meta":
        token = os.getenv("META_WA_TOKEN", "")
        phone_id = os.getenv("META_WA_PHONE_ID", "")
        to_num = os.getenv("META_WA_TO", "")
        if not (token and phone_id and to_num) or not template_params:
            return
        url = f"https://graph.facebook.com/v21.0/{phone_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": to_num,
            "type": "template",
            "template": {
                "name": "flight_deal_alert",
                "language": {"code": "it"},
                "components": [{
                    "type": "body",
                    "parameters": [{"type": "text", "text": p} for p in template_params[:3]]
                }],
            },
        }
        requests.post(url, json=payload, headers={"Authorization": f"Bearer {token}"}, timeout=15)