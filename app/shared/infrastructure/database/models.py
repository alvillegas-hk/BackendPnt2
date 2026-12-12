from sqlalchemy import Column, String, Integer, BigInteger, Boolean, ForeignKey, DateTime, DDL, FetchedValue, Text, event, func
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship, validates
from datetime import datetime, timezone

Base = declarative_base()


def _ms_a_fecha(ms: int) -> datetime:
    """Convierte epoch en ms a fecha y hora en UTC."""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


class UserModel(Base):
    __tablename__ = "users"

    id = Column(String(26), primary_key=True)
    nombre = Column(String(100), nullable=False)
    apellido = Column(String(100), nullable=False)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(50), nullable=False, default="jugador")
    is_active = Column(Boolean, nullable=False, default=True)
    createdAt = Column(BigInteger, nullable=False)
    updatedAt = Column(BigInteger, nullable=False)
    lastLogin = Column(BigInteger, nullable=True)
    # Las mismas fechas en formato legible (UTC). Se completan solas a partir de createdAt y lastLogin.
    fecha_hora_creacion = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda ctx: _ms_a_fecha(ctx.get_current_parameters()["createdAt"]),
        server_default=func.now(),
    )
    ultima_conexion = Column(DateTime(timezone=True), nullable=True)
    # Número correlativo legible (1, 2, 3...). Lo asigna la base; la clave sigue siendo id.
    numeroDeUsuario = Column(Integer, server_default=FetchedValue(), unique=True, index=True)

    @validates("lastLogin")
    def _actualizar_ultima_conexion(self, _clave, valor):
        if valor is not None:
            self.ultima_conexion = _ms_a_fecha(valor)
        return valor

    scores = relationship("ScoreModel", back_populates="user", cascade="all, delete-orphan")
    game_results = relationship("GameResultModel", back_populates="user", cascade="all, delete-orphan")
    game_sessions = relationship("GameSessionModel", back_populates="user", cascade="all, delete-orphan")


# Cómo numera cada motor. SQLite no tiene identity fuera de la clave primaria, así que usa un trigger.
NUMERAR_USUARIOS_POSTGRES = (
    'ALTER TABLE users ALTER COLUMN "numeroDeUsuario" SET NOT NULL, '
    'ALTER COLUMN "numeroDeUsuario" ADD GENERATED ALWAYS AS IDENTITY'
)
NUMERAR_USUARIOS_SQLITE = (
    'CREATE TRIGGER IF NOT EXISTS numerar_usuario AFTER INSERT ON users WHEN NEW."numeroDeUsuario" IS NULL '
    'BEGIN UPDATE users SET "numeroDeUsuario" = (SELECT COALESCE(MAX("numeroDeUsuario"), 0) + 1 FROM users) '
    'WHERE id = NEW.id; END'
)
event.listen(UserModel.__table__, "after_create", DDL(NUMERAR_USUARIOS_POSTGRES).execute_if(dialect="postgresql"))
event.listen(UserModel.__table__, "after_create", DDL(NUMERAR_USUARIOS_SQLITE).execute_if(dialect="sqlite"))


class ScoreModel(Base):
    __tablename__ = "scores"

    id = Column(String(26), primary_key=True)
    user_id = Column(String(26), ForeignKey("users.id"), nullable=False, index=True)
    # Partida de la que salió el puntaje (una partida genera un solo score)
    session_id = Column(
        String(26), ForeignKey("game_sessions.id", ondelete="RESTRICT"), nullable=True, unique=True, index=True
    )
    puntos = Column(Integer, nullable=False)
    juego = Column(String(255), nullable=False)
    fecha = Column(BigInteger, nullable=False)
    createdAt = Column(BigInteger, nullable=False)

    user = relationship("UserModel", back_populates="scores")
    session = relationship("GameSessionModel")


class GameResultModel(Base):
    __tablename__ = "game_results"

    id = Column(String(26), primary_key=True)
    user_id = Column(String(26), ForeignKey("users.id"), nullable=False, index=True)
    session_id = Column(String(26), ForeignKey("game_sessions.id"), nullable=True, index=True)
    ave_id = Column(Integer, nullable=False)
    ave_nombre = Column(String(255), nullable=False)
    respuesta_usuario = Column(String(255), nullable=False)
    es_correcta = Column(Boolean, nullable=False)
    puntos_obtenidos = Column(Integer, nullable=False, default=0)
    bonus_racha = Column(Integer, nullable=False, default=0)  # Bonus por racha
    streak_en_respuesta = Column(Integer, nullable=False, default=0)  # Racha al momento de responder
    createdAt = Column(BigInteger, nullable=False)

    user = relationship("UserModel", back_populates="game_results")
    session = relationship("GameSessionModel", back_populates="results")


class GameSessionModel(Base):
    __tablename__ = "game_sessions"

    id = Column(String(26), primary_key=True)
    user_id = Column(String(26), ForeignKey("users.id"), nullable=False, index=True)
    puntos_totales = Column(Integer, nullable=False, default=0)
    total_intentos = Column(Integer, nullable=False, default=0)
    total_aciertos = Column(Integer, nullable=False, default=0)
    streak_actual = Column(Integer, nullable=False, default=0)  # Racha de respuestas correctas
    streak_maximo = Column(Integer, nullable=False, default=0)  # Racha máxima en la sesión
    estado = Column(String(50), nullable=False, default="activa")  # activa, terminada
    createdAt = Column(BigInteger, nullable=False)
    terminadaAt = Column(BigInteger, nullable=True)
    preguntas = Column(Text, nullable=True)  # Lote de 10 preguntas en JSON, incluye la respuesta correcta
    place_id = Column(Integer, nullable=True)
    locale = Column(String(20), nullable=True)

    user = relationship("UserModel", back_populates="game_sessions")
    results = relationship("GameResultModel", back_populates="session", cascade="all, delete-orphan")

class UserConnectionLogModel(Base):
    __tablename__ = "user_connection_logs"

    id = Column(String(26), primary_key=True)
    user_id = Column(String(26), ForeignKey("users.id"), nullable=False, index=True)
    inicio_ms = Column(BigInteger, nullable=True)
    fin_ms = Column(BigInteger, nullable=True)
    tiempo_conectado_ms = Column(Integer, nullable=False)
    createdAt = Column(BigInteger, nullable=False, index=True)  # epoch en segundos, igual que el resto de las tablas

    user = relationship("UserModel")
