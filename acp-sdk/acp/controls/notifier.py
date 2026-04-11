"""NotificationManager — Multi-channel alert notifications.

Sends critical alerts to admin via multiple channels.
All channels are PLUGGABLE — configure via environment variables.

Channels:
  - Dashboard (always active)
  - Slack (SLACK_WEBHOOK_URL)
  - Microsoft Teams (TEAMS_WEBHOOK_URL)
  - Email (SMTP_HOST, SMTP_USER, SMTP_PASS) — placeholder
  - WhatsApp (WHATSAPP_API_URL, WHATSAPP_TOKEN) — placeholder
  - Telegram (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID) — placeholder
  - SMS / Twilio (TWILIO_SID, TWILIO_TOKEN, TWILIO_FROM) — placeholder

Usage:
    notifier = NotificationManager()
    notifier.send_alert(
        title="Agent attempted unauthorized access",
        message="procurement-bot tried DROP TABLE at 2:47 AM",
        severity="critical",
        agent_name="procurement-bot",
    )
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any

logger = logging.getLogger("acp.notifier")


@dataclass
class Alert:
    title: str
    message: str
    severity: str  # warning, critical, block
    agent_name: str = ""
    tool_name: str = ""
    business_unit: str = ""
    timestamp: float = 0.0

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = time.time()


class NotificationManager:
    """Sends alerts via multiple channels. All channels are pluggable."""

    def __init__(self):
        self.slack_url = os.environ.get("SLACK_WEBHOOK_URL", "")
        self.teams_url = os.environ.get("TEAMS_WEBHOOK_URL", "")
        self.telegram_token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
        self.telegram_chat = os.environ.get("TELEGRAM_CHAT_ID", "")
        self.dashboard_url = os.environ.get("ACP_DASHBOARD_URL", "")

    def is_off_hours(self, business_start: int = 9, business_end: int = 18) -> bool:
        """Check if current time is outside business hours (weekdays 9-18 by default)."""
        now = datetime.now()
        if now.weekday() >= 5:  # Saturday=5, Sunday=6
            return True
        if now.hour < business_start or now.hour >= business_end:
            return True
        return False

    def send_alert(self, title: str, message: str, severity: str = "critical", **kwargs: Any) -> dict:
        """Send alert to all configured channels. Escalates off-hours activity."""
        # Off-hours detection — escalate to critical
        business_start = int(os.environ.get("ACP_BUSINESS_HOURS_START", "9"))
        business_end = int(os.environ.get("ACP_BUSINESS_HOURS_END", "18"))
        if self.is_off_hours(business_start, business_end):
            title = f"[OFF-HOURS] {title}"
            severity = "critical"

        alert = Alert(title=title, message=message, severity=severity, **kwargs)
        results = {}

        # Dashboard — always active (via WebSocket broadcast)
        results["dashboard"] = self._send_dashboard(alert)

        # Slack
        if self.slack_url:
            results["slack"] = self._send_slack(alert)

        # Teams
        if self.teams_url:
            results["teams"] = self._send_teams(alert)

        # Telegram
        if self.telegram_token and self.telegram_chat:
            results["telegram"] = self._send_telegram(alert)

        # Email — placeholder
        results["email"] = "placeholder"

        # WhatsApp — placeholder
        results["whatsapp"] = "placeholder"

        # SMS — placeholder
        results["sms"] = "placeholder"

        logger.info(f"[Notifier] Alert sent: {title} ({severity}) → {list(results.keys())}")
        return results

    def _send_dashboard(self, alert: Alert) -> str:
        """Post alert to dashboard via API."""
        if not self.dashboard_url:
            return "no_url"
        try:
            import httpx
            httpx.post(f"{self.dashboard_url}/api/content-violations", json={
                "agent_name": alert.agent_name,
                "tool_name": alert.tool_name,
                "violation_type": "alert",
                "pattern_matched": alert.title,
                "severity": alert.severity,
                "content_snippet": alert.message[:200],
                "direction": "system",
            }, timeout=3)
            return "sent"
        except Exception:
            return "failed"

    def _send_slack(self, alert: Alert) -> str:
        """Send to Slack via webhook."""
        try:
            import httpx
            emoji = "🚨" if alert.severity == "critical" else "⚠️" if alert.severity == "block" else "ℹ️"
            httpx.post(self.slack_url, json={
                "text": f"{emoji} *ACP {alert.severity.upper()}*\n"
                        f"*{alert.title}*\n"
                        f"Agent: {alert.agent_name}\n"
                        f"{alert.message}",
            }, timeout=5)
            return "sent"
        except Exception:
            return "failed"

    def _send_teams(self, alert: Alert) -> str:
        """Send to Microsoft Teams via webhook."""
        try:
            import httpx
            httpx.post(self.teams_url, json={
                "title": f"ACP {alert.severity.upper()}: {alert.title}",
                "text": f"**Agent:** {alert.agent_name}\n\n{alert.message}",
            }, timeout=5)
            return "sent"
        except Exception:
            return "failed"

    def _send_telegram(self, alert: Alert) -> str:
        """Send to Telegram via bot API."""
        try:
            import httpx
            text = f"🚨 ACP {alert.severity.upper()}\n{alert.title}\nAgent: {alert.agent_name}\n{alert.message}"
            httpx.post(
                f"https://api.telegram.org/bot{self.telegram_token}/sendMessage",
                json={"chat_id": self.telegram_chat, "text": text},
                timeout=5,
            )
            return "sent"
        except Exception:
            return "failed"

    # Placeholder methods — implement when credentials provided
    def _send_email(self, alert: Alert) -> str:
        """Email via SMTP — placeholder."""
        # TODO: implement with smtplib when SMTP_HOST configured
        return "placeholder"

    def _send_whatsapp(self, alert: Alert) -> str:
        """WhatsApp via API — placeholder."""
        # TODO: implement with WhatsApp Business API
        return "placeholder"

    def _send_sms(self, alert: Alert) -> str:
        """SMS via Twilio — placeholder."""
        # TODO: implement with Twilio when credentials provided
        return "placeholder"
