"""Optional online storage for finished clips (any S3-compatible bucket: Railway Bucket, Cloudflare R2, AWS S3).

Set PEAKCUT_S3_BUCKET, PEAKCUT_S3_ENDPOINT, PEAKCUT_S3_ACCESS_KEY and PEAKCUT_S3_SECRET_KEY (and PEAKCUT_S3_REGION
if the service needs one). Every finished clip (.mp4) and its cover (.jpg) is then uploaded and the local copy is
deleted, so the disk only holds what is being worked on. Without these settings nothing here does anything.

Keys mirror the path inside the data folder, so a clip at <data>/users/u1/jobs/j1/clips/clip01.mp4 is stored under
users/u1/jobs/j1/clips/clip01.mp4."""
import logging
import threading
from pathlib import Path

from . import config

log = logging.getLogger("peakcut.cloud")
_local = threading.local()


def enabled() -> bool:
    return bool(config.env("PEAKCUT_S3_BUCKET") and config.env("PEAKCUT_S3_ACCESS_KEY") and config.env("PEAKCUT_S3_SECRET_KEY"))


def _client():
    c = getattr(_local, "c", None)
    if c is None:
        import boto3
        from botocore.config import Config
        c = _local.c = boto3.client(
            "s3", endpoint_url=config.env("PEAKCUT_S3_ENDPOINT") or None,
            region_name=config.env("PEAKCUT_S3_REGION") or "auto",
            aws_access_key_id=config.env("PEAKCUT_S3_ACCESS_KEY"), aws_secret_access_key=config.env("PEAKCUT_S3_SECRET_KEY"),
            config=Config(signature_version="s3v4", s3={"addressing_style": config.env("PEAKCUT_S3_ADDRESSING") or "virtual"},
                          retries={"max_attempts": 5, "mode": "standard"}))
    return c


def _bucket() -> str:
    return config.env("PEAKCUT_S3_BUCKET")


def key_for(path) -> str:
    return Path(path).resolve().relative_to(config.DATA_DIR.resolve()).as_posix()


def max_bytes() -> int:
    """Configured durable-media budget. Defaults to 10 GB when object storage is enabled."""
    try:
        return max(0, int(float(config.env("PEAKCUT_S3_MAX_GB", "10")) * 1_000_000_000))
    except (TypeError, ValueError):
        return 10_000_000_000


def used_bytes() -> int:
    """Current bucket usage in bytes. Includes all keys in this PeakCut bucket."""
    if not enabled():
        return 0
    total = 0
    try:
        for page in _client().get_paginator("list_objects_v2").paginate(Bucket=_bucket()):
            total += sum(int(obj.get("Size", 0)) for obj in page.get("Contents", []))
    except Exception as e:  # noqa: BLE001
        log.warning("could not measure cloud storage usage: %s", e)
        return -1
    return total


def _store(p: Path, remove_local: bool = True) -> bool:
    if not p.is_file():
        return False
    try:
        size = p.stat().st_size
        used = used_bytes()
        limit = max_bytes()
        if used < 0:
            return False
        # Replacements do not consume additional durable capacity.
        if used + size > limit and not exists_remote(p):
            log.warning("cloud storage limit reached; keeping %s locally", p.name)
            return False
        mime = {".mp4": "video/mp4", ".jpg": "image/jpeg", ".png": "image/png"}.get(p.suffix.lower(), "application/octet-stream")
        _client().upload_file(str(p), _bucket(), key_for(p), ExtraArgs={"ContentType": mime})
        if remove_local:
            p.unlink(missing_ok=True)
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("could not upload %s, keeping it on disk: %s", p.name, e)
        return False


def push(*paths) -> None:
    """Upload files, then delete local copies only after successful upload."""
    if not enabled():
        return
    for p in paths:
        _store(Path(p))


def push_job_media(folder) -> None:
    """Move durable media artifacts for a finished job to the bucket, retaining small job metadata locally."""
    if not enabled():
        return
    root = Path(folder)
    media_ext = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".ts", ".flv", ".wav", ".mp3", ".m4a", ".aac"}
    for p in root.rglob("*"):
        if p.is_file() and p.suffix.lower() in media_ext:
            _store(p)


def exists_remote(path) -> bool:
    if not enabled():
        return False
    try:
        _client().head_object(Bucket=_bucket(), Key=key_for(path))
        return True
    except Exception:  # noqa: BLE001
        return False


def url(path, download_name: str = "", seconds: int = 3600) -> str:
    """A temporary link to the stored file, or "" if it is not stored online."""
    if not exists_remote(path):
        return ""
    params = {"Bucket": _bucket(), "Key": key_for(path)}
    if download_name:
        params["ResponseContentDisposition"] = f'attachment; filename="{download_name}"'
    return _client().generate_presigned_url("get_object", Params=params, ExpiresIn=seconds)


def fetch(path) -> bool:
    """Make sure the file is on disk, downloading it if it only exists online. True if it was downloaded."""
    p = Path(path)
    if p.is_file() or not enabled():
        return False
    try:
        tmp = p.with_name(p.name + ".part")
        p.parent.mkdir(parents=True, exist_ok=True)
        _client().download_file(_bucket(), key_for(p), str(tmp))
        tmp.replace(p)
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("could not download %s: %s", p.name, e)
        Path(str(p) + ".part").unlink(missing_ok=True)
        return False


def drop_local(path) -> None:
    """Remove a local copy of a clip that is safely stored online."""
    if enabled() and Path(path).is_file() and exists_remote(path):
        Path(path).unlink(missing_ok=True)


def remove(*paths) -> None:
    if not enabled():
        return
    for p in paths:
        try:
            _client().delete_object(Bucket=_bucket(), Key=key_for(p))
        except Exception as e:  # noqa: BLE001
            log.warning("could not delete %s online: %s", p, e)


def remove_prefix(folder) -> None:
    """Delete everything stored online under a folder (a video, a creator or an account being deleted)."""
    if not enabled():
        return
    try:
        prefix = key_for(folder).rstrip("/") + "/"
        for page in _client().get_paginator("list_objects_v2").paginate(Bucket=_bucket(), Prefix=prefix):
            objs = [{"Key": o["Key"]} for o in page.get("Contents", [])]
            if objs:
                _client().delete_objects(Bucket=_bucket(), Delete={"Objects": objs})
    except Exception as e:  # noqa: BLE001
        log.warning("could not clean up online files under %s: %s", folder, e)
