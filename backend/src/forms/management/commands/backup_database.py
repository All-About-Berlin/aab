from datetime import datetime
from dateutil.relativedelta import relativedelta
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import connection
from django.utils import timezone
from management.models import update_monitor
from subprocess import run
import logging


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Creates dated database backups, deletes old backups"

    def handle(self, *args, **options):
        try:
            settings.DATABASE_BACKUPS_DIR.mkdir(parents=True, exist_ok=True)
            backup_file = settings.DATABASE_BACKUPS_DIR / (timezone.now().strftime("%Y-%m-%d") + ".db")
            logger.info(f"Backing up database to {str(backup_file)}")
            if backup_file.exists():
                backup_file.unlink()
            with connection.cursor() as cursor:
                cursor.execute(f"VACUUM INTO '{backup_file}'")

            one_month_ago = datetime.now() - relativedelta(months=1)
            for file in settings.DATABASE_BACKUPS_DIR.iterdir():
                if file.is_file():
                    try:
                        file_date = timezone.make_aware(
                            datetime.strptime(file.stem, "%Y-%m-%d"), timezone.get_current_timezone()
                        )
                        if file_date.date() < one_month_ago.date():
                            logger.info(f"Removing old database backup at {str(file)}")
                            file.unlink()
                    except ValueError:
                        pass

            if settings.DATABASE_BACKUPS_COPY_DIR:
                settings.DATABASE_BACKUPS_COPY_DIR.mkdir(parents=True, exist_ok=True)
                source = str(settings.DATABASE_BACKUPS_DIR).rstrip("/") + "/"
                destination = str(settings.DATABASE_BACKUPS_COPY_DIR).rstrip("/") + "/"
                logger.info(f"Syncing {source} to {destination}")
                run(["rsync", "-a", source, destination], check=True)
        except Exception as exc:
            logger.exception("Database backup failed")
            update_monitor("backup-database", logging.ERROR, str(exc))
        else:
            logger.info("Database backup complete")
            update_monitor("backup-database", logging.INFO)
