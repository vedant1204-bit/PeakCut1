"""Cloud-media budget and retention helpers, using a fake S3 client; no network or credentials."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

base = Path(tempfile.mkdtemp(prefix="peakcut-cloud-test-"))
os.environ["PEAKCUT_DATA"] = str(base / "data")
os.environ["PEAKCUT_S3_BUCKET"] = "test-bucket"
os.environ["PEAKCUT_S3_ACCESS_KEY"] = "test-access-key"
os.environ["PEAKCUT_S3_SECRET_KEY"] = "test-secret-key"
os.environ["PEAKCUT_S3_MAX_GB"] = "0.00000001"  # 10 bytes
sys.path.insert(0, ".")
from studio import cloud, config

class FakeS3:
    def __init__(self):
        self.objects = {}
    def get_paginator(self, name):
        assert name == "list_objects_v2"
        owner = self
        class Paginator:
            def paginate(self, Bucket):
                yield {"Contents": [{"Key": k, "Size": len(v)} for k, v in owner.objects.items()]}
        return Paginator()
    def upload_file(self, filename, bucket, key, ExtraArgs=None):
        self.objects[key] = Path(filename).read_bytes()
    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise KeyError(Key)
        return {"ContentLength": len(self.objects[Key])}
    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)

fake = FakeS3()
cloud._client = lambda: fake
checks = []
def check(name, value):
    print(("PASS " if value else "FAIL ") + name)
    checks.append(bool(value))

try:
    folder = config.DATA_DIR / "users" / "user123" / "jobs" / "job123"
    folder.mkdir(parents=True)
    clip = folder / "clip.mp4"
    clip.write_bytes(b"12345678")
    cloud.push(clip)
    check("successful upload removes the local copy", not clip.exists())
    check("successful upload is in the bucket under a stable data-relative key", fake.objects.get("users/user123/jobs/job123/clip.mp4") == b"12345678")
    full = folder / "cover.jpg"
    full.write_bytes(b"12345")
    cloud.push(full)
    check("files over the configured bucket budget remain local", full.exists() and "users/user123/jobs/job123/cover.jpg" not in fake.objects)
    check("bucket usage is measured", cloud.used_bytes() == 8)

finally:
    shutil.rmtree(base, ignore_errors=True)

if not all(checks):
    raise SystemExit(1)
