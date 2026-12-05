"""把 fixtures/episodes.json 灌进库（只用于本机演示与联调，虚构数据）。

用法：
    python scripts/seed_demo.py                       # 用 PODCAST_DATABASE_URL
    python scripts/seed_demo.py --database-url sqlite:///./var/demo.db
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db import build_engine, build_session_factory, create_all, drop_all  # noqa: E402
from app.models import (  # noqa: E402
    PodcastChapter,
    PodcastEpisode,
    PodcastExternalLink,
    PodcastGuest,
)

ORG_ID = uuid.UUID("00000000-0000-4000-8000-00000000a001")
SITE_ID = uuid.UUID("00000000-0000-4000-8000-00000000b001")


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def seed(
    database_url: str,
    fixtures: Path,
    *,
    reset: bool = True,
    create_schema: bool = True,
) -> int:
    engine = build_engine(database_url)
    if create_schema:
        if reset:
            drop_all(engine)
        create_all(engine)
    factory = build_session_factory(engine)
    episodes = json.loads(fixtures.read_text(encoding="utf-8"))["episodes"]

    with factory() as session:
        for item in episodes:
            episode = PodcastEpisode(
                org_id=ORG_ID,
                site_id=SITE_ID,
                slug=item["slug"],
                title=item["title"],
                subtitle=item.get("subtitle"),
                cover_url=item.get("cover_url"),
                channel_id=item["channel_id"],
                channel_name=item["channel_name"],
                duration_sec=item.get("duration_sec", 0),
                published_at=_dt(item.get("published_at")),
                status=item["status"],
                summary_markdown=item.get("summary_markdown", ""),
                disclosure_text=item.get("disclosure_text", ""),
                play_mode=item.get("play_mode", "self_hosted"),
                stream_object_key=item.get("stream_object_key"),
                embed_platform=item.get("embed_platform"),
                embed_url=item.get("embed_url"),
            )
            session.add(episode)
            session.flush()
            for chapter in item.get("chapters", []):
                session.add(
                    PodcastChapter(
                        org_id=ORG_ID,
                        site_id=SITE_ID,
                        episode_id=episode.id,
                        start_sec=chapter["start_sec"],
                        title=chapter["title"],
                        position=chapter.get("position", 0),
                    )
                )
            for guest in item.get("guests", []):
                session.add(
                    PodcastGuest(
                        org_id=ORG_ID,
                        site_id=SITE_ID,
                        episode_id=episode.id,
                        company_id=guest.get("company_id"),
                        display_name=guest["display_name"],
                        job_title=guest.get("job_title"),
                        role=guest.get("role"),
                        position=guest.get("position", 0),
                    )
                )
            for link in item.get("external_links", []):
                session.add(
                    PodcastExternalLink(
                        org_id=ORG_ID,
                        site_id=SITE_ID,
                        episode_id=episode.id,
                        platform=link["platform"],
                        url=link["url"],
                        position=link.get("position", 0),
                    )
                )
        session.commit()
    engine.dispose()
    return len(episodes)


def main() -> int:
    parser = argparse.ArgumentParser(description="灌演示数据（虚构）")
    parser.add_argument(
        "--database-url",
        default=os.environ.get("PODCAST_DATABASE_URL", "sqlite:///./var/podcast.db"),
    )
    parser.add_argument("--fixtures", default=str(ROOT / "fixtures" / "episodes.json"))
    parser.add_argument("--keep", action="store_true", help="不清库，追加（重复 slug 会报错）")
    args = parser.parse_args()

    count = seed(args.database_url, Path(args.fixtures), reset=not args.keep)
    print(f"seeded {count} episodes -> {args.database_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
