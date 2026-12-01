# Harvest and Home — Farm Produce Marketplace

Harvest and Home is an academic project developed for an assignment to build a
farm produce marketplace. This repository contains its Django REST Framework
backend. It supports role-based accounts, produce listings, order checkout,
seller-managed delivery assignment, and delivery status tracking. The API is
designed to be consumed by the [integrated frontend repository](https://github.com/Ireme-Nyawe/harvestANDhome-fe).

The project name, Harvest and Home, reflects the team's chosen identity for the
assigned farm produce marketplace.

## Architecture

The codebase is organized as a Django project with four domain apps:

| App | Responsibility |
| --- | --- |
| `accounts` | Custom email-based user model, registration, JWT login, account management, seller approval, and deliverer management. |
| `catalog` | Categories, products, harvest records, and product image upload/removal. |
| `commerce` | Checkout, orders, order items, seller order actions, and sales summaries. |
| `delivery` | Deliverer-only delivery views and delivery status transitions. |

The Django project configuration and root URL routes live in
`farm_produce_marketplace/farm_produce_marketplace/`. Requests under `/api/` are
routed to the domain apps. `drf-spectacular` generates the OpenAPI schema and
Swagger UI.

### Main domain relationships

- Users have one of four roles: `ADMIN`, `SELLER`, `BUYER`, or `DELIVERER`.
- A deliverer is associated with the seller who manages them.
- Sellers own products; each product belongs to a category.
- Harvest records add quantity to a product's stock.
- A checkout creates an order and snapshots each product's unit price into its
  order item.
- A seller assigns an accepted order to one of their deliverers. Stock is
  deducted at assignment and restored if delivery is rejected.
- An order is completed after both the buyer confirms receipt and the deliverer
  marks it delivered.

### Data and integrations

- **Database:** PostgreSQL, configured through `DATABASE_URL`. The supplied
  example uses Supabase PostgreSQL. Database connections are configured to
  require SSL.
- **Product images:** Supabase Storage. Create the configured bucket before
  using image upload endpoints. The API stores public image URLs on products.
- **Authentication:** JWT access and refresh tokens using
  `djangorestframework-simplejwt`.
- **Email:** Django's console email backend by default; SMTP can be configured
  through environment variables for seller approvals and deliverer invitations.
- **Static files:** WhiteNoise is installed for serving static assets in
  deployments.

## Requirements

- Python 3.14 (the version declared in `Pipfile`)
- Pipenv
- A PostgreSQL database
- A Supabase project and Storage bucket if product image upload is needed

## Setup

Run these commands from the repository root.

1. Install dependencies:

   ```powershell
   pipenv install
   ```

2. Create your local environment file:

   ```powershell
   Copy-Item .env.example .env
   ```

3. Edit `.env` and set at least:

   - `SECRET_KEY`: a long, random Django secret.
   - `DATABASE_URL`: PostgreSQL connection URL. Use your own database
     credentials; do not commit them.
   - `DEBUG` and `ALLOWED_HOSTS`: set appropriately for your environment.
   - `CORS_ALLOWED_ORIGINS`: include the frontend's origin.
   - `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and
     `SUPABASE_STORAGE_BUCKET` if using image uploads.
   - SMTP settings if email should be sent instead of printed to the console.

   Use a server-side Supabase secret/service-role key for backend storage
   operations. Never expose it in the frontend or commit it to source control.

4. Apply migrations:

   ```powershell
   pipenv run python farm_produce_marketplace\manage.py migrate
   ```

5. Create an administrator account:

   ```powershell
   pipenv run python farm_produce_marketplace\manage.py createsuperuser
   ```

6. Start the development server:

   ```powershell
   pipenv run python farm_produce_marketplace\manage.py runserver
   ```

The API will be available at `http://127.0.0.1:8000/`. Django admin is at
`/admin/`, Swagger UI at `/api/docs/`, and the OpenAPI schema at `/api/schema/`.

### Optional demo users

The `seed_users` management command creates one administrator, three buyers,
and two sellers. Set strong values for the `SEED_*_PASSWORD` variables listed
in `.env.example` before running:

```powershell
pipenv run python farm_produce_marketplace\manage.py seed_users
```

The command validates passwords and does not overwrite existing passwords
unless `--reset-existing-passwords` is explicitly supplied. Do not use demo
accounts or credentials in production.

To delete all database records and recreate only the demo users, run:

```powershell
cd farm_produce_marketplace
python manage.py reset_and_seed_users
```

The command validates all six seed passwords before clearing anything, then
prompts you to confirm the database flush. It preserves the database schema and
migration history. Do not run it against a production database.

## API usage

All API routes are prefixed with `/api/`. Unless an endpoint is public, send the
JWT access token in the request header:

```http
Authorization: Bearer <access-token>
```

### Authentication and account management

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `POST` | `/api/auth/register/` | Register a buyer or seller. New sellers require administrator approval. |
| `POST` | `/api/auth/login/` | Obtain an access and refresh token using email and password. |
| `POST` | `/api/auth/refresh/` | Obtain a new access token using a refresh token. |
| `GET`, `PATCH` | `/api/auth/me/` | View or update the authenticated user's profile. |
| `POST` | `/api/auth/me/password/` | Change the authenticated user's password. |
| `GET` | `/api/auth/admin/users/` | Admin: list buyers, sellers, and their deliverers. |
| `GET` | `/api/auth/admin/sellers/pending/` | Admin: list sellers awaiting approval. |
| `POST` | `/api/auth/admin/sellers/{user_id}/approve/` | Admin: approve a seller. |
| `POST` | `/api/auth/admin/sellers/{user_id}/status/` | Admin: toggle a seller's active status. |
| `GET`, `POST` | `/api/auth/deliverers/` | Seller: list or create their deliverers. |

Example registration request:

```json
{
  "first_name": "Amina",
  "last_name": "Example",
  "phone": "+250700000000",
  "email": "amina@example.com",
  "password": "choose-a-strong-password",
  "role": "BUYER"
}
```

### Catalog

| Endpoint | Purpose |
| --- | --- |
| `/api/catalog/categories/` | Browse categories publicly; administrators can create, update, and delete them. |
| `/api/catalog/products/` | Browse active sellers' products publicly; sellers manage their own products. |
| `/api/catalog/products/{id}/upload_image/` | Upload a product image as multipart form data using the `image` field. |
| `/api/catalog/products/{id}/remove_image/` | Remove an image by its `index` or `url`. |
| `/api/catalog/harvests/` | Seller: list or record harvests for their products. A harvest increases product stock. |

Product and category endpoints support the configured filtering/search/order
features. Product filters include `category` and `seller`; searchable fields
include product name and description. Results are paginated (20 per page by
default).

### Orders and delivery

| Endpoint | Purpose |
| --- | --- |
| `/api/commerce/orders/checkout/` | Create an order for products from one active seller. |
| `/api/commerce/orders/` | List orders visible to the authenticated role. |
| `/api/commerce/orders/{id}/accept/` | Seller: accept a pending order. |
| `/api/commerce/orders/{id}/reject/` | Seller: reject a pending order. |
| `/api/commerce/orders/{id}/assign/` | Seller: assign an accepted order to one of their deliverers. |
| `/api/commerce/orders/{id}/confirm_receipt/` | Buyer: confirm receipt after delivery is marked delivered. |
| `/api/commerce/orders/sales_summary/` | Seller: view completed order and sales totals. |
| `/api/delivery/deliveries/` | Deliverer: list their assigned deliveries. |
| `/api/delivery/deliveries/{id}/on_way/` | Deliverer: mark an assigned delivery as on its way. |
| `/api/delivery/deliveries/{id}/delivered/` | Deliverer: mark a delivery as delivered. |
| `/api/delivery/deliveries/{id}/reject/` | Deliverer: reject a delivery; the order is rejected and stock restored. |

Example checkout request:

```json
{
  "seller": "<seller-uuid>",
  "address": "123 Market Road",
  "items": [
    {
      "product": "<product-uuid>",
      "quantity": 2
    }
  ]
}
```

Checkout accepts products belonging to the selected seller. Prices are read
from the current product records; clients should not submit prices or totals.

## Tests

Run the backend Django test suite from the repository root:

```powershell
pipenv run python farm_produce_marketplace\manage.py test
```

The tests cover account password management, catalog permissions and image
storage behavior, and order checkout and delivery workflows. For full
frontend-integrated tests and usage, see the
[Harvest and Home frontend repository](https://github.com/Ireme-Nyawe/harvestANDhome-fe).

## Author

By: [Jean Pierre AKIMANA(InOnO)]
