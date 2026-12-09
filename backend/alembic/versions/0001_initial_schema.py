"""initial schema"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


# Keep these types local so future ORM changes cannot alter revision 0001.
json_data = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
big_id = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade():
    op.create_table(
        "crawl_batches",
        sa.Column("id", big_id, nullable=False),
        sa.Column("batch_key", sa.String(length=32), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="running", nullable=False),
        sa.Column("platform_stats", json_data, server_default="{}", nullable=False),
        sa.Column("ai_stats", json_data, server_default="{}", nullable=False),
        sa.Column("digest_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("batch_key"),
    )
    op.create_table(
        "niches",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("positive_rules", sa.Text(), nullable=False),
        sa.Column("negative_rules", sa.Text(), nullable=False),
        sa.Column("platform_keywords", json_data, server_default="{}", nullable=False),
        sa.Column(
            "platform_floor_we",
            json_data,
            server_default='{"douyin": 1500, "xiaohongshu": 400, "wechat_channels": 300, "tiktok": 2000}',
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug"),
    )
    op.create_table(
        "contents",
        sa.Column("id", big_id, nullable=False),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("content_id", sa.String(length=128), nullable=False),
        sa.Column("content_type", sa.String(length=24), server_default="video", nullable=False),
        sa.Column("creator_uid", sa.String(length=128), nullable=False),
        sa.Column("creator_nickname", sa.String(length=128), nullable=True),
        sa.Column("source_type", sa.String(length=24), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("body_text", sa.Text(), nullable=True),
        sa.Column("hashtags", json_data, server_default="[]", nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("origin_url", sa.Text(), nullable=True),
        sa.Column("cover_oss_url", sa.Text(), nullable=True),
        sa.Column("media_oss_urls", json_data, server_default="[]", nullable=False),
        sa.Column("asr_transcript", sa.Text(), nullable=True),
        sa.Column("ai_status", sa.String(length=24), server_default="pending", nullable=False),
        sa.Column("ai_reject_reason", sa.Text(), nullable=True),
        sa.Column("ai_product_type", sa.String(length=100), nullable=True),
        sa.Column("ai_selling_points", json_data, server_default="[]", nullable=False),
        sa.Column("ai_visual_hook", sa.Text(), nullable=True),
        sa.Column("ai_target_scene", sa.Text(), nullable=True),
        sa.Column("ai_summary", sa.Text(), nullable=True),
        sa.Column("ai_tags", json_data, server_default="[]", nullable=False),
        sa.Column("ai_analyzed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("latest_batch_id", big_id, nullable=True),
        sa.Column(
            "latest_we", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False
        ),
        sa.Column(
            "latest_velocity", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False
        ),
        sa.Column(
            "latest_norm_score",
            sa.Numeric(precision=6, scale=2),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "latest_outlier", sa.Numeric(precision=10, scale=2), server_default="0", nullable=False
        ),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["latest_batch_id"],
            ["crawl_batches.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("platform", "content_id"),
    )
    op.create_table(
        "seed_creators",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("niche_id", sa.Integer(), nullable=False),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("creator_uid", sa.String(length=128), nullable=False),
        sa.Column("nickname", sa.String(length=128), nullable=True),
        sa.Column("avatar_oss_url", sa.Text(), nullable=True),
        sa.Column("profile_url", sa.Text(), nullable=True),
        sa.Column("follower_count", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column(
            "median_we", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False
        ),
        sa.Column("median_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="active", nullable=False),
        sa.Column("discovered_from", sa.String(length=32), server_default="manual", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["niche_id"], ["niches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("platform", "creator_uid", "niche_id"),
    )
    op.create_index("idx_seed_creators_lookup", "seed_creators", ["platform", "status", "niche_id"])

    op.create_table(
        "content_niches",
        sa.Column("content_pk_id", big_id, nullable=False),
        sa.Column("niche_id", sa.Integer(), nullable=False),
        sa.Column("match_source", sa.String(length=24), server_default="crawl", nullable=False),
        sa.Column(
            "confidence", sa.Numeric(precision=4, scale=2), server_default="1.00", nullable=False
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["content_pk_id"], ["contents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["niche_id"], ["niches.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("content_pk_id", "niche_id"),
    )
    op.create_index("idx_content_niches_niche", "content_niches", ["niche_id", "content_pk_id"])

    op.create_table(
        "content_snapshots",
        sa.Column("id", big_id, nullable=False),
        sa.Column("content_pk_id", big_id, nullable=False),
        sa.Column("batch_id", big_id, nullable=False),
        sa.Column(
            "captured_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("likes", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("comments", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("collects", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("shares", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("plays", sa.BigInteger(), nullable=True),
        sa.Column("weighted_engagement", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column(
            "delta_we_12h", sa.Numeric(precision=14, scale=2), server_default="0", nullable=False
        ),
        sa.Column(
            "velocity_per_hour",
            sa.Numeric(precision=14, scale=2),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "norm_velocity_score",
            sa.Numeric(precision=6, scale=2),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "outlier_score", sa.Numeric(precision=10, scale=2), server_default="0", nullable=False
        ),
        sa.ForeignKeyConstraint(["batch_id"], ["crawl_batches.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["content_pk_id"], ["contents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("content_pk_id", "batch_id"),
    )
    op.create_table(
        "team_annotations",
        sa.Column("id", big_id, nullable=False),
        sa.Column("content_pk_id", big_id, nullable=False),
        sa.Column("status", sa.String(length=24), server_default="new", nullable=False),
        sa.Column("assignee", sa.String(length=64), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("updated_by", sa.String(length=64), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["content_pk_id"], ["contents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("content_pk_id"),
    )

    op.create_index(
        "idx_contents_board_main",
        "contents",
        ["ai_status", sa.text("published_at DESC"), sa.text("latest_norm_score DESC")],
    )
    op.create_index(
        "idx_contents_platform_outlier",
        "contents",
        ["platform", "ai_status", sa.text("latest_outlier DESC")],
    )
    op.create_index(
        "idx_snapshots_batch",
        "content_snapshots",
        ["batch_id", sa.text("norm_velocity_score DESC")],
    )


def downgrade():
    op.drop_index("idx_snapshots_batch", table_name="content_snapshots")
    op.drop_index("idx_contents_platform_outlier", table_name="contents")
    op.drop_index("idx_contents_board_main", table_name="contents")
    op.drop_table("team_annotations")
    op.drop_table("content_snapshots")
    op.drop_index("idx_content_niches_niche", table_name="content_niches")

    op.drop_table("content_niches")
    op.drop_index("idx_seed_creators_lookup", table_name="seed_creators")

    op.drop_table("seed_creators")
    op.drop_table("contents")
    op.drop_table("niches")
    op.drop_table("crawl_batches")
