"""Carousel Forge — R2 Storage. Upload slide images to Cloudflare R2."""
import os
import boto3
from pathlib import Path
from datetime import timedelta


def _get_r2_client():
    """Get R2 S3-compatible client, reading env from ~/.hermes/.env."""
    env_path = Path.home() / ".hermes" / ".env"
    env = {}
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()

    endpoint = env.get("R2_ENDPOINT", "")
    # Strip bucket suffix if present (boto3 wants base endpoint)
    if "/sosmed" in endpoint:
        endpoint = endpoint.split("/sosmed")[0]

    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=env.get("R2_ACCESS_KEY_ID"),
        aws_secret_access_key=env.get("R2_SECRET_ACCESS_KEY"),
        region_name="auto",
    ), env


def upload_image(image_bytes: bytes, job_id: int, slide_n: int, ext: str = "jpg") -> str:
    """Upload image to R2 under carousel-forge/ subfolder.

    Returns: the R2 key.
    """
    client, env = _get_r2_client()
    bucket = env.get("R2_BUCKET_NAME", "sosmed")
    r2_key = f"carousel-forge/{job_id}/slide_{slide_n}.{ext}"

    print(f"    R2: uploading {r2_key} ({len(image_bytes):,} bytes)...")
    client.put_object(
        Bucket=bucket,
        Key=r2_key,
        Body=image_bytes,
        ContentType=f"image/{ext}",
    )
    print(f"    R2: uploaded {r2_key}")
    return r2_key


def get_public_url(r2_key: str) -> str:
    """Get public URL for an R2 key (R2 CDN direct)."""
    return f"https://pub-5586e0ea49ed46468efa5fb5589d1f51.r2.dev/{r2_key}"
