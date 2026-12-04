import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.database.connection import get_connection
from src.database.repository import (
    delete_document,
    find_document_by_hash,
    get_all_documents,
    insert_document,
)

TEST_HASH = "manual_repository_test_sha256_placeholder"
document_id = None

connection = get_connection()

try:
    cursor = connection.cursor()
    document_id = insert_document(
        cursor=cursor,
        filename="repository_test.pdf",
        file_path=str(PROJECT_ROOT / "repository_test.pdf"),
        file_type=".pdf",
        file_hash=TEST_HASH,
    )
    connection.commit()
    print("Inserted document ID:", document_id)

    found = find_document_by_hash(TEST_HASH)
    print("Found by hash:", found)

    all_docs = get_all_documents()
    print("Total documents in DB:", len(all_docs))

except Exception:
    connection.rollback()
    raise

finally:
    connection.close()
    if document_id is not None:
        deleted = delete_document(document_id)
        print("Cleaned up test document:", deleted)