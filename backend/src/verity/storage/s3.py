from typing import Any, BinaryIO, cast

import boto3
from botocore.exceptions import ClientError


class S3Storage:
    """Amazon S3, or a compatible store through `endpoint_url`.

    Credentials come from the standard AWS chain, which on ECS is the task role.
    """

    def __init__(self, bucket: str, region: str | None = None, endpoint_url: str | None = None):
        self._bucket = bucket
        self._client: Any = boto3.client("s3", region_name=region, endpoint_url=endpoint_url)

    def save(self, key: str, source: BinaryIO) -> None:
        self._client.upload_fileobj(source, self._bucket, key)

    def open(self, key: str) -> BinaryIO:
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
        except ClientError as error:
            if error.response["Error"]["Code"] in ("NoSuchKey", "404"):
                raise FileNotFoundError(key) from error
            raise
        return cast(BinaryIO, response["Body"])

    def delete(self, key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=key)
