from motor.motor_asyncio import AsyncIOMotorClient
import json
import os

# Load your MongoDB URI and DB/collection from environment or config
MONGO_URI = os.getenv("MONGO_URI")  # e.g., "mongodb://localhost:27017"
MONGO_DB = os.getenv("MONGO_DB")
MONGO_COLLECTION = os.getenv("MONGO_COLLECTION")


async def connect_to_mongo(uri):
    client = AsyncIOMotorClient(uri)
    return client


async def fetch_collection_schema(client, db_name, collection_name, sample_size=100):
    db = client[db_name]
    collection = db[collection_name]

    # Sample documents
    cursor = collection.find({}, limit=sample_size)

    # To collect all unique fields
    fields = set()

    for doc in cursor:
        fields.update(flatten_keys(doc))

    # Convert set to sorted list
    fields_list = sorted(list(fields))

    return {collection_name: fields_list}


def flatten_keys(doc, parent_key=''):
    """
    Flatten nested dict keys, e.g., {"a": {"b": 1}} -> "a.b"
    """
    keys = set()
    for k, v in doc.items():
        full_key = f"{parent_key}.{k}" if parent_key else k
        keys.add(full_key)
        if isinstance(v, dict):
            keys.update(flatten_keys(v, full_key))
    return keys


def save_to_json(data, filename="mongo_collection_schema.json"):
    with open(filename, "w") as f:
        json.dump(data, f, indent=4)


if __name__ == "__main__":
    client = connect_to_mongo(MONGO_URI)
    schema = fetch_collection_schema(client, MONGO_DB, MONGO_COLLECTION)
    save_to_json(schema)
    print(json.dumps(schema, indent=4))
