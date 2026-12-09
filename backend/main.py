# from app.embeddings.local_embeddings import (
#     LocalEmbeddingService
# )
#
# from app.retrieval.chunk_search import ChunkSearchEngine
# from app.retrieval.reranker import DocumentReranker
# from app.retrieval.hybrid_search import HybridSearchEngine
# from app.rag.rag_service import RAGService
#
#
# embedding_service = LocalEmbeddingService()
#
# chunk_search = ChunkSearchEngine(embedding_service)
#
# reranker = DocumentReranker()
#
# search_engine = HybridSearchEngine(
#     chunk_search,
#     reranker
# )
#
# rag_service = RAGService(search_engine)
#
#
# while True:
#
#     question = input("\nAsk BluKnowledge: ")
#
#     if question.lower() == "exit":
#         break
#
#     result = rag_service.ask(question)
#
#     print("\nAnswer:")
#     print(result["answer"])
#
#     print("\nRetrieved sources:")
#
#     for source in result["retrieved_sources"]:
#
#         print(
#             source["id"],
#             source["title"],
#             source["rerank_score"]
#         )
#
#     print("\nCitations:")
#
#     for citation in result["citations"]:
#         print(citation["source_id"])
#         print(citation["quote"])

# from pathlib import Path
#
# from app.documents.docling_extractor import (
#     DoclingExtractor
# )
#
# from extraction.extraction_service import (
#     DocumentExtractionService
# )
#
#
# extractor = DoclingExtractor()
#
# extraction_service = DocumentExtractionService()
#
# path = (
#     Path(__file__).parent
#     / "data"
#     / "sample_documents"
#     / "agreement.pdf"
# )
#
# content = extractor.extract(path)
#
# result = extraction_service.extract(content)
#
# verified = extraction_service.validate_evidence(
#     result,
#     content
# )
#
# print(result.model_dump_json(indent=2))
#
# print("\nEvidence verified:", verified)

if __name__ == "__main__":
    raise SystemExit(
        "Direct unauthenticated ingestion is disabled. Start FastAPI and use the authenticated "
        "POST /api/documents/upload endpoint so organisation, owner, permissions and audit data are recorded."
    )
