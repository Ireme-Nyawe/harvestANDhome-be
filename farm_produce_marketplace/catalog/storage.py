import mimetypes
import uuid
from urllib.parse import unquote, urlsplit

from django.conf import settings
import httpx
from storage3.exceptions import StorageApiError, StorageException
from supabase import create_client


def upload_product_image(product, uploaded_file):
    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
        raise ValueError(
            'SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured.'
        )
    if settings.SUPABASE_SERVICE_ROLE_KEY.startswith('sb_publishable_'):
        raise ValueError(
            'Image uploads require a server-side Supabase secret or service-role key. '
            'SUPABASE_SERVICE_ROLE_KEY is currently a publishable key.'
        )
    if not settings.SUPABASE_STORAGE_BUCKET:
        raise ValueError(
            'SUPABASE_STORAGE_BUCKET must name an existing Supabase Storage bucket.'
        )

    content_type = (
        getattr(uploaded_file, 'content_type', None)
        or mimetypes.guess_type(uploaded_file.name)[0]
        or 'application/octet-stream'
    )
    extension = uploaded_file.name.rsplit('.', 1)[-1].lower()
    path = f'products/{product.id}/{uuid.uuid4()}.{extension}'
    try:
        client = create_client(
            settings.SUPABASE_URL,
            settings.SUPABASE_SERVICE_ROLE_KEY,
        )
        client.storage.from_(settings.SUPABASE_STORAGE_BUCKET).upload(
            path,
            uploaded_file.read(),
            file_options={'content-type': content_type},
        )
    except StorageApiError as exc:
        if str(exc.status) == '404':
            raise ValueError(
                f"Supabase Storage could not find or access the bucket "
                f"'{settings.SUPABASE_STORAGE_BUCKET}'. Confirm that it exists "
                'and that the configured server key has access.'
            ) from exc
        if str(exc.status) in ('401', '403'):
            raise ValueError(
                'Supabase Storage rejected the configured key. Set '
                'SUPABASE_SERVICE_ROLE_KEY to a server-side Supabase secret or '
                'service-role key with Storage access.'
            ) from exc
        raise ValueError(
            f'Supabase Storage rejected the image upload: {exc.message}'
        ) from exc
    except (StorageException, httpx.HTTPError) as exc:
        raise ValueError(
            'Could not upload the image to Supabase Storage. Verify the '
            'backend Supabase URL, server key, and Storage configuration.'
        ) from exc
    public_url = (
        f'{settings.SUPABASE_URL.rstrip("/")}/storage/v1/object/public/'
        f'{settings.SUPABASE_STORAGE_BUCKET}/{path}'
    )
    return public_url


def delete_product_image(product, image_url):
    storage_url = settings.SUPABASE_URL
    bucket = settings.SUPABASE_STORAGE_BUCKET
    if not storage_url or not bucket:
        if urlsplit(image_url).path.startswith('/storage/v1/object/public/'):
            raise ValueError(
                'SUPABASE_URL and SUPABASE_STORAGE_BUCKET must be configured to delete this image.'
            )
        return

    image = urlsplit(image_url)
    storage = urlsplit(storage_url)
    object_prefix = f'/storage/v1/object/public/{bucket}/'
    if image.netloc != storage.netloc or not image.path.startswith(object_prefix):
        return

    path = unquote(image.path[len(object_prefix):])
    if not path.startswith(f'products/{product.pk}/'):
        return

    if not settings.SUPABASE_SERVICE_ROLE_KEY:
        raise ValueError(
            'SUPABASE_SERVICE_ROLE_KEY must be configured to delete this image.'
        )

    try:
        client = create_client(
            settings.SUPABASE_URL,
            settings.SUPABASE_SERVICE_ROLE_KEY,
        )
        client.storage.from_(bucket).remove([path])
    except (StorageException, httpx.HTTPError) as exc:
        raise ValueError(
            'Unable to delete the image from storage. Please try again.'
        ) from exc

