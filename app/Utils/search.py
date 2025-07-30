# Importing TF-IDF vectorizer to convert text into numerical features
from sklearn.feature_extraction.text import TfidfVectorizer

# Importing cosine similarity to measure similarity between vectors
from sklearn.metrics.pairwise import cosine_similarity

#function to rerank documents using TF-IDF cosine similarity
def rerank_by_tfidf(query, retrieved_docs):
    # Initialize the TF-IDF vectorizer
    vectorizer = TfidfVectorizer()

    # Create a combined list of the query followed by each document's content
    # This helps to calculate similarity between the query and each document
    all_texts = [query] + [doc.page_content for doc in retrieved_docs]

    # Transform the combined list into a TF-IDF matrix
    # First row is the query, subsequent rows are the documents
    tfidf_matrix = vectorizer.fit_transform(all_texts)

    # Compute cosine similarity between the query vector (first row) and all document vectors
    similarities = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:])[0]

    # Sort the retrieved documents by similarity score in descending order (highest similarity first)
    # Zip pairs each doc with its score, then sorted using the score
    return [doc for doc, score in sorted(zip(retrieved_docs, similarities), key=lambda x: x[1], reverse=True)]

#function to perform hybrid search (vector + keyword + TF-IDF rerank)
def hybrid_search(query, vector_store, k=10):
    # Step 1: Retrieve top-k similar documents from the vector store using the query
    vector_results = vector_store.similarity_search(query, k=k)

    # Step 2: Rerank the retrieved documents using TF-IDF similarity
    # This gives better control over term-level matching relevance
    reranked = rerank_by_tfidf(query, vector_results)

    # Step 3: Filter reranked results to include only documents that contain the exact query text (case-insensitive)
    # This prioritizes exact keyword matches if they exist
    keyword_results = [doc for doc in reranked if query.lower() in doc.page_content.lower()]

    # Step 4: If keyword matches exist, use them; otherwise, fall back to the TF-IDF reranked results
    final = keyword_results if keyword_results else reranked

    # Step 5: Format final results into a list of dictionaries containing content and metadata
    return [{"content": doc.page_content, "metadata": doc.metadata} for doc in final]
