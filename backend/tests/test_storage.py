from io import BytesIO

import boto3
import pytest
from moto import mock_aws

from verity.storage.base import FileStorage, LocalStorage
from verity.storage.s3 import S3Storage

KEY = "organisation/document.pdf"


@pytest.fixture(params=["local", "s3"])
def storage(request, tmp_path, monkeypatch):
    if request.param == "local":
        yield LocalStorage(tmp_path)
        return
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    with mock_aws():
        boto3.client("s3", region_name="eu-west-1").create_bucket(
            Bucket="files", CreateBucketConfiguration={"LocationConstraint": "eu-west-1"}
        )
        yield S3Storage("files", "eu-west-1")


def test_save_open_delete(storage: FileStorage):
    content = b"%PDF" + b"x" * 3_000_000
    storage.save(KEY, BytesIO(content))
    with storage.open(KEY) as stored:
        assert stored.read(4) == b"%PDF"
        assert stored.read() == content[4:]
    storage.delete(KEY)
    with pytest.raises(FileNotFoundError):
        storage.open(KEY)
    storage.delete(KEY)


def test_a_key_cannot_leave_the_local_root(tmp_path):
    with pytest.raises(ValueError, match="escapes"):
        LocalStorage(tmp_path / "files").save("../outside.txt", BytesIO(b"x"))
