from collections import Counter

from sqlalchemy import create_engine, text, inspect
from sqlalchemy.orm import sessionmaker, Session
from app.infrastructure.config.settings import get_settings
from app.shared.infrastructure.database.models import (
    Base,
    NUMERAR_USUARIOS_POSTGRES,
    NUMERAR_USUARIOS_SQLITE,
)

settings = get_settings()

engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False} if "sqlite" in settings.database_url else {},
    pool_pre_ping=True,
    echo=settings.app_debug
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base.metadata.create_all(bind=engine)


def _agregar_fechas_usuarios(conn) -> None:
    """
    Agrega a users las fechas legibles (UTC) y completa las filas existentes:
    fecha_hora_creacion desde createdAt, y ultima_conexion desde lastLogin o, si no hay,
    desde el último tramo de user_connection_logs. Solo corre si falta alguna columna.
    """
    inspector = inspect(conn)
    if not inspector.has_table("users"):
        return
    existentes = {c["name"] for c in inspector.get_columns("users")}
    if {"fecha_hora_creacion", "ultima_conexion"} <= existentes:
        return

    ultimo_login = '"lastLogin"'
    if inspector.has_table("user_connection_logs"):
        ultimo_login = (
            'COALESCE("lastLogin", (SELECT MAX(l.inicio_ms) FROM user_connection_logs l '
            'WHERE l.user_id = users.id))'
        )

    if conn.dialect.name == "postgresql":
        tipo, si_falta, a_fecha = "TIMESTAMP WITH TIME ZONE", "IF NOT EXISTS ", "to_timestamp({} / 1000.0)"
    else:
        # SQLite no permite agregar columnas NOT NULL con default no constante: queda nullable
        # y el valor lo pone el modelo. El '000' completa los microsegundos que espera SQLAlchemy.
        tipo, si_falta = "DATETIME", ""
        a_fecha = "strftime('%Y-%m-%d %H:%M:%f', {} / 1000.0, 'unixepoch') || '000'"

    for nombre in ("fecha_hora_creacion", "ultima_conexion"):
        if nombre not in existentes:
            conn.execute(text(f"ALTER TABLE users ADD COLUMN {si_falta}{nombre} {tipo}"))

    creacion = a_fecha.format('"createdAt"')
    conn.execute(text(f"UPDATE users SET fecha_hora_creacion = {creacion} WHERE fecha_hora_creacion IS NULL"))
    conn.execute(text(
        f"UPDATE users SET ultima_conexion = {a_fecha.format(ultimo_login)} WHERE ultima_conexion IS NULL"
    ))

    if conn.dialect.name == "postgresql":
        conn.execute(text(
            "ALTER TABLE users ALTER COLUMN fecha_hora_creacion SET DEFAULT now(), "
            "ALTER COLUMN fecha_hora_creacion SET NOT NULL"
        ))


def _falta_columna(conn, tabla: str, columna: str) -> bool:
    def falta() -> bool:
        inspector = inspect(conn)
        return inspector.has_table(tabla) and columna not in {c["name"] for c in inspector.get_columns(tabla)}

    if not falta():
        return False
    if conn.dialect.name == "postgresql":
        # Si arrancan varias instancias a la vez, migra una sola: las demás esperan y vuelven a mirar.
        conn.execute(text("SELECT pg_advisory_xact_lock(20261212)"))
        return falta()
    return True


def _agregar_numero_usuario(conn) -> None:
    """
    Agrega users."numeroDeUsuario" y numera a los existentes por orden de creación.
    Si la base todavía tiene el nombre anterior (numero_usuario), lo renombra y conserva los números.
    """
    if not _falta_columna(conn, "users", "numeroDeUsuario"):
        return
    es_postgres = conn.dialect.name == "postgresql"

    if "numero_usuario" in {c["name"] for c in inspect(conn).get_columns("users")}:
        if not es_postgres:
            conn.execute(text("DROP TRIGGER IF EXISTS numerar_usuario"))
        conn.execute(text("DROP INDEX IF EXISTS ix_users_numero_usuario"))
        conn.execute(text('ALTER TABLE users RENAME COLUMN numero_usuario TO "numeroDeUsuario"'))
        if es_postgres:
            conn.execute(text('ALTER TABLE users ALTER COLUMN "numeroDeUsuario" SET GENERATED ALWAYS'))
    else:
        conn.execute(text('ALTER TABLE users ADD COLUMN "numeroDeUsuario" INTEGER'))
        conn.execute(text(
            'UPDATE users SET "numeroDeUsuario" = (SELECT o.numero FROM '
            '(SELECT id, ROW_NUMBER() OVER (ORDER BY "createdAt", id) AS numero FROM users) o WHERE o.id = users.id)'
        ))
        if es_postgres:
            conn.execute(text(NUMERAR_USUARIOS_POSTGRES))
            conn.execute(text(
                "SELECT setval(pg_get_serial_sequence('users', 'numeroDeUsuario'), "
                'COALESCE(MAX("numeroDeUsuario"), 0) + 1, false) FROM users'
            ))

    conn.execute(text('CREATE UNIQUE INDEX "ix_users_numeroDeUsuario" ON users ("numeroDeUsuario")'))
    if not es_postgres:
        conn.execute(text(NUMERAR_USUARIOS_SQLITE))


def _vincular_scores_con_sesiones(conn) -> None:
    """
    Agrega scores.session_id y vincula los scores existentes con su partida. Al terminar una partida
    se guardan el mismo usuario, puntos y hora en ambas tablas: solo se vincula si la coincidencia
    es exacta y única. El resto queda en NULL.
    """
    if not _falta_columna(conn, "scores", "session_id"):
        return
    conn.execute(text(
        "ALTER TABLE scores ADD COLUMN session_id VARCHAR(26) REFERENCES game_sessions(id) ON DELETE RESTRICT"
    ))
    pares = conn.execute(text(
        'SELECT sc.id, gs.id FROM scores sc JOIN game_sessions gs ON gs.user_id = sc.user_id '
        'AND gs.puntos_totales = sc.puntos AND gs."terminadaAt" = sc.fecha WHERE gs.estado = \'terminada\''
    )).fetchall()
    por_score = Counter(score_id for score_id, _ in pares)
    por_sesion = Counter(session_id for _, session_id in pares)
    unicos = [
        {"score_id": score_id, "session_id": session_id} for score_id, session_id in pares
        if por_score[score_id] == 1 and por_sesion[session_id] == 1
    ]
    if unicos:
        conn.execute(text("UPDATE scores SET session_id = :session_id WHERE id = :score_id"), unicos)
    conn.execute(text("CREATE UNIQUE INDEX ix_scores_session_id ON scores (session_id)"))


def _agregar_columnas_faltantes(engine) -> None:
    """
    create_all no agrega columnas a tablas existentes. Agrega las columnas
    nuevas de game_sessions y game_results (aditivo), en SQLite y en PostgreSQL.
    Las columnas NOT NULL llevan DEFAULT 0 porque SQLite lo exige para ALTER ADD COLUMN.
    """
    if engine.dialect.name not in ("sqlite", "postgresql"):
        return

    columnas_por_tabla = {
        "user_connection_logs": {"inicio_ms": "BIGINT", "fin_ms": "BIGINT"},
        "user_connection_logs": {"inicio_ms": "BIGINT", "fin_ms": "BIGINT"},
        "game_sessions": {
            "preguntas": "TEXT",
            "place_id": "INTEGER",
            "locale": "VARCHAR(20)",
            "streak_actual": "INTEGER NOT NULL DEFAULT 0",
            "streak_maximo": "INTEGER NOT NULL DEFAULT 0",
        },
        "game_results": {
            "session_id": "VARCHAR(26)",
            "bonus_racha": "INTEGER NOT NULL DEFAULT 0",
            "streak_en_respuesta": "INTEGER NOT NULL DEFAULT 0",
        },
    }
    with engine.begin() as conn:
        for tabla, columnas in columnas_por_tabla.items():
            if not inspect(conn).has_table(tabla):
                continue
            if engine.dialect.name == "sqlite":
                existentes = {fila[1] for fila in conn.execute(text(f"PRAGMA table_info({tabla})"))}
                for nombre, tipo in columnas.items():
                    if nombre not in existentes:
                        conn.execute(text(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}"))
            else:
                for nombre, tipo in columnas.items():
                    conn.execute(text(f"ALTER TABLE {tabla} ADD COLUMN IF NOT EXISTS {nombre} {tipo}"))

        _agregar_fechas_usuarios(conn)
        _agregar_numero_usuario(conn)
        _vincular_scores_con_sesiones(conn)


_agregar_columnas_faltantes(engine)


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()