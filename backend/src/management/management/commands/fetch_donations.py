from datetime import datetime, timedelta, UTC
from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone
from management.models import update_monitor
import logging
import requests

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Fetch BuyMeACoffee donations from the last 24 hours and update the monitor"

    def handle(self, *args, **options) -> None:
        if not settings.BUYMEACOFFEE_API_KEY:
            raise Exception("BUYMEACOFFEE_API_KEY is not set")

        since = timezone.now() - timedelta(hours=24)
        count = 0
        total = 0.0

        url: str | None = "https://developers.buymeacoffee.com/api/v1/supporters"
        while url:
            response = requests.get(
                url,
                headers={"Authorization": f"Bearer {settings.BUYMEACOFFEE_API_KEY}"},
                timeout=10,
            )
            response.raise_for_status()
            payload = response.json()

            reached_older = False
            for supporter in payload["data"]:
                created = datetime.fromisoformat(supporter["support_created_on"]).replace(tzinfo=UTC)
                if created < since:
                    reached_older = True
                    break
                count += 1
                total += float(supporter["support_coffee_price"]) * supporter["support_coffees"]

            url = None if reached_older else payload["next_page_url"]

        update_monitor("buymeacoffee", logging.INFO, f"{count} donations, €{total:.2f}")
