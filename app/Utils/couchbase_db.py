import os
import logging
from couchbase.cluster import Cluster, ClusterOptions
from couchbase.auth import PasswordAuthenticator
from couchbase.exceptions import CouchbaseException
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

COUCHBASE_CONN_STR = os.getenv("COUCHBASE_CONN_STR")      # e.g. couchbase://localhost
COUCHBASE_USERNAME = os.getenv("COUCHBASE_USERNAME")      # e.g. Administrator
COUCHBASE_PASSWORD = os.getenv("COUCHBASE_PASSWORD")      # e.g. password

# Global variables
cluster = None
convo_collection = None
message_collection = None

try:
    # Connect to Couchbase cluster
    auth = PasswordAuthenticator(COUCHBASE_USERNAME, COUCHBASE_PASSWORD)
    cluster = Cluster(COUCHBASE_CONN_STR, ClusterOptions(auth))
    

    # ---- Bucket 1: conversation ----
    convo_bucket = cluster.bucket("conversation")
  
    convo_scope = convo_bucket.scope("_default")  # or your actual scope
    convo_collection = convo_scope.collection("_default")  # or custom collection if any

    # ---- Bucket 2: conversation_message ----
    msg_bucket = cluster.bucket("conversation_history")
    
    msg_scope = msg_bucket.scope("_default")
    message_collection = msg_scope.collection("_default")

    logger.info("✅ Couchbase connected successfully — both buckets initialized")

except CouchbaseException as e:
    logger.error(f"❌ Couchbase connection failed: {e}")
except Exception as e:
    logger.exception(f"Unexpected error during Couchbase setup: {e}")
