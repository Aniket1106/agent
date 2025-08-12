import json
import os
import MySQLdb  # mysqlclient module
from dotenv import load_dotenv

load_dotenv()

MYSQL_CONNECTION = os.getenv("MYSQL_CONNECTION")  # host or IP
MYSQL_PORT = os.getenv("MYSQL_HOST")  # port as string, e.g., "3306"
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE")
MYSQL_USERNAME = os.getenv("MYSQL_USERNAME")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD")
TABLE_NAME = os.getenv("TABLE_NAME")


def connect_to_db():
    try:
        conn = MySQLdb.connect(
            host=MYSQL_CONNECTION if MYSQL_CONNECTION else "localhost",
            port=int(MYSQL_PORT) if MYSQL_PORT else 3306,
            user=MYSQL_USERNAME,
            passwd=MYSQL_PASSWORD,
            db=MYSQL_DATABASE,
            charset='utf8mb4'
        )
        print("✅ Connected to database:", MYSQL_DATABASE)
        return conn
    except MySQLdb.Error as e:
        print("❌ Connection error:", e)
        return None


def fetch_columns(connection, table_name):
    cursor = connection.cursor()
    query = """
        SELECT COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s
    """
    cursor.execute(query, (MYSQL_DATABASE, table_name))
    columns = [row[0] for row in cursor.fetchall()]
    cursor.close()
    return {table_name: columns}


def save_to_json(data, filename="table_columns.json"):
    with open(filename, "w") as f:
        json.dump(data, f, indent=4)


 # Default path to your JSON file
JSON_FILE_PATH = os.path.join(os.path.dirname(__file__), "table_columns.json")

def load_table_columns(json_path=JSON_FILE_PATH):
    """
    Load the JSON containing table columns.

    Args:
        json_path (str): Path to the JSON file.

    Returns:
        dict: Parsed JSON content.
    """
    if not os.path.exists(json_path):
        raise FileNotFoundError(f"JSON file not found at {json_path}")

    with open(json_path, "r") as f:
        return json.load(f)


if __name__ == "__main__":
    conn = connect_to_db()
    if conn:
        table_columns = fetch_columns(conn, TABLE_NAME)
        save_to_json(table_columns)

        print("\n📦 Table Columns JSON:\n")
        print(json.dumps(table_columns, indent=4))

        conn.close()
