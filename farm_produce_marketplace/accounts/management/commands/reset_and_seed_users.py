import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management import BaseCommand, CommandError, call_command

from accounts.management.commands.seed_users import SEED_USERS


class Command(BaseCommand):
    help = 'Clear all database records and seed the demo users.'

    def handle(self, *args, **options):
        for seed_user in SEED_USERS:
            password_env = seed_user['password_env']
            password = os.environ.get(password_env)
            if not password:
                raise CommandError(
                    f'Set {password_env} in the environment before running this command.'
                )
            try:
                validate_password(password)
            except ValidationError as exc:
                raise CommandError(
                    f'Password in {password_env} does not meet requirements: {exc}'
                ) from exc

        self.stdout.write(
            self.style.WARNING(
                'This will delete all records in the default database before seeding users.'
            )
        )
        call_command('flush', interactive=True)
        call_command('seed_users')
        self.stdout.write(self.style.SUCCESS('Database reset and users seeded.'))
