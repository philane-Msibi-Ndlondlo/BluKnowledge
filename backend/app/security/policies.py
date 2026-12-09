from sqlalchemy import and_, exists, false, or_, select

from app.database.models import Collection, CollectionAccessGrant, CollectionDocument, Document, DocumentAccessGrant
from app.security.context import AppRole, AuthContext


def document_access_clause(context: AuthContext):
    same_organization = Document.organization_id == context.organization_id
    if context.role is AppRole.ADMINISTRATOR:
        return same_organization
    explicit_document_access = exists(select(DocumentAccessGrant.document_id).where(DocumentAccessGrant.document_id == Document.id, DocumentAccessGrant.user_id == context.user_id))
    collection_access = exists(
        select(CollectionDocument.document_id)
        .join(Collection, Collection.id == CollectionDocument.collection_id)
        .join(CollectionAccessGrant, CollectionAccessGrant.collection_id == CollectionDocument.collection_id)
        .where(CollectionDocument.document_id == Document.id, Collection.organization_id == context.organization_id, CollectionAccessGrant.user_id == context.user_id)
    )
    return and_(same_organization, or_(Document.visibility == "organization", Document.owner_user_id == context.user_id, explicit_document_access, collection_access))


def document_manage_clause(context: AuthContext):
    same_organization = Document.organization_id == context.organization_id
    if context.role is AppRole.ADMINISTRATOR:
        return same_organization
    if context.role is AppRole.VIEWER:
        return false()
    explicit_manage = exists(select(DocumentAccessGrant.document_id).where(DocumentAccessGrant.document_id == Document.id, DocumentAccessGrant.user_id == context.user_id, DocumentAccessGrant.permission == "manage"))
    return and_(same_organization, or_(Document.owner_user_id == context.user_id, explicit_manage))


def collection_access_clause(context: AuthContext):
    same_organization = Collection.organization_id == context.organization_id
    if context.role is AppRole.ADMINISTRATOR:
        return same_organization
    grant = exists(select(CollectionAccessGrant.collection_id).where(CollectionAccessGrant.collection_id == Collection.id, CollectionAccessGrant.user_id == context.user_id))
    return and_(same_organization, or_(Collection.created_by_user_id == context.user_id, grant))


def collection_manage_clause(context: AuthContext):
    same_organization = Collection.organization_id == context.organization_id
    if context.role is AppRole.ADMINISTRATOR:
        return same_organization
    if context.role is AppRole.VIEWER:
        return false()
    manage_grant = exists(select(CollectionAccessGrant.collection_id).where(CollectionAccessGrant.collection_id == Collection.id, CollectionAccessGrant.user_id == context.user_id, CollectionAccessGrant.permission == "manage"))
    return and_(same_organization, or_(Collection.created_by_user_id == context.user_id, manage_grant))
