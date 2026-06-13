import datetime
from sqlalchemy import (
    ARRAY,
    JSON,
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    text,
)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from config.settings import settings

Base = declarative_base()
engine = create_engine(
    settings.DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    connect_args={
        "options": "-c lock_timeout=10000 -c statement_timeout=1800000",
    },
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    Base.metadata.create_all(bind=engine)
    ensure_schema_updates()
    print("Tables created successfully.")


def ensure_schema_updates():
    """Apply idempotent schema updates not covered by create_all()."""
    Base.metadata.create_all(bind=engine)

    if engine.dialect.name != "postgresql":
        return

    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE video_transcripts ADD COLUMN IF NOT EXISTS normalized_text TEXT"))
        conn.execute(text("ALTER TABLE video_transcripts ADD COLUMN IF NOT EXISTS normalization_json JSON"))
        conn.execute(text("ALTER TABLE videos ADD COLUMN IF NOT EXISTS normalized_name VARCHAR(300)"))
        conn.execute(text("ALTER TABLE videos ADD COLUMN IF NOT EXISTS external_video_key_hint VARCHAR(100)"))
        conn.execute(text("ALTER TABLE videos ADD COLUMN IF NOT EXISTS source_dir VARCHAR(500)"))
        conn.execute(text("ALTER TABLE videos ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMP"))
        conn.execute(text("ALTER TABLE qianchuan_video_performance ADD COLUMN IF NOT EXISTS operation_score NUMERIC(10, 4)"))
        conn.execute(text("ALTER TABLE qianchuan_video_performance ADD COLUMN IF NOT EXISTS priority_band VARCHAR(20)"))
        conn.execute(text("ALTER TABLE qianchuan_video_performance ADD COLUMN IF NOT EXISTS total_basic_spend NUMERIC(15, 2)"))
        conn.execute(text("ALTER TABLE qianchuan_video_performance ADD COLUMN IF NOT EXISTS total_play_count BIGINT"))
        conn.execute(text("ALTER TABLE qianchuan_video_performance ADD COLUMN IF NOT EXISTS total_finish_count BIGINT"))
        conn.execute(text("ALTER TABLE qianchuan_video_performance ADD COLUMN IF NOT EXISTS avg_3s_play_rate NUMERIC(10, 4)"))
        conn.execute(text("ALTER TABLE qianchuan_video_performance ADD COLUMN IF NOT EXISTS avg_finish_rate NUMERIC(10, 4)"))
        conn.execute(text("ALTER TABLE qianchuan_video_performance ADD COLUMN IF NOT EXISTS avg_watch_duration NUMERIC(10, 4)"))
        conn.execute(text("ALTER TABLE qianchuan_video_performance ADD COLUMN IF NOT EXISTS raw_operation_score NUMERIC(10, 4)"))
        conn.execute(text("ALTER TABLE qianchuan_video_performance ADD COLUMN IF NOT EXISTS score_calibration_multiplier NUMERIC(10, 4)"))
        conn.execute(text("ALTER TABLE qianchuan_video_performance ADD COLUMN IF NOT EXISTS metric_coverage VARCHAR(20)"))
        conn.execute(text("ALTER TABLE qianchuan_video_performance ADD COLUMN IF NOT EXISTS scoring_detail_json JSON"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_videos_normalized_name ON videos (normalized_name)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_videos_external_video_key_hint ON videos (external_video_key_hint)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_qc_performance_operation_score ON qianchuan_video_performance (operation_score)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_qc_assessments_primary_label ON qianchuan_material_assessments (primary_assessment_label)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_qc_learning_samples_role ON qianchuan_video_learning_samples (learning_role)"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_qc_learning_samples_priority ON qianchuan_video_learning_samples (learning_priority_score)"))


class Video(Base):
    __tablename__ = "videos"
    video_id = Column(Integer, primary_key=True, autoincrement=True)
    file_path = Column(String(500), nullable=False)
    file_name = Column(String(200), nullable=False)
    duration = Column(Integer, nullable=True)
    resolution = Column(String(20), nullable=True)
    upload_time = Column(DateTime, default=datetime.datetime.utcnow)
    is_analyzed = Column(Boolean, default=False)
    analyzed_at = Column(DateTime, nullable=True)
    normalized_name = Column(String(300), nullable=True)
    external_video_key_hint = Column(String(100), nullable=True)
    source_dir = Column(String(500), nullable=True)
    last_seen_at = Column(DateTime, nullable=True)
    content = relationship("VideoContent", back_populates="video")
    qianchuan_data = relationship("QianchuanData", back_populates="video")
    qianchuan_links = relationship("QianchuanVideoLink", back_populates="video")
    qianchuan_performance = relationship("QianchuanVideoPerformance", back_populates="video")
    scenes = relationship("VideoScene", back_populates="video")
    frames = relationship("VideoFrame", back_populates="video")
    transcripts = relationship("VideoTranscript", back_populates="video")
    multimodal_analyses = relationship("VideoMultimodalAnalysis", back_populates="video")
    def __repr__(self): return f"<Video {self.file_name}>"


class VideoContent(Base):
    __tablename__ = "video_contents"
    content_id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("videos.video_id"), nullable=False)
    full_transcript = Column(Text, nullable=True)
    script_structure = Column(JSON, nullable=True)
    key_phrases = Column(ARRAY(String), nullable=True)
    pain_points = Column(Text, nullable=True)
    selling_points = Column(Text, nullable=True)
    tone_style = Column(String(100), nullable=True)
    hook_quality = Column(Integer, nullable=True)
    video = relationship("Video", back_populates="content")
    def __repr__(self): return f"<VC {self.video_id}>"


class VideoScene(Base):
    __tablename__ = "video_scenes"
    scene_id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("videos.video_id"), nullable=False)
    scene_index = Column(Integer, nullable=False)
    start_time = Column(Float, nullable=False)
    end_time = Column(Float, nullable=False)
    duration = Column(Float, nullable=True)
    key_frame_path = Column(String(500), nullable=True)
    detector = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    video = relationship("Video", back_populates="scenes")
    frames = relationship("VideoFrame", back_populates="scene")
    ocr_results = relationship("VideoOCRResult", back_populates="scene")
    def __repr__(self): return f"<Scene {self.video_id}:{self.scene_index}>"


class VideoFrame(Base):
    __tablename__ = "video_frames"
    frame_id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("videos.video_id"), nullable=False)
    scene_id = Column(Integer, ForeignKey("video_scenes.scene_id"), nullable=True)
    frame_index = Column(Integer, nullable=False)
    frame_time = Column(Float, nullable=False)
    frame_path = Column(String(500), nullable=False)
    frame_type = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    video = relationship("Video", back_populates="frames")
    scene = relationship("VideoScene", back_populates="frames")
    ocr_results = relationship("VideoOCRResult", back_populates="frame")
    def __repr__(self): return f"<Frame {self.video_id}:{self.frame_index}>"


class VideoOCRResult(Base):
    __tablename__ = "video_ocr_results"
    ocr_id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("videos.video_id"), nullable=False)
    scene_id = Column(Integer, ForeignKey("video_scenes.scene_id"), nullable=True)
    frame_id = Column(Integer, ForeignKey("video_frames.frame_id"), nullable=True)
    ocr_text = Column(Text, nullable=True)
    ocr_blocks_json = Column(JSON, nullable=True)
    engine = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    video = relationship("Video")
    scene = relationship("VideoScene", back_populates="ocr_results")
    frame = relationship("VideoFrame", back_populates="ocr_results")
    def __repr__(self): return f"<OCR {self.video_id}:{self.frame_id}>"


class VideoTranscript(Base):
    __tablename__ = "video_transcripts"
    transcript_id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("videos.video_id"), nullable=False)
    full_text = Column(Text, nullable=True)
    normalized_text = Column(Text, nullable=True)
    segments_json = Column(JSON, nullable=True)
    normalization_json = Column(JSON, nullable=True)
    language = Column(String(50), nullable=True)
    model_name = Column(String(100), nullable=True)
    audio_path = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    video = relationship("Video", back_populates="transcripts")
    def __repr__(self): return f"<Transcript {self.video_id}>"


class VideoMultimodalAnalysis(Base):
    __tablename__ = "video_multimodal_analysis"
    analysis_id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("videos.video_id"), nullable=False)
    model_name = Column(String(100), nullable=False)
    scene_summary = Column(Text, nullable=True)
    product_name = Column(String(200), nullable=True)
    product_category = Column(String(200), nullable=True)
    target_audience = Column(Text, nullable=True)
    visual_selling_points = Column(ARRAY(String), nullable=True)
    spoken_selling_points = Column(ARRAY(String), nullable=True)
    ocr_selling_points = Column(ARRAY(String), nullable=True)
    combined_selling_points = Column(ARRAY(String), nullable=True)
    pain_points = Column(ARRAY(String), nullable=True)
    script_structure_json = Column(JSON, nullable=True)
    tone_style = Column(String(100), nullable=True)
    hook_quality = Column(Integer, nullable=True)
    replication_strategy_json = Column(JSON, nullable=True)
    frame_paths = Column(ARRAY(String), nullable=True)
    raw_response_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    video = relationship("Video", back_populates="multimodal_analyses")
    def __repr__(self): return f"<MMA {self.video_id}:{self.analysis_id}>"

class QianchuanData(Base):
    __tablename__ = "qianchuan_data"
    data_id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("videos.video_id"), nullable=False)
    spend = Column(Numeric(15, 2), nullable=True)
    impressions = Column(BigInteger, nullable=True)
    clicks = Column(BigInteger, nullable=True)
    ctr = Column(Numeric(10, 4), nullable=True)
    conversions = Column(BigInteger, nullable=True)
    cvr = Column(Numeric(10, 4), nullable=True)
    roas = Column(Numeric(10, 4), nullable=True)
    report_date = Column(DateTime, nullable=True)
    video = relationship("Video", back_populates="qianchuan_data")
    def __repr__(self): return f"<QCD {self.video_id}>"


class QianchuanAccount(Base):
    __tablename__ = "qianchuan_accounts"
    account_id = Column(Integer, primary_key=True, autoincrement=True)
    advertiser_id = Column(String(100), nullable=False, unique=True, index=True)
    account_name = Column(String(200), nullable=True)
    auth_status = Column(String(50), nullable=True)
    last_sync_at = Column(DateTime, nullable=True)
    raw_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    def __repr__(self): return f"<QianchuanAccount {self.advertiser_id}>"


class QianchuanMaterial(Base):
    __tablename__ = "qianchuan_materials"
    material_row_id = Column(Integer, primary_key=True, autoincrement=True)
    advertiser_id = Column(String(100), nullable=False)
    qianchuan_video_key = Column(String(100), nullable=False)
    material_id = Column(String(100), nullable=True)
    aweme_item_id = Column(String(100), nullable=True)
    material_name = Column(String(500), nullable=True)
    normalized_material_name = Column(String(500), nullable=True)
    material_type = Column(String(50), nullable=True)
    cover_url = Column(String(1000), nullable=True)
    raw_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("advertiser_id", "qianchuan_video_key", name="uq_qc_material_advertiser_video_key"),
        Index("ix_qc_materials_name", "normalized_material_name"),
        Index("ix_qc_materials_material_id", "material_id"),
        Index("ix_qc_materials_aweme_item_id", "aweme_item_id"),
    )
    def __repr__(self): return f"<QianchuanMaterial {self.advertiser_id}:{self.qianchuan_video_key}>"


class QianchuanVideoMetricDaily(Base):
    __tablename__ = "qianchuan_video_metrics_daily"
    metric_id = Column(Integer, primary_key=True, autoincrement=True)
    advertiser_id = Column(String(100), nullable=False)
    qianchuan_video_key = Column(String(100), nullable=False)
    material_id = Column(String(100), nullable=True)
    stat_date = Column(Date, nullable=False)
    spend = Column(Numeric(15, 2), nullable=True)
    impressions = Column(BigInteger, nullable=True)
    clicks = Column(BigInteger, nullable=True)
    ctr = Column(Numeric(10, 4), nullable=True)
    conversions = Column(BigInteger, nullable=True)
    cvr = Column(Numeric(10, 4), nullable=True)
    roas = Column(Numeric(10, 4), nullable=True)
    orders = Column(BigInteger, nullable=True)
    pay_amount = Column(Numeric(15, 2), nullable=True)
    raw_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    __table_args__ = (
        UniqueConstraint(
            "advertiser_id",
            "qianchuan_video_key",
            "stat_date",
            name="uq_qc_metrics_advertiser_video_date",
        ),
        Index("ix_qc_metrics_advertiser_date", "advertiser_id", "stat_date"),
        Index("ix_qc_metrics_video_key", "qianchuan_video_key"),
    )
    def __repr__(self): return f"<QianchuanMetric {self.advertiser_id}:{self.qianchuan_video_key}:{self.stat_date}>"


class QianchuanVideoLink(Base):
    __tablename__ = "qianchuan_video_links"
    link_id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("videos.video_id"), nullable=False)
    file_name = Column(String(500), nullable=True)
    advertiser_id = Column(String(100), nullable=False)
    qianchuan_video_key = Column(String(100), nullable=False)
    material_id = Column(String(100), nullable=True)
    match_method = Column(String(50), nullable=False)
    match_confidence = Column(Integer, nullable=False, default=0)
    match_status = Column(String(50), nullable=False, default="pending")
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    video = relationship("Video", back_populates="qianchuan_links")

    __table_args__ = (
        UniqueConstraint(
            "video_id",
            "advertiser_id",
            "qianchuan_video_key",
            name="uq_qc_video_link_video_advertiser_key",
        ),
        Index("ix_qc_video_links_status", "match_status"),
        Index("ix_qc_video_links_video_id", "video_id"),
        Index("ix_qc_video_links_video_key", "qianchuan_video_key"),
    )
    def __repr__(self): return f"<QianchuanVideoLink {self.video_id}:{self.qianchuan_video_key}>"


class QianchuanVideoPerformance(Base):
    __tablename__ = "qianchuan_video_performance"
    performance_id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("videos.video_id"), nullable=False)
    file_name = Column(String(500), nullable=True)
    advertiser_id = Column(String(100), nullable=False)
    qianchuan_video_key = Column(String(100), nullable=False)
    date_start = Column(Date, nullable=False)
    date_end = Column(Date, nullable=False)
    total_spend = Column(Numeric(15, 2), nullable=True)
    total_impressions = Column(BigInteger, nullable=True)
    total_clicks = Column(BigInteger, nullable=True)
    avg_ctr = Column(Numeric(10, 4), nullable=True)
    total_conversions = Column(BigInteger, nullable=True)
    avg_cvr = Column(Numeric(10, 4), nullable=True)
    avg_roas = Column(Numeric(10, 4), nullable=True)
    max_roas = Column(Numeric(10, 4), nullable=True)
    total_orders = Column(BigInteger, nullable=True)
    total_pay_amount = Column(Numeric(15, 2), nullable=True)
    total_basic_spend = Column(Numeric(15, 2), nullable=True)
    total_play_count = Column(BigInteger, nullable=True)
    total_finish_count = Column(BigInteger, nullable=True)
    avg_3s_play_rate = Column(Numeric(10, 4), nullable=True)
    avg_finish_rate = Column(Numeric(10, 4), nullable=True)
    avg_watch_duration = Column(Numeric(10, 4), nullable=True)
    raw_operation_score = Column(Numeric(10, 4), nullable=True)
    score_calibration_multiplier = Column(Numeric(10, 4), nullable=True)
    operation_score = Column(Numeric(10, 4), nullable=True)
    priority_band = Column(String(20), nullable=True)
    sort_score = Column(Numeric(10, 4), nullable=True)
    data_confidence = Column(String(20), nullable=True)
    metric_coverage = Column(String(20), nullable=True)
    scoring_detail_json = Column(JSON, nullable=True)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    video = relationship("Video", back_populates="qianchuan_performance")

    __table_args__ = (
        UniqueConstraint(
            "video_id",
            "advertiser_id",
            "qianchuan_video_key",
            "date_start",
            "date_end",
            name="uq_qc_performance_video_window",
        ),
        Index("ix_qc_performance_operation_score", "operation_score"),
        Index("ix_qc_performance_sort_score", "sort_score"),
        Index("ix_qc_performance_avg_roas", "avg_roas"),
        Index("ix_qc_performance_spend", "total_spend"),
    )
    def __repr__(self): return f"<QianchuanPerformance {self.video_id}:{self.sort_score}>"


class QianchuanMaterialAssessment(Base):
    __tablename__ = "qianchuan_material_assessments"
    assessment_id = Column(Integer, primary_key=True, autoincrement=True)
    advertiser_id = Column(String(100), nullable=False)
    qianchuan_video_key = Column(String(100), nullable=False)
    material_id = Column(String(100), nullable=True)
    assessment_date = Column(Date, nullable=False)
    official_labels_json = Column(JSON, nullable=True)
    primary_assessment_label = Column(String(50), nullable=False, default="unknown")
    auxiliary_labels_json = Column(JSON, nullable=True)
    is_high_quality = Column(Boolean, nullable=False, default=False)
    is_improvable = Column(Boolean, nullable=False, default=False)
    raw_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    __table_args__ = (
        UniqueConstraint(
            "advertiser_id",
            "qianchuan_video_key",
            "assessment_date",
            name="uq_qc_assessment_advertiser_video_date",
        ),
        Index("ix_qc_assessments_material_id", "material_id"),
        Index("ix_qc_assessments_primary_label", "primary_assessment_label"),
        Index("ix_qc_assessments_video_key", "qianchuan_video_key"),
    )
    def __repr__(self): return f"<QianchuanAssessment {self.advertiser_id}:{self.qianchuan_video_key}:{self.primary_assessment_label}>"


class QianchuanVideoLearningSample(Base):
    __tablename__ = "qianchuan_video_learning_samples"
    sample_id = Column(Integer, primary_key=True, autoincrement=True)
    video_id = Column(Integer, ForeignKey("videos.video_id"), nullable=False)
    file_name = Column(String(500), nullable=True)
    advertiser_id = Column(String(100), nullable=False)
    qianchuan_video_key = Column(String(100), nullable=False)
    material_id = Column(String(100), nullable=True)
    date_start = Column(Date, nullable=False)
    date_end = Column(Date, nullable=False)
    learning_role = Column(String(50), nullable=False)
    primary_assessment_label = Column(String(50), nullable=True)
    auxiliary_learning_labels_json = Column(JSON, nullable=True)
    operation_score = Column(Numeric(10, 4), nullable=True)
    positive_baseline_score = Column(Numeric(10, 4), nullable=True)
    improvement_gap_score = Column(Numeric(10, 4), nullable=True)
    learning_priority_score = Column(Numeric(10, 4), nullable=True)
    avg_roas = Column(Numeric(10, 4), nullable=True)
    total_spend = Column(Numeric(15, 2), nullable=True)
    total_pay_amount = Column(Numeric(15, 2), nullable=True)
    total_orders = Column(BigInteger, nullable=True)
    data_confidence = Column(String(20), nullable=True)
    raw_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)

    __table_args__ = (
        UniqueConstraint(
            "video_id",
            "advertiser_id",
            "qianchuan_video_key",
            "date_start",
            "date_end",
            name="uq_qc_learning_sample_video_window",
        ),
        Index("ix_qc_learning_samples_role", "learning_role"),
        Index("ix_qc_learning_samples_priority", "learning_priority_score"),
        Index("ix_qc_learning_samples_video_key", "qianchuan_video_key"),
    )
    def __repr__(self): return f"<QianchuanLearningSample {self.video_id}:{self.learning_role}:{self.learning_priority_score}>"


class QianchuanSyncRun(Base):
    __tablename__ = "qianchuan_sync_runs"
    sync_id = Column(Integer, primary_key=True, autoincrement=True)
    sync_type = Column(String(50), nullable=False)
    advertiser_id = Column(String(100), nullable=True)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    status = Column(String(50), nullable=False, default="running")
    request_params_json = Column(JSON, nullable=True)
    result_summary_json = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, default=datetime.datetime.utcnow)
    finished_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_qc_sync_runs_type_status", "sync_type", "status"),
        Index("ix_qc_sync_runs_advertiser", "advertiser_id"),
    )
    def __repr__(self): return f"<QianchuanSyncRun {self.sync_type}:{self.status}>"


class ProductInfo(Base):
    __tablename__ = "product_info"
    product_id = Column(Integer, primary_key=True, autoincrement=True)
    product_name = Column(String(200), nullable=False)
    target_audience = Column(Text, nullable=True)
    price = Column(Numeric(10, 2), nullable=True)
    categories = Column(String(200), nullable=True)
    scripts = relationship("GeneratedScript", back_populates="product")
    def __repr__(self): return f"<Product {self.product_name}>"

class GeneratedScript(Base):
    __tablename__ = "generated_scripts"
    script_id = Column(Integer, primary_key=True, autoincrement=True)
    product_id = Column(Integer, ForeignKey("product_info.product_id"), nullable=False)
    reference_video_ids = Column(ARRAY(Integer), nullable=True)
    generated_content = Column(Text, nullable=True)
    storyboard = Column(JSON, nullable=True)
    prompt_used = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    product = relationship("ProductInfo", back_populates="scripts")
    def __repr__(self): return f"<GS {self.script_id}>"

class EmbeddingCache(Base):
    __tablename__ = "embedding_cache"
    cache_id = Column(Integer, primary_key=True, autoincrement=True)
    source_table = Column(String(50), nullable=False)
    source_id = Column(Integer, nullable=False)
    embedding_text = Column(Text, nullable=False)
    embedding_vector = Column(JSON, nullable=True)
    def __repr__(self): return f"<EC {self.source_table}:{self.source_id}>"

__all__ = ["Base", "engine", "SessionLocal", "ensure_schema_updates", "Video", "VideoContent",
           "VideoScene", "VideoFrame", "VideoOCRResult", "VideoTranscript",
           "VideoMultimodalAnalysis", "QianchuanData", "QianchuanAccount",
           "QianchuanMaterial", "QianchuanVideoMetricDaily", "QianchuanVideoLink",
           "QianchuanVideoPerformance", "QianchuanMaterialAssessment",
           "QianchuanVideoLearningSample", "QianchuanSyncRun", "ProductInfo",
           "GeneratedScript", "EmbeddingCache"]
