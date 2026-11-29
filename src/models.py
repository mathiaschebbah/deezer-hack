from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class Call(Base):
    __tablename__ = 'calls'
    __table_args__ = (Index('calls_acc_ep', 'account', 'endpoint'),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    account: Mapped[str | None] = mapped_column(Text)
    endpoint: Mapped[str | None] = mapped_column(Text)
    variant: Mapped[str | None] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    variables: Mapped[str | None] = mapped_column(Text)
    query: Mapped[str | None] = mapped_column(Text)
    http: Mapped[int | None] = mapped_column(Integer)
    ok: Mapped[int | None] = mapped_column(Integer)
    errors: Mapped[str | None] = mapped_column(Text)
    cost: Mapped[str | None] = mapped_column(Text)
    ms: Mapped[int | None] = mapped_column(Integer)
    at: Mapped[str | None] = mapped_column(Text)


class Raw(Base):
    __tablename__ = 'raw'
    __table_args__ = (Index('raw_acc_ep', 'account', 'endpoint'),)
    call_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    account: Mapped[str | None] = mapped_column(Text)
    endpoint: Mapped[str | None] = mapped_column(Text)
    variant: Mapped[str | None] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    data: Mapped[str | None] = mapped_column(Text)


class Entity(Base):
    __tablename__ = 'entities'
    __table_args__ = (Index('ent_type', 'type'),)
    type: Mapped[str] = mapped_column(Text, primary_key=True)
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    data: Mapped[str | None] = mapped_column(Text)
    accounts: Mapped[str | None] = mapped_column(Text)


class Relation(Base):
    __tablename__ = 'relations'
    __table_args__ = (Index('rel_child', 'child_type', 'child_id'), Index('rel_rel', 'account', 'relation'),
                      Index('rel_parent', 'parent_id'))
    account: Mapped[str] = mapped_column(Text, primary_key=True)
    relation: Mapped[str] = mapped_column(Text, primary_key=True)
    parent_type: Mapped[str | None] = mapped_column(Text)
    parent_id: Mapped[str] = mapped_column(Text, primary_key=True)
    child_type: Mapped[str] = mapped_column(Text, primary_key=True)
    child_id: Mapped[str] = mapped_column(Text, primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    meta: Mapped[str | None] = mapped_column(Text)


class EndpointStatus(Base):
    __tablename__ = 'endpoint_status'
    account: Mapped[str] = mapped_column(Text, primary_key=True)
    endpoint: Mapped[str] = mapped_column(Text, primary_key=True)
    variant: Mapped[str] = mapped_column(Text, primary_key=True)
    ok: Mapped[int | None] = mapped_column(Integer)
    depth: Mapped[int | None] = mapped_column(Integer)
    pages: Mapped[int | None] = mapped_column(Integer)
    items: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)


class SimpleAlbum(Base):
    __tablename__ = 'simple_album'
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    data: Mapped[str | None] = mapped_column(Text)


class Lyrics(Base):
    __tablename__ = 'lyrics'
    track_id: Mapped[str] = mapped_column(Text, primary_key=True)
    lyrics_id: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str | None] = mapped_column(Text)
    synchronized_lines: Mapped[str | None] = mapped_column(Text)
    word_by_word: Mapped[str | None] = mapped_column(Text)
    writers: Mapped[str | None] = mapped_column(Text)
    copyright: Mapped[str | None] = mapped_column(Text)
    licence: Mapped[str | None] = mapped_column(Text)


class SchemaIndex(Base):
    __tablename__ = 'schema_index'
    kind: Mapped[str] = mapped_column(Text, primary_key=True)
    parent: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text, primary_key=True)
    args: Mapped[str | None] = mapped_column(Text)
    type: Mapped[str | None] = mapped_column(Text)
    deprecated: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)


class Generation(Base):
    __tablename__ = 'generations'
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    status: Mapped[str] = mapped_column(Text, default='running')
    model: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    cost_usd: Mapped[float | None]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CtaAction(Base):
    __tablename__ = 'cta_actions'
    generation_id: Mapped[int] = mapped_column(ForeignKey('generations.id', ondelete='CASCADE'), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    kind: Mapped[str] = mapped_column(Text)
    result: Mapped[dict] = mapped_column(JSONB)
    done_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
