# services/query_utils.py
"""Pure functions for building video query filters and sorts."""
from __future__ import annotations

from models import Video


GB = 1073741824


def apply_scope_filter(query, scope: str, values: set):
    """Add WHERE clauses for the given scope and selected values."""
    if not values:
        return query

    if scope == "女优":
        from models import Actress
        return query.filter(Video.actresses.any(Actress.name.in_(values)))

    if scope == "标签":
        from models import Tag as TagModel
        return query.filter(Video.tags.any(TagModel.tag_name.in_(values)))

    if scope == "解析度":
        conditions = []
        for v in values:
            if v == "4K":
                conditions.append(Video.height >= 2160)
            elif v == "1080p":
                conditions.append((Video.height >= 1080) & (Video.height < 2160))
            elif v == "720p":
                conditions.append((Video.height >= 720) & (Video.height < 1080))
            elif v == "SD":
                conditions.append(Video.height < 720)
        if conditions:
            from sqlalchemy import or_
            return query.filter(or_(*conditions))
        return query

    if scope == "档案大小":
        conditions = []
        for v in values:
            if v == "< 1 GB":
                conditions.append(Video.file_size < GB)
            elif v == "1-5 GB":
                conditions.append((Video.file_size >= GB) & (Video.file_size < 5 * GB))
            elif v == "5-10 GB":
                conditions.append((Video.file_size >= 5 * GB) & (Video.file_size < 10 * GB))
            elif v == "> 10 GB":
                conditions.append(Video.file_size > 10 * GB)
        if conditions:
            from sqlalchemy import or_
            return query.filter(or_(*conditions))
        return query

    return query


def apply_sort(query, sort_by: str):
    """Add ORDER BY clause for the given sort option."""
    if sort_by == "文件大小":
        return query.order_by(Video.file_size.desc())
    if sort_by == "时长":
        return query.order_by(Video.duration.desc())
    if sort_by == "日期最旧":
        return query.order_by(Video.created_at.asc())
    if sort_by == "名称 A-Z":
        return query.order_by(Video.file_name.asc())
    return query.order_by(Video.created_at.desc())
