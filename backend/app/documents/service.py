import math
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import asc, desc, func, or_, select

from app.database.connection import SessionLocal
from app.database.models import (
    AppUser,
    Collection,
    CollectionAccessGrant,
    CollectionDocument,
    Document,
    DocumentAccessGrant,
    DocumentChunk,
    DocumentFile,
    DocumentIntelligence,
    Organization,
    OrganizationMembership,
)
from app.security.audit import record_audit
from app.security.context import AppRole, AuthContext
from app.security.policies import (
    collection_access_clause,
    collection_manage_clause,
    document_access_clause,
    document_manage_clause,
)


def _not_found(resource: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{resource} not found")


def _document_summary(document: Document, intelligence: DocumentIntelligence | None, file_record: DocumentFile | None = None) -> dict:
    return {
        "id": document.id,
        "title": document.title,
        "category": document.category,
        "filename": file_record.original_filename if file_record else (intelligence.filename if intelligence else None),
        "visibility": document.visibility,
        "processing_status": document.processing_status,
        "review_status": document.review_status,
        "evidence_verified": bool(intelligence and intelligence.evidence_verified),
        "owner_user_id": document.owner_user_id,
        "metadata": document.metadata_json or {},
        "created_at": document.created_at,
        "updated_at": document.updated_at,
    }


def _get_document(session, context: AuthContext, document_id: str, *, manage: bool = False) -> Document:
    clause = document_manage_clause(context) if manage else document_access_clause(context)
    document = session.execute(select(Document).where(Document.id == document_id, clause)).scalar_one_or_none()
    if document is None:
        raise _not_found("Document")
    return document


def _require_published(document: Document) -> None:
    if document.processing_status not in {"ready", "needs_review"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Document content is not available until processing completes")


class DocumentService:
    def list_documents(
        self,
        context: AuthContext,
        *,
        page: int,
        page_size: int,
        query: str | None,
        category: str | None,
        processing_status: str | None,
        review_status: str | None,
        visibility: str | None,
        sort_by: str,
        sort_order: str,
    ) -> dict:
        with SessionLocal() as session:
            filters = [document_access_clause(context)]
            if query:
                filters.append(or_(Document.title.ilike(f"%{query}%"), Document.content.ilike(f"%{query}%")))
            if category:
                filters.append(Document.category == category)
            if processing_status:
                filters.append(Document.processing_status == processing_status)
            if review_status:
                filters.append(Document.review_status == review_status)
            if visibility:
                filters.append(Document.visibility == visibility)

            total = session.scalar(select(func.count(Document.id)).where(*filters)) or 0
            sort_columns = {
                "created_at": Document.created_at,
                "updated_at": Document.updated_at,
                "title": Document.title,
                "category": Document.category,
            }
            sort_column = sort_columns.get(sort_by, Document.created_at)
            order = desc(sort_column) if sort_order == "desc" else asc(sort_column)
            statement = (
                select(Document, DocumentIntelligence, DocumentFile)
                .outerjoin(DocumentIntelligence, DocumentIntelligence.document_id == Document.id)
                .outerjoin(DocumentFile, DocumentFile.document_id == Document.id)
                .where(*filters)
                .order_by(order, Document.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
            rows = session.execute(statement).all()
            return {
                "items": [_document_summary(document, intelligence, file_record) for document, intelligence, file_record in rows],
                "total": total,
                "page": page,
                "page_size": page_size,
                "pages": math.ceil(total / page_size) if total else 0,
            }

    def get_document(self, context: AuthContext, document_id: str) -> dict:
        with SessionLocal() as session:
            document = _get_document(session, context, document_id)
            intelligence = session.get(DocumentIntelligence, document.id)
            file_record = session.get(DocumentFile, document.id)
            chunk_count = session.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document.id)) or 0
            can_manage = session.execute(select(Document.id).where(Document.id == document.id, document_manage_clause(context))).scalar_one_or_none() is not None
            extracted_data = intelligence.extracted_data if intelligence else None
            return {
                **_document_summary(document, intelligence, file_record),
                "document_type": intelligence.document_type if intelligence else None,
                "extracted_data": extracted_data,
                "classification_evidence": extracted_data.get("classification_evidence") if extracted_data else None,
                "chunk_count": chunk_count,
                "can_manage": can_manage,
            }

    def get_text(self, context: AuthContext, document_id: str) -> dict:
        with SessionLocal() as session:
            document = _get_document(session, context, document_id)
            _require_published(document)
            return {"document_id": document.id, "content": document.content}

    def get_chunks(self, context: AuthContext, document_id: str) -> dict:
        with SessionLocal() as session:
            document = _get_document(session, context, document_id)
            _require_published(document)
            chunks = session.execute(
                select(DocumentChunk).where(DocumentChunk.document_id == document.id).order_by(DocumentChunk.chunk_index)
            ).scalars().all()
            return {
                "document_id": document.id,
                "items": [{"id": chunk.id, "chunk_index": chunk.chunk_index, "content": chunk.content} for chunk in chunks],
                "total": len(chunks),
            }

    def get_extraction(self, context: AuthContext, document_id: str) -> dict:
        with SessionLocal() as session:
            document = _get_document(session, context, document_id)
            _require_published(document)
            intelligence = session.get(DocumentIntelligence, document.id)
            return {
                "document_id": document.id,
                "document_type": intelligence.document_type if intelligence else None,
                "evidence_verified": bool(intelligence and intelligence.evidence_verified),
                "extracted_data": intelligence.extracted_data if intelligence else None,
            }

    def update_document(self, context: AuthContext, document_id: str, changes: dict) -> dict:
        with SessionLocal.begin() as session:
            document = _get_document(session, context, document_id, manage=True)
            if changes.get("title") is not None:
                document.title = changes["title"]
            if changes.get("category") is not None:
                document.category = changes["category"]
            if changes.get("visibility") is not None:
                document.visibility = changes["visibility"]
            if changes.get("metadata") is not None:
                document.metadata_json = changes["metadata"]
            record_audit(session, context, "document.updated", "document", document.id, {"changed_fields": sorted(changes)})
        return self.get_document(context, document_id)

    def delete_document(self, context: AuthContext, document_id: str) -> str | None:
        with SessionLocal.begin() as session:
            document = _get_document(session, context, document_id, manage=True)
            file_record = session.get(DocumentFile, document.id)
            object_key = file_record.object_key if file_record else None
            chunk_count = session.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document.id)) or 0
            record_audit(session, context, "document.deleted", "document", document.id, {"chunk_count": chunk_count})
            session.delete(document)
        return object_key

    def get_original_file(self, context: AuthContext, document_id: str) -> dict:
        with SessionLocal() as session:
            document = _get_document(session, context, document_id)
            file_record = session.get(DocumentFile, document.id)
            if file_record is None:
                raise _not_found("Original file")
            return {
                "object_key": file_record.object_key,
                "filename": file_record.original_filename,
                "media_type": file_record.media_type,
                "size_bytes": file_record.size_bytes,
            }

    def list_grants(self, context: AuthContext, document_id: str) -> list[dict]:
        with SessionLocal() as session:
            _get_document(session, context, document_id, manage=True)
            grants = session.execute(select(DocumentAccessGrant).where(DocumentAccessGrant.document_id == document_id).order_by(DocumentAccessGrant.user_id)).scalars().all()
            return [{"user_id": grant.user_id, "permission": grant.permission, "created_at": grant.created_at} for grant in grants]

    def set_grant(self, context: AuthContext, document_id: str, user_id: str, permission: str) -> dict:
        if not context.is_administrator:
            raise HTTPException(status_code=403, detail="Administrator role required")
        with SessionLocal.begin() as session:
            _get_document(session, context, document_id, manage=True)
            membership = session.execute(select(OrganizationMembership).where(OrganizationMembership.organization_id == context.organization_id, OrganizationMembership.user_id == user_id, OrganizationMembership.status == "active")).scalar_one_or_none()
            if membership is None:
                raise _not_found("Organisation member")
            grant = session.get(DocumentAccessGrant, (document_id, user_id))
            if grant is None:
                grant = DocumentAccessGrant(document_id=document_id, user_id=user_id, permission=permission, granted_by_user_id=context.user_id)
                session.add(grant)
            else:
                grant.permission = permission
                grant.granted_by_user_id = context.user_id
            record_audit(session, context, "document.permission_changed", "document", document_id, {"subject_user_id": user_id, "permission": permission})
            session.flush()
            return {"user_id": grant.user_id, "permission": grant.permission, "created_at": grant.created_at}

    def remove_grant(self, context: AuthContext, document_id: str, user_id: str) -> None:
        if not context.is_administrator:
            raise HTTPException(status_code=403, detail="Administrator role required")
        with SessionLocal.begin() as session:
            _get_document(session, context, document_id, manage=True)
            grant = session.get(DocumentAccessGrant, (document_id, user_id))
            if grant is None:
                raise _not_found("Access grant")
            session.delete(grant)
            record_audit(session, context, "document.permission_removed", "document", document_id, {"subject_user_id": user_id})

    def dashboard_stats(self, context: AuthContext) -> dict:
        with SessionLocal() as session:
            readable = document_access_clause(context)
            def count(*filters):
                return session.scalar(select(func.count(Document.id)).where(readable, *filters)) or 0
            collection_total = session.scalar(select(func.count(Collection.id)).where(collection_access_clause(context))) or 0
            return {
                "total_documents": count(),
                "verified_documents": count(Document.review_status == "verified"),
                "needs_review_documents": count(Document.review_status == "needs_review"),
                "restricted_documents": count(Document.visibility == "restricted"),
                "collections": collection_total,
                "processing_documents": count(Document.processing_status.in_(("uploaded", "queued", "parsing", "extracting", "embedding", "indexing"))),
                "failed_documents": count(Document.processing_status == "failed"),
            }


class CollectionService:
    def list_collections(self, context: AuthContext) -> dict:
        with SessionLocal() as session:
            rows = session.execute(
                select(Collection, func.count(CollectionDocument.document_id))
                .outerjoin(CollectionDocument, CollectionDocument.collection_id == Collection.id)
                .where(collection_access_clause(context))
                .group_by(Collection.id)
                .order_by(Collection.name)
            ).all()
            items = []
            for collection, document_count in rows:
                can_manage = session.execute(select(Collection.id).where(Collection.id == collection.id, collection_manage_clause(context))).scalar_one_or_none() is not None
                items.append({"id": collection.id, "name": collection.name, "description": collection.description, "created_by_user_id": collection.created_by_user_id, "document_count": document_count, "can_manage": can_manage, "created_at": collection.created_at, "updated_at": collection.updated_at})
            return {"items": items, "total": len(items)}

    def create_collection(self, context: AuthContext, name: str, description: str | None) -> dict:
        if context.role is AppRole.VIEWER:
            raise HTTPException(status_code=403, detail="Viewer role cannot create collections")
        collection_id = str(uuid4())
        with SessionLocal.begin() as session:
            collection = Collection(id=collection_id, organization_id=context.organization_id, created_by_user_id=context.user_id, name=name, description=description)
            session.add(collection)
            record_audit(session, context, "collection.created", "collection", collection_id)
        return next(item for item in self.list_collections(context)["items"] if item["id"] == collection_id)

    def update_collection(self, context: AuthContext, collection_id: str, changes: dict) -> dict:
        with SessionLocal.begin() as session:
            collection = session.execute(select(Collection).where(Collection.id == collection_id, collection_manage_clause(context))).scalar_one_or_none()
            if collection is None:
                raise _not_found("Collection")
            if changes.get("name") is not None:
                collection.name = changes["name"]
            if "description" in changes:
                collection.description = changes["description"]
            record_audit(session, context, "collection.updated", "collection", collection.id, {"changed_fields": sorted(changes)})
        return next(item for item in self.list_collections(context)["items"] if item["id"] == collection_id)

    def delete_collection(self, context: AuthContext, collection_id: str) -> None:
        with SessionLocal.begin() as session:
            collection = session.execute(select(Collection).where(Collection.id == collection_id, collection_manage_clause(context))).scalar_one_or_none()
            if collection is None:
                raise _not_found("Collection")
            record_audit(session, context, "collection.deleted", "collection", collection.id)
            session.delete(collection)

    def add_document(self, context: AuthContext, collection_id: str, document_id: str) -> None:
        with SessionLocal.begin() as session:
            collection = session.execute(select(Collection).where(Collection.id == collection_id, collection_manage_clause(context))).scalar_one_or_none()
            if collection is None:
                raise _not_found("Collection")
            _get_document(session, context, document_id, manage=True)
            if session.get(CollectionDocument, (collection_id, document_id)) is None:
                session.add(CollectionDocument(collection_id=collection_id, document_id=document_id, added_by_user_id=context.user_id))
                record_audit(session, context, "collection.document_added", "collection", collection_id, {"document_id": document_id})

    def remove_document(self, context: AuthContext, collection_id: str, document_id: str) -> None:
        with SessionLocal.begin() as session:
            collection = session.execute(select(Collection).where(Collection.id == collection_id, collection_manage_clause(context))).scalar_one_or_none()
            if collection is None:
                raise _not_found("Collection")
            link = session.get(CollectionDocument, (collection_id, document_id))
            if link is None:
                raise _not_found("Collection document")
            session.delete(link)
            record_audit(session, context, "collection.document_removed", "collection", collection_id, {"document_id": document_id})

    def set_grant(self, context: AuthContext, collection_id: str, user_id: str, permission: str) -> dict:
        if not context.is_administrator:
            raise HTTPException(status_code=403, detail="Administrator role required")
        with SessionLocal.begin() as session:
            collection = session.execute(select(Collection).where(Collection.id == collection_id, collection_manage_clause(context))).scalar_one_or_none()
            if collection is None:
                raise _not_found("Collection")
            membership = session.execute(select(OrganizationMembership).where(OrganizationMembership.organization_id == context.organization_id, OrganizationMembership.user_id == user_id, OrganizationMembership.status == "active")).scalar_one_or_none()
            if membership is None:
                raise _not_found("Organisation member")
            grant = session.get(CollectionAccessGrant, (collection_id, user_id))
            if grant is None:
                grant = CollectionAccessGrant(collection_id=collection_id, user_id=user_id, permission=permission, granted_by_user_id=context.user_id)
                session.add(grant)
            else:
                grant.permission = permission
                grant.granted_by_user_id = context.user_id
            record_audit(session, context, "collection.permission_changed", "collection", collection_id, {"subject_user_id": user_id, "permission": permission})
            session.flush()
            return {"user_id": grant.user_id, "permission": grant.permission, "created_at": grant.created_at}

    def list_grants(self, context: AuthContext, collection_id: str) -> list[dict]:
        with SessionLocal() as session:
            collection = session.execute(select(Collection).where(Collection.id == collection_id, collection_manage_clause(context))).scalar_one_or_none()
            if collection is None:
                raise _not_found("Collection")
            grants = session.execute(select(CollectionAccessGrant).where(CollectionAccessGrant.collection_id == collection_id).order_by(CollectionAccessGrant.user_id)).scalars().all()
            return [{"user_id": grant.user_id, "permission": grant.permission, "created_at": grant.created_at} for grant in grants]

    def remove_grant(self, context: AuthContext, collection_id: str, user_id: str) -> None:
        if not context.is_administrator:
            raise HTTPException(status_code=403, detail="Administrator role required")
        with SessionLocal.begin() as session:
            collection = session.execute(select(Collection).where(Collection.id == collection_id, collection_manage_clause(context))).scalar_one_or_none()
            if collection is None:
                raise _not_found("Collection")
            grant = session.get(CollectionAccessGrant, (collection_id, user_id))
            if grant is None:
                raise _not_found("Access grant")
            session.delete(grant)
            record_audit(session, context, "collection.permission_removed", "collection", collection_id, {"subject_user_id": user_id})

    def workspace_settings(self, context: AuthContext) -> dict:
        with SessionLocal() as session:
            organization = session.get(Organization, context.organization_id)
            return {"organization_id": context.organization_id, "organization_name": organization.name if organization else "Blu I Tech", "user_id": context.user_id, "role": context.role.value}
