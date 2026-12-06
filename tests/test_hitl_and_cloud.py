"""End-to-end tests for cloud storage mocks.

Covers two categories:

1. **S3 with moto** — verifies the production ``S3ResourceClient`` works
   end-to-end against an in-memory AWS S3 mock provided by ``moto``.
   No real AWS credentials are required.

2. **Azure with AsyncMock** — verifies the Azure Blob Storage SDK can be
   driven through async mocks without contacting real Azure. The
   production ``AzureBlobResourceClient`` uses the *sync* ``BlobServiceClient``
   so it is exercised with ``MagicMock`` for the production-code path; we
   also exercise the async ``azure.storage.blob.aio`` SDK directly with
   ``AsyncMock`` to demonstrate the async mock pattern end-to-end.

No production code is modified by this test file.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import boto3
import pytest
from moto import mock_aws

from orf.cloud.azure_blob_client import AzureBlobResourceClient
from orf.cloud.s3_client import S3ResourceClient


# =============================================================================
# 1. S3 with moto (real production S3ResourceClient + in-memory AWS mock)
# =============================================================================


class TestS3WithMoto:
    """Drive the production ``S3ResourceClient`` against ``moto``.

    The ``@mock_aws`` decorator swaps every boto3 client for an
    in-memory implementation, so upload/download/list/exists run
    end-to-end through the production code path without any real
    AWS account or credentials.
    """

    BUCKET = "orf-moto-test-bucket"
    REGION = "us-east-1"

    @mock_aws
    def test_s3_upload_download_roundtrip(self, tmp_path):
        """Upload a file to mock S3, download it, verify content matches."""
        # moto: create a real (mocked) S3 bucket via boto3 first.
        boto_s3 = boto3.client("s3", region_name=self.REGION)
        boto_s3.create_bucket(Bucket=self.BUCKET)

        # Production client — must use the same region so boto3 Session
        # inside S3ResourceClient.__init__ hits the same mocked endpoint.
        client = S3ResourceClient(
            bucket=self.BUCKET, region_name=self.REGION
        )

        # Prepare a small but non-trivial file (1KB of text).
        local_src = tmp_path / "roundtrip.md"
        payload = "# Hello moto\n" + ("line of text\n" * 50)
        local_src.write_text(payload)

        # Upload through the production client.
        assert client.upload(local_src, "subdir/roundtrip.md") is True

        # Download through the production client.
        local_dst = tmp_path / "downloaded.md"
        assert client.download("subdir/roundtrip.md", local_dst) is True
        assert local_dst.read_text() == payload

        # Round-trip integrity: byte-for-byte equality.
        assert local_src.read_bytes() == local_dst.read_bytes()

    @mock_aws
    def test_s3_list_objects(self, tmp_path):
        """List multiple uploaded objects under a prefix in mock S3."""
        boto_s3 = boto3.client("s3", region_name=self.REGION)
        boto_s3.create_bucket(Bucket=self.BUCKET)

        client = S3ResourceClient(
            bucket=self.BUCKET, region_name=self.REGION
        )

        # Upload three files (no prefix on the client — full keys).
        names = ["alpha.txt", "beta.txt", "gamma.txt"]
        for name in names:
            p = tmp_path / name
            p.write_text(f"contents of {name}")
            assert client.upload(p, name) is True

        keys = client.list_resources()
        assert sorted(keys) == sorted(names)

    @mock_aws
    def test_s3_list_objects_with_client_prefix(self, tmp_path):
        """``S3ResourceClient(prefix=...)`` should scope list/upload to that prefix."""
        boto_s3 = boto3.client("s3", region_name=self.REGION)
        boto_s3.create_bucket(Bucket=self.BUCKET)

        client = S3ResourceClient(
            bucket=self.BUCKET,
            prefix="data/2026",
            region_name=self.REGION,
        )

        # Upload two files via the prefixed client.
        for name in ["a.bin", "b.bin"]:
            p = tmp_path / name
            p.write_bytes(b"\x00\x01\x02" + name.encode())
            assert client.upload(p, name) is True

        # And one file at the root via a second unprefixed client to
        # prove the prefix actually scopes the listing.
        other = S3ResourceClient(bucket=self.BUCKET, region_name=self.REGION)
        p = tmp_path / "root.bin"
        p.write_bytes(b"root")
        assert other.upload(p, "root.bin") is True

        listed = client.list_resources()
        # Both files are visible through the prefixed client, full keys
        # include the configured prefix.
        assert sorted(listed) == ["data/2026/a.bin", "data/2026/b.bin"]

    @mock_aws
    def test_s3_exists_true_and_false(self, tmp_path):
        """``exists`` returns True for present objects, False for absent ones."""
        boto_s3 = boto3.client("s3", region_name=self.REGION)
        boto_s3.create_bucket(Bucket=self.BUCKET)

        client = S3ResourceClient(
            bucket=self.BUCKET, region_name=self.REGION
        )
        p = tmp_path / "present.txt"
        p.write_text("here")
        assert client.upload(p, "present.txt") is True

        assert client.exists("present.txt") is True
        assert client.exists("missing.txt") is False


# =============================================================================
# 2. Azure with AsyncMock
# =============================================================================


class TestAzureWithAsyncMock:
    """Azure Blob tests using ``AsyncMock`` for the async SDK path.

    The production ``AzureBlobResourceClient`` uses the *sync*
    ``azure.storage.blob.BlobServiceClient``.  These tests take two
    complementary approaches:

    * **Production code path** — mock the sync ``BlobServiceClient`` via
      ``MagicMock`` and exercise the real ``AzureBlobResourceClient`` to
      confirm upload / download / list work end-to-end with no real
      Azure credentials.
    * **Async SDK pattern** — exercise the async
      ``azure.storage.blob.aio`` module directly with ``AsyncMock`` to
      demonstrate the canonical pattern for mocking async Azure calls
      (``AsyncMock`` returns awaitables, so async code can ``await`` it).
    """

    CONNECTION_STRING = (
        "DefaultEndpointsProtocol=https;AccountName=test;"
        "AccountKey=ZmFrZS1rZXk=;EndpointSuffix=core.windows.net"
    )
    CONTAINER = "test-container"

    # ------------------------------------------------------------------
    # Production AzureBlobResourceClient (sync SDK) — MagicMock based
    # ------------------------------------------------------------------

    def _build_azure_client_with_sync_mocks(self):
        """Construct ``AzureBlobResourceClient`` with mocked sync SDK.

        Returns ``(client, blob_service_mock)`` where ``blob_service_mock``
        is the ``MagicMock`` returned by
        ``BlobServiceClient.from_connection_string``.
        """
        mock_blob_service = MagicMock()
        with patch(
            "azure.storage.blob.BlobServiceClient.from_connection_string",
            return_value=mock_blob_service,
        ):
            client = AzureBlobResourceClient(
                connection_string=self.CONNECTION_STRING,
                container=self.CONTAINER,
                prefix="azure/prefix",
            )
        return client, mock_blob_service

    def test_azure_upload_download_roundtrip(self, tmp_path):
        """Upload a file to mock Azure, download it, verify content matches."""
        client, mock_service = self._build_azure_client_with_sync_mocks()

        # Per-call blob client mock.
        mock_blob_client = MagicMock()
        mock_service.get_blob_client.return_value = mock_blob_client

        # download_blob() returns a stream-like object exposing .readall().
        upload_payload = b"hello azure mock\n" * 8
        mock_download_stream = MagicMock()
        mock_download_stream.readall.return_value = upload_payload
        mock_blob_client.download_blob.return_value = mock_download_stream

        # --- Upload phase ----------------------------------------------
        src = tmp_path / "src.md"
        src.write_bytes(upload_payload)
        assert client.upload(src, "doc.md") is True

        # get_blob_client is called for the upload.
        upload_call = mock_service.get_blob_client.call_args_list[0]
        assert upload_call.kwargs == {
            "container": self.CONTAINER,
            "blob": "azure/prefix/doc.md",
        }
        # upload_blob was invoked with overwrite=True.
        mock_blob_client.upload_blob.assert_called_once()
        _, upload_kwargs = mock_blob_client.upload_blob.call_args
        assert upload_kwargs.get("overwrite") is True

        # --- Download phase --------------------------------------------
        dst = tmp_path / "dst.md"
        assert client.download("doc.md", dst) is True
        assert dst.read_bytes() == upload_payload

        # get_blob_client was also called for the download.
        download_call = mock_service.get_blob_client.call_args_list[-1]
        assert download_call.kwargs == {
            "container": self.CONTAINER,
            "blob": "azure/prefix/doc.md",
        }
        # The download path wrote exactly what upload_blob produced.
        mock_blob_client.download_blob.assert_called_once()

    def test_azure_list_blobs(self):
        """``list_resources`` returns the names of all blobs in the container."""
        client, mock_service = self._build_azure_client_with_sync_mocks()

        # list_resources routes through get_container_client + list_blobs.
        mock_container_client = MagicMock()
        mock_service.get_container_client.return_value = mock_container_client

        blob1, blob2 = MagicMock(), MagicMock()
        blob1.name = "azure/prefix/file1.txt"
        blob2.name = "azure/prefix/file2.txt"
        mock_container_client.list_blobs.return_value = [blob1, blob2]

        keys = client.list_resources()

        assert keys == ["azure/prefix/file1.txt", "azure/prefix/file2.txt"]
        mock_service.get_container_client.assert_called_once_with(self.CONTAINER)
        mock_container_client.list_blobs.assert_called_once_with(
            name_starts_with="azure/prefix"
        )

    def test_azure_upload_file_not_found(self):
        """Upload to Azure returns False when the local source is missing."""
        client, mock_service = self._build_azure_client_with_sync_mocks()
        result = client.upload(Path("/nonexistent/does_not_exist.bin"), "k")
        assert result is False
        # No blob client should ever have been requested.
        mock_service.get_blob_client.assert_not_called()

    # ------------------------------------------------------------------
    # Async SDK pattern with AsyncMock
    # ------------------------------------------------------------------

    @pytest.mark.asyncio
    async def test_azure_aio_asyncmock_upload_download(self, tmp_path):
        """Demonstrate the AsyncMock pattern against ``azure.storage.blob.aio``.

        The production ``AzureBlobResourceClient`` uses the sync SDK and is
        covered by the tests above.  This test exercises the *async*
        ``BlobServiceClient`` directly so that the ``AsyncMock`` pattern
        (mock async classmethods + mock async instance methods) is also
        verified end-to-end.
        """
        payload = b"async azure payload"
        download_stream = MagicMock()
        download_stream.readall = MagicMock(return_value=payload)
        upload_mock = AsyncMock(return_value=None)
        download_mock = AsyncMock(return_value=download_stream)

        mock_blob_client = MagicMock()
        mock_blob_client.upload_blob = upload_mock
        mock_blob_client.download_blob = download_mock

        mock_svc = MagicMock()
        mock_svc.get_blob_client.return_value = mock_blob_client

        with patch(
            "azure.storage.blob.aio.BlobServiceClient.from_connection_string",
            new_callable=AsyncMock,
            return_value=mock_svc,
        ):
            from azure.storage.blob.aio import BlobServiceClient

            async_svc = await BlobServiceClient.from_connection_string(
                self.CONNECTION_STRING
            )
            bc = async_svc.get_blob_client(
                container=self.CONTAINER, blob="async/key.bin"
            )

            src = tmp_path / "src_async.bin"
            src.write_bytes(payload)
            with open(src, "rb") as f:
                await bc.upload_blob(f, overwrite=True)

            dst = tmp_path / "dst_async.bin"
            with open(dst, "wb") as out:
                stream = await bc.download_blob()
                out.write(stream.readall())

        assert dst.read_bytes() == payload
        upload_mock.assert_awaited_once()
        download_mock.assert_awaited_once()
        mock_svc.get_blob_client.assert_called_once_with(
            container=self.CONTAINER, blob="async/key.bin"
        )
