from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient
from storage3.exceptions import StorageApiError

from .storage import delete_product_image, upload_product_image
from .models import Category, Product


class ProductImageOwnershipTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(
            email='owner@example.com',
            password='test-password',
            first_name='Owner',
            last_name='Seller',
            phone='111',
            role=user_model.Role.SELLER,
            status=user_model.Status.ACTIVE,
        )
        self.other_seller = user_model.objects.create_user(
            email='other@example.com',
            password='test-password',
            first_name='Other',
            last_name='Seller',
            phone='222',
            role=user_model.Role.SELLER,
            status=user_model.Status.ACTIVE,
        )
        category = Category.objects.create(name='Produce')
        self.product = Product.objects.create(
            seller=self.owner,
            category=category,
            name='Apples',
            price='2.50',
            images=['https://images.example.com/apples.jpg'],
        )
        self.client = APIClient()
        self.client.force_authenticate(self.other_seller)

    def test_seller_cannot_remove_another_sellers_image(self):
        response = self.client.post(
            reverse(
                'product-remove-image',
                kwargs={'pk': self.product.pk},
            ),
            {'url': self.product.images[0]},
            format='json',
        )

        self.assertEqual(response.status_code, 404)
        self.product.refresh_from_db()
        self.assertEqual(
            self.product.images,
            ['https://images.example.com/apples.jpg'],
        )

    def test_seller_cannot_upload_to_another_sellers_product(self):
        response = self.client.post(
            reverse(
                'product-upload-image',
                kwargs={'pk': self.product.pk},
            ),
            {},
            format='multipart',
        )

        self.assertEqual(response.status_code, 404)


class ProductManagementTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.owner = user_model.objects.create_user(
            email='owner@example.com',
            password='test-password',
            first_name='Owner',
            last_name='Seller',
            phone='111',
            role=user_model.Role.SELLER,
            status=user_model.Status.ACTIVE,
        )
        self.other_seller = user_model.objects.create_user(
            email='other@example.com',
            password='test-password',
            first_name='Other',
            last_name='Seller',
            phone='222',
            role=user_model.Role.SELLER,
            status=user_model.Status.ACTIVE,
        )
        self.inactive_seller = user_model.objects.create_user(
            email='inactive@example.com',
            password='test-password',
            first_name='Inactive',
            last_name='Seller',
            phone='333',
            role=user_model.Role.SELLER,
            status=user_model.Status.INACTIVE,
        )
        self.admin = user_model.objects.create_user(
            email='admin@example.com',
            password='test-password',
            first_name='Admin',
            last_name='User',
            phone='444',
            role=user_model.Role.ADMIN,
            is_staff=True,
        )
        self.category = Category.objects.create(name='Produce')
        self.product = Product.objects.create(
            seller=self.owner,
            category=self.category,
            name='Apples',
            price='2.50',
        )
        self.client = APIClient()

    def product_data(self, **overrides):
        return {
            'category': str(self.category.pk),
            'name': 'Pears',
            'description': 'Fresh pears',
            'price': '3.50',
            'stock': 5,
            **overrides,
        }

    def test_seller_creates_and_manages_only_their_own_products(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            reverse('product-list'),
            self.product_data(seller=str(self.other_seller.pk)),
            format='json',
        )

        self.assertEqual(response.status_code, 201, response.data)
        created_product = Product.objects.get(pk=response.data['id'])
        self.assertEqual(created_product.seller, self.owner)

        response = self.client.patch(
            reverse('product-detail', kwargs={'pk': self.product.pk}),
            {'name': 'Updated apples'},
            format='json',
        )
        self.assertEqual(response.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, 'Updated apples')

        self.client.force_authenticate(self.other_seller)
        response = self.client.patch(
            reverse('product-detail', kwargs={'pk': self.product.pk}),
            {'name': 'Unauthorized update'},
            format='json',
        )
        self.assertEqual(response.status_code, 404)

        self.client.force_authenticate(self.owner)
        response = self.client.delete(
            reverse('product-detail', kwargs={'pk': created_product.pk}),
        )
        self.assertEqual(response.status_code, 204)

    def test_admin_can_assign_active_seller_and_manage_products(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            reverse('product-list'),
            self.product_data(),
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('seller', response.data)

        response = self.client.post(
            reverse('product-list'),
            self.product_data(seller=str(self.other_seller.pk)),
            format='json',
        )

        self.assertEqual(response.status_code, 201, response.data)
        product = Product.objects.get(pk=response.data['id'])
        self.assertEqual(product.seller, self.other_seller)

        response = self.client.patch(
            reverse('product-detail', kwargs={'pk': product.pk}),
            {'seller': str(self.owner.pk)},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.data)
        product.refresh_from_db()
        self.assertEqual(product.seller, self.owner)

        response = self.client.post(
            reverse('product-list'),
            self.product_data(seller=str(self.inactive_seller.pk)),
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('active seller', str(response.data).lower())

        response = self.client.delete(
            reverse('product-detail', kwargs={'pk': product.pk}),
        )
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Product.objects.filter(pk=product.pk).exists())

    def test_product_reads_remain_public(self):
        response = self.client.get(reverse('product-list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)
        product = response.data['results'][0]
        self.assertEqual(product['seller_name'], 'Owner Seller')
        self.assertEqual(product['category_name'], 'Produce')

        response = self.client.get(
            reverse('product-detail', kwargs={'pk': self.product.pk}),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['seller_name'], 'Owner Seller')
        self.assertEqual(response.data['category_name'], 'Produce')

    @override_settings(
        SUPABASE_URL='https://storage.example.com',
        SUPABASE_SERVICE_ROLE_KEY='sb_publishable_test',
        SUPABASE_STORAGE_BUCKET='product-images',
    )
    def test_upload_rejects_publishable_key_with_actionable_message(self):
        uploaded_file = SimpleUploadedFile(
            'produce.jpg',
            b'image-content',
            content_type='image/jpeg',
        )

        with self.assertRaisesRegex(
            ValueError,
            'server-side Supabase secret or service-role key',
        ):
            upload_product_image(self.product, uploaded_file)

    @patch('catalog.storage.create_client')
    @override_settings(
        SUPABASE_URL='https://storage.example.com',
        SUPABASE_SERVICE_ROLE_KEY='server-secret',
        SUPABASE_STORAGE_BUCKET='product-images',
    )
    def test_upload_translates_missing_bucket_error(
        self,
        create_client,
    ):
        create_client.return_value.storage.from_.return_value.upload.side_effect = (
            StorageApiError('Bucket not found', 'NoSuchBucket', 404)
        )
        uploaded_file = SimpleUploadedFile(
            'produce.jpg',
            b'image-content',
            content_type='image/jpeg',
        )

        with self.assertRaisesRegex(
            ValueError,
            "could not find or access the bucket 'product-images'",
        ):
            upload_product_image(self.product, uploaded_file)

    @patch(
        'catalog.views.upload_product_image',
        side_effect=ValueError('Supabase Storage bucket is not configured.'),
    )
    def test_upload_endpoint_returns_actionable_json_error(
        self,
        _upload_image,
    ):
        self.client.force_authenticate(self.owner)
        uploaded_file = SimpleUploadedFile(
            'produce.jpg',
            b'image-content',
            content_type='image/jpeg',
        )

        response = self.client.post(
            reverse(
                'product-upload-image',
                kwargs={'pk': self.product.pk},
            ),
            {'image': uploaded_file},
            format='multipart',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data['detail'],
            'Supabase Storage bucket is not configured.',
        )

    @patch('catalog.views.delete_product_image')
    def test_seller_can_remove_image_by_index(self, delete_image):
        image_urls = [
            'https://images.example.com/one.jpg',
            'https://images.example.com/two.jpg',
        ]
        self.product.images = image_urls
        self.product.save(update_fields=['images'])
        self.client.force_authenticate(self.owner)

        response = self.client.post(
            reverse('product-remove-image', kwargs={'pk': self.product.pk}),
            {'index': 1},
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.product.refresh_from_db()
        self.assertEqual(self.product.images, [image_urls[0]])
        delete_image.assert_called_once_with(self.product, image_urls[1])

    @patch(
        'catalog.views.delete_product_image',
        side_effect=ValueError('Storage deletion failed.'),
    )
    def test_storage_failure_preserves_product_image_reference(self, _delete_image):
        image_url = 'https://images.example.com/one.jpg'
        self.product.images = [image_url]
        self.product.save(update_fields=['images'])
        self.client.force_authenticate(self.owner)

        response = self.client.post(
            reverse('product-remove-image', kwargs={'pk': self.product.pk}),
            {'index': 0},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.product.refresh_from_db()
        self.assertEqual(self.product.images, [image_url])

    @patch('catalog.storage.create_client')
    @override_settings(
        SUPABASE_URL='https://storage.example.com',
        SUPABASE_SERVICE_ROLE_KEY='service-key',
        SUPABASE_STORAGE_BUCKET='product-images',
    )
    def test_supabase_image_deletion_uses_its_product_object_path(
        self,
        create_client,
    ):
        delete_product_image(
            self.product,
            'https://storage.example.com/storage/v1/object/public/'
            f'product-images/products/{self.product.pk}/image%20one.jpg',
        )

        create_client.assert_called_once_with(
            'https://storage.example.com',
            'service-key',
        )
        create_client.return_value.storage.from_.assert_called_once_with(
            'product-images',
        )
        create_client.return_value.storage.from_.return_value.remove.assert_called_once_with(
            [f'products/{self.product.pk}/image one.jpg'],
        )
