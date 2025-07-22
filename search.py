from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

def rerank_by_tfidf(query, retrieved_docs):
    vectorizer = TfidfVectorizer()
    all_texts = [query] + [doc.page_content for doc in retrieved_docs]
    tfidf_matrix = vectorizer.fit_transform(all_texts)
    similarities = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:])[0]
    return [doc for doc, score in sorted(zip(retrieved_docs, similarities), key=lambda x: x[1], reverse=True)]

def hybrid_search(query, vector_store, k=10):
    vector_results = vector_store.similarity_search(query, k=k)
    reranked = rerank_by_tfidf(query, vector_results)
    keyword_results = [doc for doc in reranked if query.lower() in doc.page_content.lower()]
    final = keyword_results if keyword_results else reranked

    return [{"content": doc.page_content, "metadata": doc.metadata} for doc in final]
