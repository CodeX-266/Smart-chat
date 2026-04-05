import os
from cryptography.fernet import Fernet

KEY_FILE = "secret.key"

def generate_key():
    """Generates a key and saves it to a file if it doesn't already exist."""
    if not os.path.exists(KEY_FILE):
        key = Fernet.generate_key()
        with open(KEY_FILE, "wb") as key_file:
            key_file.write(key)
        print(f"[SECURITY] New encryption key generated and saved to {KEY_FILE}")
    else:
        print(f"[SECURITY] Using existing key from {KEY_FILE}")

def load_key():
    """Loads the key from the current directory named `secret.key`."""
    return open(KEY_FILE, "rb").read()

def encrypt_message(message: str, key: bytes) -> str:
    """Encrypts a plaintext string and returns the ciphertext (as a string)."""
    f = Fernet(key)
    # Encrypt expects bytes, returns bytes
    encrypted_bytes = f.encrypt(message.encode())
    return encrypted_bytes.decode() # Return as string for JSON serialization

def decrypt_message(ciphertext: str, key: bytes) -> str:
    """Decrypts a ciphertext string and returns the plaintext."""
    f = Fernet(key)
    # Decrypt expects bytes, returns bytes
    decrypted_bytes = f.decrypt(ciphertext.encode())
    return decrypted_bytes.decode()

if __name__ == "__main__":
    # Test block
    generate_key()
    k = load_key()
    original = "Secret message test"
    secret = encrypt_message(original, k)
    print(f"Original: {original}")
    print(f"Encrypted: {secret}")
    print(f"Decrypted: {decrypt_message(secret, k)}")
