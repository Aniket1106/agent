import base64
import json
from Crypto.Cipher import AES
import os
from dotenv import load_dotenv

load_dotenv()

# Load and validate secret key and IV
SECRET_KEY = os.getenv("ENCRYPTION_KEY")
IV = os.getenv("ENCRYPTION_IV")

if not SECRET_KEY or not IV:
    raise ValueError("ENCRYPTION_KEY and ENCRYPTION_IV must be set in environment")
# Get secret key and IV from environment variables

# Padding function for AES (PKCS7)
def _unpad(s):
    return s[:-ord(s[len(s) - 1:])]

def decrypt_user_data(encrypted_data_base64: str) -> dict:
    try:
        # Decode from Base64
        encrypted_data = base64.b64decode(encrypted_data_base64)
        cipher = AES.new(SECRET_KEY, AES.MODE_CBC, IV)
        decrypted = cipher.decrypt(encrypted_data)
        decrypted_json = _unpad(decrypted).decode("utf-8")
        return json.loads(decrypted_json)
    except Exception as e:
        raise ValueError(f"Decryption failed: {e}")
