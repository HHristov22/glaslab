import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import (
    URL,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    Table,
    UniqueConstraint,
    create_engine,
    func,
)
from sqlalchemy import Column as C
from sqlalchemy import String as S
from sqlalchemy.dialects.postgresql import JSONB

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
DATA = ROOT / "private"
url = URL.create(
    "postgresql+psycopg",
    username="glaslab",
    password=os.environ["POSTGRES_PASSWORD"],
    host="127.0.0.1",
    port=5433,
    database="glaslab",
)
db = create_engine(url, hide_parameters=True, pool_pre_ping=True)
schema = MetaData()


def table(name, *columns):
    return Table(
        name,
        schema,
        C("id", S, primary_key=True),
        *columns,
        C(
            "created",
            DateTime(timezone=True),
            server_default=func.now(),
            nullable=False,
        ),
    )


def owner():
    return C("voice_id", ForeignKey("voices.id", ondelete="CASCADE"), nullable=False)


voices = table(
    "voices",
    C("name", S, nullable=False),
    C("language", S),
    C("description", S),
    C("origin", S),
    C("active", S),
    C("avatar", S),
)
recordings = table(
    "recordings",
    owner(),
    C("prompt_id", S),
    C("display_text", S),
    C("spoken_text", S),
    C("normalized", S),
    C("duration", Float),
    C("issues", JSONB),
    C("accepted", Boolean),
    C("digest", S),
    C("original_hash", S),
    C("format", S),
    C("metrics", JSONB),
    UniqueConstraint("voice_id", "digest"),
)
datasets = table(
    "datasets", owner(), C("count", Integer), C("digest", S), C("members", JSONB)
)
jobs = table(
    "jobs",
    owner(),
    C("dataset_id", ForeignKey("datasets.id", ondelete="CASCADE")),
    C("base", S),
    C("device", S),
    C("epochs", Integer),
    C("batch_size", Integer),
    C("status", S),
    C("attempts", Integer, server_default="0"),
    C("error", S),
)
versions = table(
    "versions", owner(), C("revision", S, unique=True), C("approved", Boolean)
)
ratings = table(
    "ratings",
    C("revision", S),
    C("prompt_id", S),
    C("naturalness", Integer),
    C("similarity", Integer),
    C("stress", Integer),
    C("clarity", Integer),
)

custom_prompts = table(
    "custom_prompts",
    owner(),
    C("display_text", S, nullable=False),
    C("spoken_text", S, nullable=False),
    C("split", S, nullable=False),
    C("canonical", S, nullable=False),
    UniqueConstraint("voice_id", "canonical"),
)

imports = table(
    "library_imports",
    C("target", Integer),
    C("status", S, nullable=False),
    C("job_id", S),
    C("error", S),
)
