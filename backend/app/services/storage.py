import asyncio
from typing import BinaryIO
from uuid import UUID

import boto3
from botocore.exceptions import ClientError
from fastapi import HTTPException, UploadFile, status

from app.core.config import settings


class ObjectStorage:
    def __init__(self) -> None:
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key.get_secret_value(),
            region_name=settings.s3_region,
        )

    def ensure_bucket(self) -> None:
        try:
            self.client.head_bucket(Bucket=settings.s3_bucket_name)
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code")
            if error_code not in {"404", "NoSuchBucket", "NotFound"}:
                raise
            try:
                self.client.create_bucket(Bucket=settings.s3_bucket_name)
            except ClientError as create_error:
                if create_error.response.get("Error", {}).get("Code") != "BucketAlreadyOwnedByYou":
                    raise

    async def upload(
        self,
        organization_id: UUID,
        knowledge_base_id: UUID,
        document_id: UUID,
        upload: UploadFile,
    ) -> str:
        object_key = f"organizations/{organization_id}/knowledge-bases/{knowledge_base_id}/documents/{document_id}"
        await upload.seek(0)
        await asyncio.to_thread(
            self._upload_file,
            upload.file,
            object_key,
            upload.content_type or "application/octet-stream",
            upload.filename or "document",
        )
        return object_key

    async def upload_bytes(
        self,
        organization_id: UUID,
        knowledge_base_id: UUID,
        document_id: UUID,
        filename: str,
        content: bytes,
        content_type: str = "text/markdown; charset=utf-8",
    ) -> str:
        object_key = (
            f"organizations/{organization_id}/knowledge-bases/{knowledge_base_id}"
            f"/documents/{document_id}"
        )
        await asyncio.to_thread(
            self._upload_bytes,
            content,
            object_key,
            content_type,
            filename,
        )
        return object_key

    def _upload_bytes(
        self,
        content: bytes,
        object_key: str,
        content_type: str,
        filename: str,
    ) -> None:
        self.ensure_bucket()
        self.client.put_object(
            Bucket=settings.s3_bucket_name,
            Key=object_key,
            Body=content,
            ContentType=content_type,
            Metadata={"original-filename": filename},
        )

    def _upload_file(
        self,
        file_obj: BinaryIO,
        object_key: str,
        content_type: str,
        filename: str,
    ) -> None:
        self.ensure_bucket()
        self.client.upload_fileobj(
            file_obj,
            settings.s3_bucket_name,
            object_key,
            ExtraArgs={
                "ContentType": content_type,
                "Metadata": {"original-filename": filename},
            },
        )

    def download(self, object_key: str) -> bytes:
        response = self.client.get_object(Bucket=settings.s3_bucket_name, Key=object_key)
        body = response["Body"]
        try:
            return body.read()
        finally:
            body.close()

    def delete(self, object_key: str) -> None:
        self.client.delete_object(Bucket=settings.s3_bucket_name, Key=object_key)

    def create_presigned_url(self, object_key: str, expires_in: int = 900) -> str:
        if not 1 <= expires_in <= 3600:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Presigned URL expiry must be between 1 and 3600 seconds",
            )
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.s3_bucket_name, "Key": object_key},
            ExpiresIn=expires_in,
        )


storage = ObjectStorage()
