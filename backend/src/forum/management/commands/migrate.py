"""
One-shot fix for migrating to a custom user model.

Why this file exists
--------------------
The production database was first created with Django's default user model
(auth.User). The admin app ran its initial migration against that user table.
Later we switched AUTH_USER_MODEL to forum.User.

After the switch, Django treats admin.0001_initial as depending on
forum.0001_initial. The admin log has a foreign key to the user model, and
the user model is now forum.User. In the database, admin.0001_initial is
already marked as applied. forum.0001_initial is not. Django sees this as
an inconsistent history and refuses to run any migration.

What this command does
----------------------
On every migrate, check for that broken state. If the state is present,
drop the four tables that belong to the old user setup and delete the
admin rows from django_migrations. The normal migrate run then recreates
those tables in the correct order against forum.User.

The four dropped tables are:
    - django_admin_log (admin action history)
    - auth_user_groups (link table)
    - auth_user_user_permissions (link table)
    - auth_user (old user table)

All admin users are lost. That is fine. Admin users only exist to log
into the admin site. No other model has a foreign key to the user table.
All other app data (forms, insurance, discussion, management) is kept.

When to delete this file
------------------------
This file only exists to migrate the current production database once.
Once prod has run this migrate, the problem is fixed forever. Any backup
taken after that runs this command as a no-op.

To make sure the file does not live in the codebase forever, the command
fails hard after 2027-06-01. When that happens, delete this file. The
default Django migrate command takes over. If you still need the fix
after that date for an old backup, run this SQL once by hand:

    DELETE FROM django_migrations WHERE app = 'admin';
    DROP TABLE IF EXISTS django_admin_log;
    DROP TABLE IF EXISTS auth_user_groups;
    DROP TABLE IF EXISTS auth_user_user_permissions;
    DROP TABLE IF EXISTS auth_user;
"""

from datetime import date

from django.core.management.base import CommandError
from django.core.management.commands.migrate import Command as MigrateCommand
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder


SELF_DESTRUCT_DATE = date(2027, 6, 1)


class Command(MigrateCommand):
    def handle(self, *args, **options) -> None:
        if date.today() >= SELF_DESTRUCT_DATE:
            raise CommandError(
                "This custom migrate command was a one-time workaround for "
                "the switch to a custom user model. The deadline to remove "
                f"it ({SELF_DESTRUCT_DATE.isoformat()}) has passed. Delete "
                "backend/src/forum/management/commands/migrate.py and run "
                "migrate again. The default Django migrate command will "
                "take over."
            )

        self.reset_pre_swap_user_tables()
        super().handle(*args, **options)

    def reset_pre_swap_user_tables(self) -> None:
        recorder = MigrationRecorder(connection)
        applied = recorder.applied_migrations()

        if ("forum", "0001_initial") in applied:
            return
        if ("admin", "0001_initial") not in applied:
            return

        # Drop children before the parent so foreign key checks pass.
        legacy_tables = (
            "django_admin_log",
            "auth_user_groups",
            "auth_user_user_permissions",
            "auth_user",
        )
        existing_tables = connection.introspection.table_names()
        with connection.cursor() as cursor:
            for table in legacy_tables:
                if table in existing_tables:
                    cursor.execute(f'DROP TABLE "{table}"')

        recorder.Migration.objects.filter(app="admin").delete()
