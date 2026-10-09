"""Generate a PBKDF2 password hash for AUTH_USERS_JSON configuration."""

import getpass

from app.auth.security import hash_password

if __name__ == "__main__":
    print(hash_password(getpass.getpass("Password (12+ characters): ")))
