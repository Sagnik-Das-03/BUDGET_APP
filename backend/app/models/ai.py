"""Chats with Ask, and what the local AI has learned."""
import json
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base


class ChatThread(Base):
    """One tab in the Ask page - a running conversation of question/answer
    exchanges, kept so history survives a page reload and old threads can be
    deleted individually rather than losing everything at once."""
    __tablename__ = "chat_threads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(120), default="New chat")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="thread", cascade="all, delete-orphan", order_by="ChatMessage.id",
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thread_id: Mapped[int] = mapped_column(ForeignKey("chat_threads.id"), nullable=False, index=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    duration_sec: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # The structured query actually extracted for this question (JSON) - kept
    # so a later thumbs-down has something concrete to correct, instead of
    # only the free-text question and answer.
    query_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # What was found, for the answer's card when the chat is opened again: the
    # figures, the chart's points and the exact search (JSON; no rows - the
    # card opens them on the Transactions page). Null for older answers.
    found_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    feedback: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # "up" / "down" / null
    feedback_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    thread: Mapped["ChatThread"] = relationship(back_populates="messages")

    @property
    def found(self) -> Optional[dict]:
        return json.loads(self.found_json) if self.found_json else None


class AskCorrection(Base):
    """A confirmed correction learned from a thumbs-down on an Ask answer -
    not model fine-tuning (not practical for a small local quantized model),
    but a growing memory of past mistakes: recent corrections are fed back
    into the extraction prompt for future questions as "don't repeat this"
    examples, which is the realistic form "learning from feedback" can take
    here."""
    __tablename__ = "ask_corrections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    wrong_query_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AiRule(Base):
    """What a word means in this profile (app/llm/rules.py), with the evidence
    its weight is worked out from."""
    __tablename__ = "ai_rules"
    __table_args__ = (UniqueConstraint("phrase", "category_id", name="uq_ai_rule"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phrase: Mapped[str] = mapped_column(String(80), nullable=False, index=True)  # rules.key() of the words
    text: Mapped[str] = mapped_column(String(80), nullable=False)  # as first written
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    model_right: Mapped[int] = mapped_column(Integer, default=0)
    model_wrong: Mapped[int] = mapped_column(Integer, default=0)
    data_right: Mapped[int] = mapped_column(Integer, default=0)  # transactions with these words in this category
    data_wrong: Mapped[int] = mapped_column(Integer, default=0)  # and in others
    said: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)  # the user's answer, which is final
    uses: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AiRound(Base):
    """One training round: how many of its words were understood without the
    model before it, and after."""
    __tablename__ = "ai_rounds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    words: Mapped[int] = mapped_column(Integer, nullable=False)
    before: Mapped[int] = mapped_column(Integer, nullable=False)
    after: Mapped[int] = mapped_column(Integer, nullable=False)
    seconds: Mapped[float] = mapped_column(Float, nullable=False)
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON, the words
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
