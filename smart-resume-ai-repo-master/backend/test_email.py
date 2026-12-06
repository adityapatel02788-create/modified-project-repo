"""
CLI utility to verify Smart Resume AI email / SMTP configuration.

Usage:
    python backend/test_email.py recipient@example.com
    python backend/test_email.py recipient@example.com --subject "SMTP Test"
"""

import argparse
import os
import sys

_BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from app import (
    dispatch_email,
    get_email_api_config,
    get_smtp_config,
    is_smtp_placeholder,
    is_valid_email,
    mask_email,
    validate_smtp_config,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Send a test email using the configured SMTP / Email API environment variables."
    )
    parser.add_argument("recipient", help="Destination email address to send the test message to.")
    parser.add_argument(
        "--subject",
        default="Smart Resume AI - SMTP Test Email",
        help="Optional subject line for the test email.",
    )
    args = parser.parse_args()

    recipient = args.recipient.strip()
    if not is_valid_email(recipient):
        print(f"[ERROR] Invalid recipient email address: '{recipient}'", file=sys.stderr)
        return 1

    api_cfg = get_email_api_config()
    smtp_cfg = get_smtp_config()

    masked_user = (
        mask_email(smtp_cfg["user"])
        if smtp_cfg["user"] and not is_smtp_placeholder(smtp_cfg["user"])
        else "(not set)"
    )
    host_display = (
        smtp_cfg["host"]
        if smtp_cfg["host"] and not is_smtp_placeholder(smtp_cfg["host"])
        else "(not set)"
    )

    print("=== Email Configuration Diagnostics ===")
    print(f"MAIL_MAILER       : {smtp_cfg['mailer']}")
    print(f"EMAIL_API_KEY     : {'[SET]' if api_cfg['is_configured'] else '[NOT SET]'}")
    print(f"MAIL_HOST         : {host_display}")
    print(f"MAIL_PORT         : {smtp_cfg['port_raw']} (resolved: {smtp_cfg['port']})")
    print(f"MAIL_ENCRYPTION   : {smtp_cfg['encryption']}")
    print(f"MAIL_USERNAME     : {masked_user}")
    print(f"MAIL_PASSWORD     : {'[SET]' if smtp_cfg['password'] and not is_smtp_placeholder(smtp_cfg['password']) else '[NOT SET]'}")
    print(f"MAIL_FROM_ADDRESS : {smtp_cfg['from_addr']}")
    print(f"MAIL_FROM_NAME    : {smtp_cfg['from_name']}")
    print(f"Recipient         : {mask_email(recipient)}")
    print("=======================================")

    if not api_cfg["is_configured"] and smtp_cfg["mailer"] in ("smtp", "auto"):
        missing = validate_smtp_config(smtp_cfg)
        if missing:
            print(f"[VALIDATION ERROR] Missing or invalid SMTP fields: {', '.join(missing)}", file=sys.stderr)

    text_body = (
        "Hello,\n\n"
        "This is a test email from Smart Resume AI Builder.\n"
        "If you received this message, your server email configuration is working properly.\n"
    )
    html_body = (
        "<html><body style='font-family: sans-serif; padding: 20px;'>"
        "<h2>Smart Resume AI - Email Configuration Test</h2>"
        "<p>If you received this message, your server email configuration is working properly.</p>"
        "</body></html>"
    )

    sent, result_msg = dispatch_email(
        recipient,
        args.subject,
        text_body,
        html_body,
        include_detail=True,
    )

    if sent:
        print(f"[SUCCESS] Test email sent to {mask_email(recipient)}: {result_msg}")
        return 0

    print(f"[FAILED] {result_msg}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
