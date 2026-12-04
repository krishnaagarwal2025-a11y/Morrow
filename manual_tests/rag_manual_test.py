import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.rag.rag_pipeline import RAGPipeline

pipeline = RAGPipeline(
    top_k=5,
    min_similarity=0.2554
)


test_queries = [
    {
        "question": "How are document chunks converted into embeddings?",
        "expected": "answerable"
    },
    {
        "question": "How does Morrow convert chunks into vectors?",
        "expected": "answerable"
    },
    {
        "question": "How are chunks represented as vectors?",
        "expected": "answerable"
    }
]


print("\n" + "=" * 80)
print("MORROW RELEVANCE GATE TEST")
print("=" * 80)


for index, test in enumerate(test_queries, start=1):

    question = test["question"]
    expected = test["expected"]

    result = pipeline.answer(question)

    sources = result["sources"]

    if sources:
        top_rrf = max(
            source.get("rrf_score") or 0.0
            for source in sources
        )
    else:
        top_rrf = None

    print("\n" + "-" * 80)
    print(f"TEST {index}")
    print("-" * 80)

    print(f"Question: {question}")
    print(f"Expected: {expected}")

    if top_rrf is not None:
        print(f"Top RRF score: {top_rrf:.6f}")
    else:
        print("Top RRF score: None")

    print("\nAnswer:")
    print(result["answer"])

    print("\nSources:")

    if sources:
        for source in sources:
            print(
                f"File: {source['filename']} | "
                f"Page: {source['page_number']} | "
                f"Chunk: {source['chunk_id']} | "
                f"RRF: {(source.get('rrf_score') or 0.0):.6f} | "
                f"Vector rank: {source.get('vector_rank')} | "
                f"Keyword rank: {source.get('keyword_rank')}"
            )
    else:
        print("No relevant sources found.")


print("\n" + "=" * 80)
print("RELEVANCE GATE TEST COMPLETE")
print("=" * 80)