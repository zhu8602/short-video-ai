import datetime
from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, Text, DateTime, BigInteger, Numeric, ForeignKey, ARRAY, JSON, text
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
    content = relationship("VideoContent", back_populates="video")
    qianchuan_data = relationship("QianchuanData", back_populates="video")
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
           "VideoMultimodalAnalysis", "QianchuanData", "ProductInfo",
           "GeneratedScript", "EmbeddingCache"]
