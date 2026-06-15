#!/usr/bin/env python3
"""Export Qianchuan local-video ranking."""
import argparse
import csv
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models.db import (
    QianchuanMaterial,
    QianchuanMaterialAssessment,
    QianchuanVideoLearningSample,
    QianchuanVideoPerformance,
    SessionLocal,
    Video,
)
from services.qianchuan_utils import csv_safe_row, to_jsonable


def performance_to_dict(
    row: QianchuanVideoPerformance,
    rank: int,
    material: QianchuanMaterial | None = None,
    assessment: QianchuanMaterialAssessment | None = None,
    sample: QianchuanVideoLearningSample | None = None,
) -> dict:
    scoring_detail = row.scoring_detail_json or {}
    component_scores = scoring_detail.get("component_scores", {}) if isinstance(scoring_detail, dict) else {}
    return {
        "rank": rank,
        "video_id": row.video_id,
        "file_name": row.file_name,
        "advertiser_id": row.advertiser_id,
        "qianchuan_video_key": row.qianchuan_video_key,
        "material_id": material.material_id if material else None,
        "material_name": material.material_name if material else None,
        "primary_assessment_label": (
            sample.primary_assessment_label if sample else assessment.primary_assessment_label if assessment else None
        ),
        "auxiliary_labels_json": (
            sample.auxiliary_learning_labels_json if sample else assessment.auxiliary_labels_json if assessment else []
        ),
        "learning_role": sample.learning_role if sample else None,
        "positive_baseline_score": to_jsonable(sample.positive_baseline_score) if sample else None,
        "improvement_gap_score": to_jsonable(sample.improvement_gap_score) if sample else None,
        "learning_priority_score": to_jsonable(sample.learning_priority_score) if sample else None,
        "date_start": row.date_start.isoformat(),
        "date_end": row.date_end.isoformat(),
        "avg_roas": to_jsonable(row.avg_roas),
        "total_spend": to_jsonable(row.total_spend),
        "total_pay_amount": to_jsonable(row.total_pay_amount),
        "total_impressions": row.total_impressions,
        "total_clicks": row.total_clicks,
        "total_conversions": row.total_conversions,
        "total_orders": row.total_orders,
        "total_basic_spend": to_jsonable(row.total_basic_spend),
        "total_play_count": row.total_play_count,
        "total_finish_count": row.total_finish_count,
        "avg_3s_play_rate": to_jsonable(row.avg_3s_play_rate),
        "avg_finish_rate": to_jsonable(row.avg_finish_rate),
        "avg_watch_duration": to_jsonable(row.avg_watch_duration),
        "content_signal_score": component_scores.get("content_signal_score"),
        "business_score": component_scores.get("business_score"),
        "confidence_score": component_scores.get("confidence_score"),
        "quality_label_score": component_scores.get("quality_label_score"),
        "quality_label": scoring_detail.get("quality_label") if isinstance(scoring_detail, dict) else None,
        "risk_excluded": scoring_detail.get("risk_excluded") if isinstance(scoring_detail, dict) else None,
        "metric_coverage": row.metric_coverage,
        "raw_operation_score": to_jsonable(row.raw_operation_score),
        "score_calibration_multiplier": to_jsonable(row.score_calibration_multiplier),
        "operation_score": to_jsonable(row.operation_score),
        "priority_band": row.priority_band,
        "sort_score": to_jsonable(row.sort_score),
        "data_confidence": row.data_confidence,
        "scoring_detail_json": to_jsonable(row.scoring_detail_json or {}),
    }


def normalize_source_dir(source_dir: str | None) -> str | None:
    if not source_dir:
        return None
    return str(Path(source_dir).expanduser().resolve())


def parse_datetime(value: str | None):
    if not value:
        return None
    return datetime.datetime.fromisoformat(value)


def load_ranking(
    limit: int,
    advertiser_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    source_dir: str | None = None,
    seen_after: str | None = None,
) -> list[dict]:
    db = SessionLocal()
    try:
        query = db.query(QianchuanVideoPerformance)
        if advertiser_id:
            query = query.filter(QianchuanVideoPerformance.advertiser_id == advertiser_id)
        if start_date:
            query = query.filter(QianchuanVideoPerformance.date_start == datetime.date.fromisoformat(start_date))
        if end_date:
            query = query.filter(QianchuanVideoPerformance.date_end == datetime.date.fromisoformat(end_date))
        normalized_source_dir = normalize_source_dir(source_dir)
        if normalized_source_dir:
            query = query.join(Video, QianchuanVideoPerformance.video_id == Video.video_id).filter(
                Video.source_dir == normalized_source_dir
            )
        parsed_seen_after = parse_datetime(seen_after)
        if parsed_seen_after:
            if not normalized_source_dir:
                query = query.join(Video, QianchuanVideoPerformance.video_id == Video.video_id)
            query = query.filter(Video.last_seen_at >= parsed_seen_after)
        rows = (
            query.order_by(
                QianchuanVideoPerformance.operation_score.desc().nullslast(),
                QianchuanVideoPerformance.sort_score.desc().nullslast(),
                QianchuanVideoPerformance.total_spend.desc().nullslast(),
                QianchuanVideoPerformance.total_conversions.desc().nullslast(),
            )
            .limit(limit)
            .all()
        )
        material_map = {
            (material.advertiser_id, material.qianchuan_video_key): material
            for material in db.query(QianchuanMaterial)
            .filter(
                QianchuanMaterial.advertiser_id.in_({row.advertiser_id for row in rows}),
                QianchuanMaterial.qianchuan_video_key.in_({row.qianchuan_video_key for row in rows}),
            )
            .all()
        } if rows else {}
        assessment_map = {}
        if rows:
            assessment_rows = (
                db.query(QianchuanMaterialAssessment)
                .filter(
                    QianchuanMaterialAssessment.advertiser_id.in_({row.advertiser_id for row in rows}),
                    QianchuanMaterialAssessment.qianchuan_video_key.in_({row.qianchuan_video_key for row in rows}),
                )
                .order_by(
                    QianchuanMaterialAssessment.advertiser_id,
                    QianchuanMaterialAssessment.qianchuan_video_key,
                    QianchuanMaterialAssessment.assessment_date.desc(),
                    QianchuanMaterialAssessment.assessment_id.desc(),
                )
                .all()
            )
            for assessment in assessment_rows:
                assessment_map.setdefault((assessment.advertiser_id, assessment.qianchuan_video_key), assessment)
        sample_map = {
            (
                sample.video_id,
                sample.advertiser_id,
                sample.qianchuan_video_key,
                sample.date_start,
                sample.date_end,
            ): sample
            for sample in db.query(QianchuanVideoLearningSample)
            .filter(
                QianchuanVideoLearningSample.advertiser_id.in_({row.advertiser_id for row in rows}),
                QianchuanVideoLearningSample.qianchuan_video_key.in_({row.qianchuan_video_key for row in rows}),
            )
            .all()
        } if rows else {}
        return [
            performance_to_dict(
                row,
                rank=index,
                material=material_map.get((row.advertiser_id, row.qianchuan_video_key)),
                assessment=assessment_map.get((row.advertiser_id, row.qianchuan_video_key)),
                sample=sample_map.get(
                    (row.video_id, row.advertiser_id, row.qianchuan_video_key, row.date_start, row.date_end)
                ),
            )
            for index, row in enumerate(rows, start=1)
        ]
    finally:
        db.close()


def print_table(items: list[dict]):
    header = [
        "rank",
        "file_name",
        "qianchuan_video_key",
        "material_id",
        "material_name",
        "primary_assessment_label",
        "learning_role",
        "improvement_gap_score",
        "learning_priority_score",
        "operation_score",
        "priority_band",
        "avg_roas",
        "total_spend",
        "total_pay_amount",
        "total_impressions",
        "total_clicks",
        "total_conversions",
        "total_orders",
        "total_basic_spend",
        "total_play_count",
        "total_finish_count",
        "avg_3s_play_rate",
        "avg_finish_rate",
        "avg_watch_duration",
        "content_signal_score",
        "business_score",
        "confidence_score",
        "quality_label_score",
        "quality_label",
        "risk_excluded",
        "metric_coverage",
        "data_confidence",
    ]
    print("\t".join(header))
    for item in items:
        print("\t".join(str(item.get(key, "")) for key in header))


def main():
    parser = argparse.ArgumentParser(description="Export Qianchuan ranking")
    parser.add_argument("--top", type=int, default=100)
    parser.add_argument("--advertiser-id")
    parser.add_argument("--start-date", help="Only export this scoring window start date, YYYY-MM-DD")
    parser.add_argument("--end-date", help="Only export this scoring window end date, YYYY-MM-DD")
    parser.add_argument("--source-dir", help="Only export ranking for videos scanned from this source_dir")
    parser.add_argument("--seen-after", help="Only export ranking for videos whose last_seen_at is at or after this ISO timestamp")
    parser.add_argument("--format", choices=["table", "json", "csv"], default="table")
    parser.add_argument("--output", help="Output file for json/csv")
    args = parser.parse_args()

    items = load_ranking(
        limit=args.top,
        advertiser_id=args.advertiser_id,
        start_date=args.start_date,
        end_date=args.end_date,
        source_dir=args.source_dir,
        seen_after=args.seen_after,
    )
    if args.format == "json":
        text = json.dumps(items, ensure_ascii=False, indent=2)
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
        else:
            print(text)
    elif args.format == "csv":
        fieldnames = list(items[0].keys()) if items else [
            "rank",
            "video_id",
            "file_name",
            "advertiser_id",
            "qianchuan_video_key",
            "material_id",
            "material_name",
            "primary_assessment_label",
            "auxiliary_labels_json",
            "learning_role",
            "positive_baseline_score",
            "improvement_gap_score",
            "learning_priority_score",
            "raw_operation_score",
            "score_calibration_multiplier",
            "operation_score",
            "priority_band",
            "avg_roas",
            "total_spend",
            "total_pay_amount",
            "total_impressions",
            "total_clicks",
            "total_conversions",
            "total_orders",
            "total_basic_spend",
            "total_play_count",
            "total_finish_count",
            "avg_3s_play_rate",
            "avg_finish_rate",
            "avg_watch_duration",
            "content_signal_score",
            "business_score",
            "confidence_score",
            "quality_label_score",
            "quality_label",
            "risk_excluded",
            "metric_coverage",
            "data_confidence",
            "scoring_detail_json",
        ]
        if args.output:
            with open(args.output, "w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(csv_safe_row(item) for item in items)
        else:
            writer = csv.DictWriter(sys.stdout, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(csv_safe_row(item) for item in items)
    else:
        print_table(items)


if __name__ == "__main__":
    main()
