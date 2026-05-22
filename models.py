from __future__ import annotations

import datetime
from sqlalchemy import (
    Column, Integer, String, Float, Boolean, DateTime, ForeignKey, Table, Text, create_engine
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# Association tables
video_actresses = Table(
    "video_actresses",
    Base.metadata,
    Column("video_id", Integer, ForeignKey("videos.id", ondelete="CASCADE"), primary_key=True),
    Column("actress_id", Integer, ForeignKey("actresses.id", ondelete="CASCADE"), primary_key=True),
)

video_tags = Table(
    "video_tags",
    Base.metadata,
    Column("video_id", Integer, ForeignKey("videos.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", Integer, ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[int] = mapped_column(primary_key=True)
    file_path: Mapped[str] = mapped_column(String(1024), unique=True, index=True)
    file_name: Mapped[str] = mapped_column(String(512))
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    file_hash: Mapped[str | None] = mapped_column(String(128), index=True)
    duration: Mapped[float | None] = mapped_column(Float)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    codec: Mapped[str | None] = mapped_column(String(64))
    bitrate: Mapped[int | None] = mapped_column(Integer)
    thumbnail_path: Mapped[str | None] = mapped_column(String(1024))

    # Metadata from scraping
    title: Mapped[str | None] = mapped_column(String(512))
    code_number: Mapped[str | None] = mapped_column(String(64), index=True)
    release_year: Mapped[int | None] = mapped_column(Integer)
    metadata_source: Mapped[str] = mapped_column(String(16), default="", server_default="")

    # Storage
    source_device_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("storage_devices.id"))
    source_device_serial: Mapped[str | None] = mapped_column(String(128), index=True)
    is_offline: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=datetime.datetime.utcnow)
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    # Relations
    source_device: Mapped[StorageDevice | None] = relationship("StorageDevice", back_populates="videos")
    actresses: Mapped[list[Actress]] = relationship("Actress", secondary=video_actresses, back_populates="videos", lazy="selectin")
    tags: Mapped[list[Tag]] = relationship("Tag", secondary=video_tags, back_populates="videos", lazy="selectin")

    def __repr__(self) -> str:
        return f"<Video(id={self.id}, name='{self.file_name}')>"


class Actress(Base):
    __tablename__ = "actresses"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(256), index=True, unique=True)
    name_jp: Mapped[str | None] = mapped_column(String(256))
    aliases: Mapped[str | None] = mapped_column(Text)
    thumbnail_url: Mapped[str | None] = mapped_column(String(1024))

    videos: Mapped[list[Video]] = relationship("Video", secondary=video_actresses, back_populates="actresses", lazy="selectin")

    def __repr__(self) -> str:
        return f"<Actress(id={self.id}, name='{self.name}')>"


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(primary_key=True)
    tag_name: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    category: Mapped[str | None] = mapped_column(String(64))  # genre / studio / series

    videos: Mapped[list[Video]] = relationship("Video", secondary=video_tags, back_populates="tags", lazy="selectin")

    def __repr__(self) -> str:
        return f"<Tag(id={self.id}, name='{self.tag_name}')>"


class StorageDevice(Base):
    __tablename__ = "storage_devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    volume_name: Mapped[str | None] = mapped_column(String(256))
    volume_serial: Mapped[str | None] = mapped_column(String(128))
    drive_letter: Mapped[str | None] = mapped_column(String(8))
    device_type: Mapped[str | None] = mapped_column(String(32))  # local / removable / network
    last_seen: Mapped[datetime.datetime | None] = mapped_column(DateTime)

    videos: Mapped[list[Video]] = relationship("Video", back_populates="source_device")

    def __repr__(self) -> str:
        return f"<StorageDevice(id={self.id}, name='{self.volume_name}')>"


class ScanDirectory(Base):
    __tablename__ = "scan_directories"

    id: Mapped[int] = mapped_column(primary_key=True)
    path: Mapped[str] = mapped_column(String(1024), unique=True)
    storage_device_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("storage_devices.id"))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class OperationLog(Base):
    __tablename__ = "operation_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    video_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("videos.id", ondelete="SET NULL"))
    operation: Mapped[str] = mapped_column(String(32))  # move / delete / rename
    old_path: Mapped[str | None] = mapped_column(String(1024))
    new_path: Mapped[str | None] = mapped_column(String(1024))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=datetime.datetime.utcnow)
