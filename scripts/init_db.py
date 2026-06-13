#!/usr/bin/env python3
import sys, argparse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from models.db import init_db, SessionLocal, ProductInfo

def print_table_info():
    from models.db import (
        Video,
        VideoContent,
        VideoScene,
        VideoFrame,
        VideoOCRResult,
        VideoTranscript,
        VideoMultimodalAnalysis,
        QianchuanAccount,
        QianchuanMaterial,
        QianchuanVideoMetricDaily,
        QianchuanVideoLink,
        QianchuanVideoPerformance,
        QianchuanMaterialAssessment,
        QianchuanVideoLearningSample,
        QianchuanSyncRun,
        ProductInfo as PI,
        GeneratedScript,
        EmbeddingCache,
    )
    for cls in [
        Video,
        VideoContent,
        VideoScene,
        VideoFrame,
        VideoOCRResult,
        VideoTranscript,
        VideoMultimodalAnalysis,
        QianchuanAccount,
        QianchuanMaterial,
        QianchuanVideoMetricDaily,
        QianchuanVideoLink,
        QianchuanVideoPerformance,
        QianchuanMaterialAssessment,
        QianchuanVideoLearningSample,
        QianchuanSyncRun,
        PI,
        GeneratedScript,
        EmbeddingCache,
    ]:
        print(f"--- {cls.__name__} ---")
        for col_name, col in cls.__table__.columns.items():
            nullable = "" if col.nullable else " (NOT NULL)"
            pk = " [PK]" if col.primary_key else ""
            print(f"    - {col_name:20s} {str(col.type):30s}{pk}{nullable}")

def seed_sample_data():
    db = SessionLocal()
    product = ProductInfo(
        product_name="全麦吐司",
        target_audience="25-40岁关注健康饮食的都市白领",
        price=39.90, categories="食品,面包,烘焙")
    db.add(product)
    db.commit()
    print(f"Sample product created: {product.product_name}")
    db.close()

def main():
    parser = argparse.ArgumentParser(description="Database initialization")
    parser.add_argument("--seed", action="store_true", help="Insert sample data")
    args = parser.parse_args()
    print("=" * 50)
    print("Short Video Analysis System - DB Init")
    print("=" * 50)
    print("Creating/Updating tables...")
    init_db()
    print("\n" + "=" * 50)
    print("Table Structure:")
    print("=" * 50)
    print_table_info()
    if args.seed:
        print("\nInserting sample data...")
        seed_sample_data()
    print("\nInitialization complete!")
    print("Next steps:")
    print("    1. python3 scripts/analyze_videos.py # Analyze videos")
    print("    2. python3 scripts/generate_scripts.py # Generate scripts")

if __name__ == "__main__":
    main()
