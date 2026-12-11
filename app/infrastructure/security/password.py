import logging

import bcrypt

logger = logging.getLogger(__name__)


def hash_password(password: str) -> str:
    password_bytes = password.encode('utf-8')
    salt = bcrypt.gensalt(rounds=10)
    hashed = bcrypt.hashpw(password_bytes, salt)
    return hashed.decode('utf-8')


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not hashed_password:
        logger.error("El usuario no tiene un hash de contraseña guardado")
        return False

    plain_password_bytes = plain_password.encode('utf-8')
    hashed_password_bytes = hashed_password.encode('utf-8')
    try:
        return bcrypt.checkpw(plain_password_bytes, hashed_password_bytes)
    except ValueError as e:
        # Hash guardado que no es bcrypt, o contraseña de más de 72 bytes
        logger.error("No se pudo verificar la contraseña: %s", e)
        return False
