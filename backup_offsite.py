from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path
from typing import Any

logger = logging.getLogger("dostino.backup_offsite")


def upload_backup(path: str | Path, settings: Any) -> dict[str, object]:
    """Copy a verified backup and its checksum to configured off-site targets.

    Supports a separately mounted directory and S3-compatible storage. No-op
    when neither target is configured.
    """
    source = Path(path)
    checksum = source.with_suffix(source.suffix + ".sha256")
    results: dict[str, object] = {"configured": False, "local_copy": None, "s3": None}

    remote_dir = str(getattr(settings, "backup_remote_dir", "") or "").strip()
    if remote_dir:
        results["configured"] = True
        target_dir = Path(remote_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / source.name
        temp = target.with_suffix(target.suffix + ".tmp")
        shutil.copy2(source, temp)
        os.replace(temp, target)
        if checksum.exists():
            shutil.copy2(checksum, target.with_suffix(target.suffix + ".sha256"))
        results["local_copy"] = str(target)

    bucket = str(getattr(settings, "backup_s3_bucket", "") or "").strip()
    if bucket:
        results["configured"] = True
        try:
            import boto3

            kwargs: dict[str, object] = {"region_name": getattr(settings, "backup_s3_region", "auto") or "auto"}
            endpoint = str(getattr(settings, "backup_s3_endpoint", "") or "").strip()
            if endpoint:
                kwargs["endpoint_url"] = endpoint
            client = boto3.client("s3", **kwargs)
            prefix = str(getattr(settings, "backup_s3_prefix", "dostino/backups") or "dostino/backups").strip("/")
            key = f"{prefix}/{source.name}" if prefix else source.name
            client.upload_file(str(source), bucket, key, ExtraArgs={"ServerSideEncryption": "AES256"})
            if checksum.exists():
                client.upload_file(str(checksum), bucket, key + ".sha256", ExtraArgs={"ServerSideEncryption": "AES256"})
            results["s3"] = {"bucket": bucket, "key": key}
        except Exception as exc:
            logger.exception("Off-site S3 backup upload failed")
            raise RuntimeError(f"S3 backup upload failed: {exc}") from exc

    return results
