from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from rest_framework.test import APIClient, APIRequestFactory, force_authenticate
from drf_spectacular.generators import SchemaGenerator

from catalog.models import Category, Product
from delivery.models import Delivery
from .models import Cart, Order
from .serializers import AssignOrderSerializer, CheckoutSerializer
from .views import OrderViewSet


class CheckoutSerializerTests(SimpleTestCase):
    def test_checkout_requires_valid_product_and_positive_quantity(self):
        valid_payload = {
            'seller': '11111111-1111-4111-8111-111111111111',
            'address': 'Farm Road',
            'items': [{
                'product': '22222222-2222-4222-8222-222222222222',
                'quantity': 2,
            }],
        }
        serializer = CheckoutSerializer(data=valid_payload)
        self.assertTrue(serializer.is_valid(), serializer.errors)

        for item in (
            {'product': 'not-a-uuid', 'quantity': 1},
            {'product': valid_payload['items'][0]['product'], 'quantity': 0},
            {'product': valid_payload['items'][0]['product']},
        ):
            with self.subTest(item=item):
                payload = {**valid_payload, 'items': [item]}
                serializer = CheckoutSerializer(data=payload)
                self.assertFalse(serializer.is_valid())

    def test_assignment_requires_a_valid_deliverer_uuid(self):
        serializer = AssignOrderSerializer(data={'deliverer': 'invalid'})

        self.assertFalse(serializer.is_valid())


class OrderEndpointTests(SimpleTestCase):
    def test_checkout_is_available_to_sellers_and_deliverers(self):
        for role in ('SELLER', 'DELIVERER'):
            with self.subTest(role=role):
                request = APIRequestFactory().post(
                    reverse('order-checkout'),
                    {},
                    format='json',
                )
                force_authenticate(
                    request,
                    user=SimpleNamespace(is_authenticated=True, role=role),
                )

                response = OrderViewSet.as_view({'post': 'checkout'})(request)

                self.assertEqual(response.status_code, 400)

    def test_generic_order_create_is_disabled(self):
        request = APIRequestFactory().post(
            reverse('order-list'),
            {'address': 'Farm Road', 'phone': '123'},
            format='json',
        )
        force_authenticate(
            request,
            user=SimpleNamespace(is_authenticated=True),
        )

        response = OrderViewSet.as_view({'post': 'create'})(request)

        self.assertEqual(response.status_code, 405)

    def test_generated_schema_documents_action_request_contracts(self):
        schema = SchemaGenerator().get_schema(request=None, public=True)
        paths = schema['paths']

        def schema_properties(path, method='post', media_type='application/json'):
            request_body = paths[path][method]['requestBody']
            body_schema = request_body['content'][media_type]['schema']
            if '$ref' in body_schema:
                component_name = body_schema['$ref'].rsplit('/', 1)[-1]
                body_schema = schema['components']['schemas'][component_name]
            return body_schema['properties']

        checkout = schema_properties('/api/commerce/orders/checkout/')
        checkout_item_schema = checkout['items']['items']
        if '$ref' in checkout_item_schema:
            component_name = checkout_item_schema['$ref'].rsplit('/', 1)[-1]
            checkout_item_schema = schema['components']['schemas'][component_name]
        self.assertEqual(
            set(checkout_item_schema['properties']),
            {'product', 'quantity'},
        )
        self.assertEqual(
            set(schema_properties('/api/commerce/orders/{id}/assign/')),
            {'deliverer'},
        )
        self.assertNotIn(
            'requestBody',
            paths['/api/commerce/orders/{id}/accept/']['post'],
        )
        self.assertNotIn(
            'post',
            paths['/api/commerce/orders/'],
        )
        self.assertEqual(
            set(schema_properties(
                '/api/catalog/products/{id}/upload_image/',
                media_type='multipart/form-data',
            )),
            {'image'},
        )
        self.assertEqual(
            set(schema_properties('/api/catalog/products/{id}/remove_image/')),
            {'index', 'url'},
        )


class OrderWorkflowTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.store_seller = self.create_user(
            user_model,
            'store@example.com',
            user_model.Role.SELLER,
            '111',
        )
        self.buyer = self.create_user(
            user_model,
            'buyer@example.com',
            user_model.Role.BUYER,
            '222',
        )
        self.seller_user = self.create_user(
            user_model,
            'seller-user@example.com',
            user_model.Role.SELLER,
            '333',
        )
        self.deliverer_user = self.create_user(
            user_model,
            'deliverer-user@example.com',
            user_model.Role.DELIVERER,
            '444',
        )
        self.deliverer = self.create_user(
            user_model,
            'delivery@example.com',
            user_model.Role.DELIVERER,
            '555',
            seller=self.store_seller,
        )
        self.category = Category.objects.create(name='Produce')
        self.product = Product.objects.create(
            seller=self.store_seller,
            category=self.category,
            name='Apples',
            price='2.50',
            stock=10,
        )
        self.client = APIClient()

    @staticmethod
    def create_user(user_model, email, role, phone, **extra_fields):
        return user_model.objects.create_user(
            email=email,
            password='test-password',
            first_name='Test',
            last_name='User',
            phone=phone,
            role=role,
            status=user_model.Status.ACTIVE,
            **extra_fields,
        )

    def checkout_data(self, product=None, **overrides):
        return {
            'seller': str(self.store_seller.pk),
            'address': 'Farm Road',
            'phone': 'unregistered-phone',
            'items': [{
                'product': str((product or self.product).pk),
                'quantity': 2,
            }],
            **overrides,
        }

    def test_buyer_seller_and_deliverer_checkout_use_registered_phone(self):
        for user in (self.buyer, self.seller_user, self.deliverer_user):
            with self.subTest(role=user.role):
                self.client.force_authenticate(user)
                response = self.client.post(
                    reverse('order-checkout'),
                    self.checkout_data(),
                    format='json',
                )

                self.assertEqual(response.status_code, 201, response.data)
                order = Order.objects.get(pk=response.data['id'])
                self.assertEqual(order.buyer, user)
                self.assertEqual(order.phone, user.phone)

    def test_checkout_rejects_products_from_another_seller(self):
        other_seller = self.create_user(
            get_user_model(),
            'other-store@example.com',
            get_user_model().Role.SELLER,
            '666',
        )
        other_product = Product.objects.create(
            seller=other_seller,
            category=self.category,
            name='Oranges',
            price='3.00',
        )
        self.client.force_authenticate(self.buyer)

        response = self.client.post(
            reverse('order-checkout'),
            self.checkout_data(product=other_product),
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data['detail'],
            'A product does not belong to this seller.',
        )
        self.assertFalse(Order.objects.exists())

    def test_sellers_and_deliverers_can_list_their_own_purchases(self):
        seller_purchase = self.create_order(
            buyer=self.seller_user,
            seller=self.store_seller,
        )
        seller_sale = self.create_order(
            buyer=self.buyer,
            seller=self.seller_user,
        )
        deliverer_purchase = self.create_order(
            buyer=self.deliverer_user,
            seller=self.store_seller,
        )
        assigned_order = self.create_order(
            buyer=self.buyer,
            seller=self.store_seller,
        )
        Delivery.objects.create(
            order=assigned_order,
            deliverer=self.deliverer_user,
        )

        self.client.force_authenticate(self.seller_user)
        seller_response = self.client.get(reverse('order-list'))
        self.assertEqual(seller_response.status_code, 200)
        self.assertEqual(
            {item['id'] for item in seller_response.data['results']},
            {str(seller_purchase.pk), str(seller_sale.pk)},
        )

        self.client.force_authenticate(self.deliverer_user)
        deliverer_response = self.client.get(reverse('order-list'))
        self.assertEqual(deliverer_response.status_code, 200)
        self.assertEqual(
            {item['id'] for item in deliverer_response.data['results']},
            {str(deliverer_purchase.pk), str(assigned_order.pk)},
        )

    def test_assignment_deducts_stock_and_rejection_restocks_it(self):
        order = self.create_order(
            buyer=self.buyer,
            seller=self.store_seller,
            status=Order.Status.ACCEPTED,
        )
        Cart.objects.create(
            order=order,
            product=self.product,
            quantity=2,
            unit_price=self.product.price,
            subtotal='5.00',
        )
        self.client.force_authenticate(self.store_seller)

        response = self.client.post(
            reverse('order-assign', kwargs={'pk': order.pk}),
            {'deliverer': str(self.deliverer.pk)},
            format='json',
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 8)

        delivery = Delivery.objects.get(order=order)
        response = self.client.post(
            reverse('order-assign', kwargs={'pk': order.pk}),
            {'deliverer': str(self.deliverer.pk)},
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 8)
        self.assertEqual(Delivery.objects.filter(order=order).count(), 1)

        self.client.force_authenticate(self.deliverer)
        response = self.client.post(
            reverse('delivery-reject', kwargs={'pk': delivery.pk}),
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 10)

    def test_buyer_can_confirm_receipt_only_after_delivery_is_delivered(self):
        order = self.create_order(
            buyer=self.buyer,
            seller=self.store_seller,
            status=Order.Status.ASSIGNED,
        )
        delivery = Delivery.objects.create(
            order=order,
            deliverer=self.deliverer,
        )
        self.client.force_authenticate(self.buyer)

        response = self.client.post(
            reverse('order-confirm-receipt', kwargs={'pk': order.pk}),
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data['detail'],
            'Order delivery has not been marked as delivered.',
        )
        order.refresh_from_db()
        self.assertFalse(order.buyer_confirmed)

        self.client.force_authenticate(self.deliverer)
        response = self.client.post(
            reverse('delivery-delivered', kwargs={'pk': delivery.pk}),
        )
        self.assertEqual(response.status_code, 200, response.data)

        self.client.force_authenticate(self.buyer)
        response = self.client.post(
            reverse('order-confirm-receipt', kwargs={'pk': order.pk}),
        )

        self.assertEqual(response.status_code, 200, response.data)
        order.refresh_from_db()
        self.assertTrue(order.buyer_confirmed)
        self.assertEqual(order.status, Order.Status.COMPLETED)

    def create_order(self, buyer, seller, status=Order.Status.PENDING):
        return Order.objects.create(
            buyer=buyer,
            seller=seller,
            address='Farm Road',
            phone=buyer.phone,
            status=status,
        )
