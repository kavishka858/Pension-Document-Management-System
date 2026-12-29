import hashlib
import os

import magic
from bson import ObjectId
from werkzeug.utils import secure_filename

from backend.app.database import get_gridfs


class UploadValidationError(ValueError):
    pass


def detect_mime_type(data):
    return magic.from_buffer(data[:2048], mime=True)


def validate_upload(data, filename, max_size, allowed_mime_types):
    safe_name = secure_filename(filename or "")
    if not safe_name or safe_name in {".", ".."}:
        raise UploadValidationError("A valid file name is required.")
    if not data:
        raise UploadValidationError("The uploaded file is empty.")
    if len(data) > max_size:
        raise UploadValidationError("The uploaded file exceeds the 5 MB limit.")

    try:
        content_type = detect_mime_type(data)
    except (magic.MagicException, OSError) as exc:
        raise UploadValidationError("The uploaded file type could not be verified.") from exc
    if content_type not in allowed_mime_types:
        raise UploadValidationError("Only verified PDF, JPEG, and PNG documents are accepted.")

    expected_extension = allowed_mime_types[content_type]
    extension = os.path.splitext(safe_name)[1].lower()
    permitted_extensions = {expected_extension}
    if content_type == "image/jpeg":
        permitted_extensions.add(".jpeg")
    if extension not in permitted_extensions:
        raise UploadValidationError("The file extension does not match the detected file type.")
    return safe_name, content_type


def store_document(data, filename, content_type, owner_id, application_id, document_type):
    return get_gridfs().put(
        data,
        filename=filename,
        contentType=content_type,
        metadata={
            "owner_id": str(owner_id),
            "application_id": str(application_id),
            "document_type": document_type,
            "sha256": hashlib.sha256(data).hexdigest(),
        },
    )


def delete_document(file_id):
    if file_id and ObjectId.is_valid(str(file_id)):
        get_gridfs().delete(ObjectId(str(file_id)))
