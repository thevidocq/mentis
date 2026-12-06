"""/api/v1/customers/{customer_id}/documents: a customer's documents through an API key.

The key must have the customer (the General Knowledge Base only when ticked explicitly) and its
creator must still administer it. Uploads follow the customer's approval rule, as in the app.
"""

import uuid

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.api.api_key_auth import Caller, api_key
from app.api.routes import documents as app_documents
from app.api.routes.documents import DocumentDetail, DocumentOut, VersionOut
from app.core.db import get_db

router = APIRouter(prefix="/customers/{customer_id}/documents", tags=["api v1"])


def _administered(db: Session, caller: Caller, customer_id: uuid.UUID) -> None:
    if not caller.reach.administers(db, customer_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found.")


@router.get("", response_model=list[DocumentOut])
def list_documents(customer_id: uuid.UUID, db: Session = Depends(get_db),
                   caller: Caller = Depends(api_key("documents:read"))) -> list[DocumentOut]:
    _administered(db, caller, customer_id)
    return app_documents.list_documents(customer_id, db, caller.creator)


@router.get("/{document_id}", response_model=DocumentDetail)
def get_document(customer_id: uuid.UUID, document_id: uuid.UUID, db: Session = Depends(get_db),
                 caller: Caller = Depends(api_key("documents:read"))) -> DocumentDetail:
    _administered(db, caller, customer_id)
    return app_documents.get_document(customer_id, document_id, db, caller.creator)


@router.get("/versions/{version_id}/original")
def download_original(customer_id: uuid.UUID, version_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                      caller: Caller = Depends(api_key("documents:read"))) -> Response:
    _administered(db, caller, customer_id)
    return app_documents.download_original(customer_id, version_id, request, db, caller.creator)


@router.post("", response_model=VersionOut, status_code=status.HTTP_201_CREATED)
async def upload(customer_id: uuid.UUID, request: Request, file: UploadFile = File(...),
                 note: str | None = Form(default=None, max_length=500),
                 document_id: uuid.UUID | None = Form(default=None),
                 db: Session = Depends(get_db), caller: Caller = Depends(api_key("documents:write"))) -> VersionOut:
    """A new document, or a new version of `document_id` (else of the document with the same file name)."""
    _administered(db, caller, customer_id)
    return await app_documents.upload(customer_id, request, file, note, document_id, db, caller.creator)
