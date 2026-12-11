"""Storage must be private: only the application's own keys open it."""

import urllib.error
import urllib.request

import boto3
import pytest
from botocore.exceptions import ClientError

from app.config import get_settings
from app.storage import ensure_bucket


def test_anonymous_access_is_refused() -> None:
    ensure_bucket()
    settings = get_settings()
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(f"{settings.s3_endpoint_url}/{settings.s3_bucket}")  # noqa: S310
    assert error.value.code == 403


@pytest.mark.parametrize("use_real_access_key", [True, False])
def test_wrong_keys_are_refused(use_real_access_key: bool) -> None:
    settings = get_settings()
    access_key = settings.s3_access_key.get_secret_value() if use_real_access_key else "unknown"
    s3 = boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=access_key,
        aws_secret_access_key="wrong",
        region_name="us-east-1",
    )
    with pytest.raises(ClientError) as error:
        s3.list_objects_v2(Bucket=settings.s3_bucket)
    assert error.value.response["ResponseMetadata"]["HTTPStatusCode"] == 403
