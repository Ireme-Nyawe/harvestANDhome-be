from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.management.commands.reset_and_seed_users import Command


class ResetAndSeedUsersCommandTests(SimpleTestCase):
    @mock.patch.dict('os.environ', {'SEED_ADMIN_PASSWORD': ''})
    @mock.patch(
        'accounts.management.commands.reset_and_seed_users.call_command'
    )
    def test_missing_password_does_not_flush_database(self, call_command):
        with self.assertRaises(CommandError):
            Command().handle()

        call_command.assert_not_called()


class PasswordManagementTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()
        self.admin = self.create_user('admin@example.com', self.user_model.Role.ADMIN)
        self.seller = self.create_user('seller@example.com', self.user_model.Role.SELLER)
        self.other_seller = self.create_user(
            'other-seller@example.com',
            self.user_model.Role.SELLER,
        )
        self.buyer = self.create_user('buyer@example.com', self.user_model.Role.BUYER)
        self.deliverer = self.create_user(
            'deliverer@example.com',
            self.user_model.Role.DELIVERER,
            seller=self.seller,
        )
        self.other_deliverer = self.create_user(
            'other-deliverer@example.com',
            self.user_model.Role.DELIVERER,
            seller=self.other_seller,
        )
        self.client = APIClient()
        self.new_password = 'FarmMarket!Password947'

    def create_user(self, email, role, **extra_fields):
        return self.user_model.objects.create_user(
            email=email,
            password='Original!Password947',
            first_name='Test',
            last_name='User',
            phone='123456',
            role=role,
            status=self.user_model.Status.ACTIVE,
            **extra_fields,
        )

    def password_pair(self):
        return {
            'new_password': self.new_password,
            'confirm_new_password': self.new_password,
        }

    def test_user_changes_own_password_after_current_password_check(self):
        self.client.force_authenticate(self.deliverer)

        response = self.client.post(
            reverse('account-change-my-password'),
            {
                **self.password_pair(),
                'current_password': 'Original!Password947',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 204, response.data)
        self.deliverer.refresh_from_db()
        self.assertTrue(self.deliverer.check_password(self.new_password))

        response = self.client.post(
            reverse('account-change-my-password'),
            {
                **self.password_pair(),
                'current_password': 'incorrect',
            },
            format='json',
        )
        self.assertEqual(response.status_code, 400)

    def test_seller_can_reset_only_their_own_deliverers_password(self):
        self.client.force_authenticate(self.seller)

        response = self.client.post(
            reverse(
                'account-seller-reset-deliverer-password',
                kwargs={'user_id': self.deliverer.pk},
            ),
            self.password_pair(),
            format='json',
        )

        self.assertEqual(response.status_code, 204, response.data)
        self.deliverer.refresh_from_db()
        self.assertTrue(self.deliverer.check_password(self.new_password))

        response = self.client.post(
            reverse(
                'account-seller-reset-deliverer-password',
                kwargs={'user_id': self.other_deliverer.pk},
            ),
            self.password_pair(),
            format='json',
        )
        self.assertEqual(response.status_code, 404)

    def test_admin_can_reset_seller_or_buyer_but_not_deliverer_password(self):
        self.client.force_authenticate(self.admin)

        for user in (self.seller, self.buyer):
            with self.subTest(role=user.role):
                response = self.client.post(
                    reverse(
                        'account-admin-reset-user-password',
                        kwargs={'user_id': user.pk},
                    ),
                    self.password_pair(),
                    format='json',
                )
                self.assertEqual(response.status_code, 204, response.data)
                user.refresh_from_db()
                self.assertTrue(user.check_password(self.new_password))

        response = self.client.post(
            reverse(
                'account-admin-reset-user-password',
                kwargs={'user_id': self.deliverer.pk},
            ),
            self.password_pair(),
            format='json',
        )
        self.assertEqual(response.status_code, 404)

    def test_password_reset_requires_matching_passwords_and_authenticated_role(self):
        self.client.force_authenticate(self.seller)
        response = self.client.post(
            reverse(
                'account-seller-reset-deliverer-password',
                kwargs={'user_id': self.deliverer.pk},
            ),
            {
                'new_password': self.new_password,
                'confirm_new_password': 'Different!Password947',
            },
            format='json',
        )
        self.assertEqual(response.status_code, 400)

        self.client.force_authenticate(self.buyer)
        response = self.client.post(
            reverse(
                'account-seller-reset-deliverer-password',
                kwargs={'user_id': self.deliverer.pk},
            ),
            self.password_pair(),
            format='json',
        )
        self.assertEqual(response.status_code, 403)
