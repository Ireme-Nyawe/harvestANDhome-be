import os

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User


SEED_USERS = (
    {
        'email': 'admin@example.com',
        'first_name': 'Site',
        'last_name': 'Admin',
        'phone': '000-000-0000',
        'role': User.Role.ADMIN,
        'is_superuser': True,
        'password_env': 'SEED_ADMIN_PASSWORD',
    },
    {
        'email': 'buyer1@example.com',
        'first_name': 'Buyer',
        'last_name': 'One',
        'phone': '000-000-0001',
        'role': User.Role.BUYER,
        'password_env': 'SEED_BUYER1_PASSWORD',
    },
    {
        'email': 'buyer2@example.com',
        'first_name': 'Buyer',
        'last_name': 'Two',
        'phone': '000-000-0002',
        'role': User.Role.BUYER,
        'password_env': 'SEED_BUYER2_PASSWORD',
    },
    {
        'email': 'buyer3@example.com',
        'first_name': 'Buyer',
        'last_name': 'Three',
        'phone': '000-000-0003',
        'role': User.Role.BUYER,
        'password_env': 'SEED_BUYER3_PASSWORD',
    },
    {
        'email': 'seller1@example.com',
        'first_name': 'Seller',
        'last_name': 'One',
        'phone': '000-000-0004',
        'role': User.Role.SELLER,
        'password_env': 'SEED_SELLER1_PASSWORD',
    },
    {
        'email': 'seller2@example.com',
        'first_name': 'Seller',
        'last_name': 'Two',
        'phone': '000-000-0005',
        'role': User.Role.SELLER,
        'password_env': 'SEED_SELLER2_PASSWORD',
    },
)


class Command(BaseCommand):
    help = 'Create one superuser, three buyers, and two sellers.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset-existing-passwords',
            action='store_true',
            help='Reset passwords for existing seed users from their environment variables.',
        )

    def handle(self, *args, **options):
        users_by_email = {
            user.email: user
            for user in User.objects.filter(
                email__in=[seed_user['email'] for seed_user in SEED_USERS]
            )
        }

        missing_users = []
        for seed_user in SEED_USERS:
            existing_user = users_by_email.get(seed_user['email'])
            if existing_user is None:
                missing_users.append(seed_user)
                continue
            if existing_user.role != seed_user['role']:
                raise CommandError(
                    f"{seed_user['email']} already exists with role "
                    f"{existing_user.role}, expected {seed_user['role']}."
                )
            if seed_user.get('is_superuser') and not (
                existing_user.is_staff and existing_user.is_superuser
            ):
                raise CommandError(
                    f"{seed_user['email']} exists but is not a superuser."
                )

        if not missing_users:
            if not options['reset_existing_passwords']:
                self.stdout.write(self.style.SUCCESS('All seed users already exist.'))
                return

        users_to_reset = (
            [user for user in SEED_USERS if user['email'] in users_by_email]
            if options['reset_existing_passwords']
            else []
        )
        users_requiring_passwords = missing_users + users_to_reset

        passwords = {}
        for seed_user in users_requiring_passwords:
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
            passwords[seed_user['email']] = password

        with transaction.atomic():
            for seed_user in missing_users:
                user_data = {
                    key: value
                    for key, value in seed_user.items()
                    if key not in ('email', 'is_superuser', 'password_env')
                }
                if seed_user.get('is_superuser'):
                    User.objects.create_superuser(
                        email=seed_user['email'],
                        password=passwords[seed_user['email']],
                        **user_data,
                    )
                else:
                    User.objects.create_user(
                        email=seed_user['email'],
                        password=passwords[seed_user['email']],
                        status=User.Status.ACTIVE,
                        is_active=True,
                        **user_data,
                    )
                self.stdout.write(f"Created {seed_user['role']} {seed_user['email']}")

            for seed_user in users_to_reset:
                user = users_by_email[seed_user['email']]
                user.set_password(passwords[seed_user['email']])
                user.save(update_fields=['password'])
                self.stdout.write(f"Updated password for {seed_user['email']}")

        self.stdout.write(self.style.SUCCESS('Seed users created successfully.'))
