from __future__ import annotations

import logging
from pathlib import Path

from backend.config import settings

logger = logging.getLogger(__name__)


def cos_is_configured() -> bool:
    return all(
        [
            settings.COS_SECRET_ID.strip(),
            settings.COS_SECRET_KEY.strip(),
            settings.COS_REGION.strip(),
            settings.COS_BUCKET.strip(),
        ]
    )


def _build_cos_public_base_url() -> str:
    custom_base = settings.COS_PUBLIC_BASE_URL.strip().rstrip("/")
    if custom_base:
        return custom_base
    scheme = settings.COS_SCHEME.strip() or "https"
    bucket = settings.COS_BUCKET.strip()
    region = settings.COS_REGION.strip()
    return f"{scheme}://{bucket}.cos.{region}.myqcloud.com"


def build_cos_object_url(object_key: str) -> str:
    return f"{_build_cos_public_base_url()}/{object_key.lstrip('/')}"


def upload_bytes_to_cos(*, payload: bytes, object_key: str, content_type: str) -> str:
    if not cos_is_configured():
        return ""

    try:
        from qcloud_cos import CosConfig, CosS3Client
    except ImportError as exc:
        raise RuntimeError(
            "COS is configured but the Python SDK is missing. Install `cos-python-sdk-v5` first."
        ) from exc

    scheme = settings.COS_SCHEME.strip() or "https"
    config = CosConfig(
        Region=settings.COS_REGION.strip(),
        SecretId=settings.COS_SECRET_ID.strip(),
        SecretKey=settings.COS_SECRET_KEY.strip(),
        Token=settings.COS_TOKEN.strip() or None,
        Scheme=scheme,
    )
    client = CosS3Client(config)
    logger.info("Uploading product image to COS: bucket=%s key=%s", settings.COS_BUCKET, object_key)
    client.put_object(
        Bucket=settings.COS_BUCKET.strip(),
        Body=payload,
        Key=object_key,
        ContentType=content_type,
    )
    return build_cos_object_url(object_key)


def build_product_image_object_key(*, output_dir: Path, filename: str) -> str:
    prefix = settings.COS_UPLOAD_PREFIX.strip().strip("/")
    run_segment = output_dir.name.strip()
    if prefix:
        return f"{prefix}/{run_segment}/uploads/{filename}"
    return f"{run_segment}/uploads/{filename}"
