#!/usr/bin/env python3
"""Build Qianchuan learning samples from matched videos and assessment labels."""
import argparse
import datetime
import statistics
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models.db import (
    QianchuanMaterialAssessment,
    QianchuanVideoLearningSample,
    QianchuanVideoPerformance,
    SessionLocal,
)


ZERO = Decimal("0")


def parse_date(value: str) -> datetime.date:
    return datetime.datetime.strptime(value, "%Y-%m-%d").date()


def decimal_or_zero(value) -> Decimal:
    return Decimal(value) if value is not None else ZERO


def learning_role(primary_label: str | None) -> str | None:
    if primary_label == "high_quality":
        return "positive"
    if primary_label == "first_publish":
        return "positive"
    if primary_label == "improvable":
        return "improvement_reference"
    if primary_label == "low_efficiency":
        return "improvement_reference"
    return None


def latest_assessment_map(db, advertiser_id: str | None = None) -> dict:
    query = db.query(QianchuanMaterialAssessment)
    if advertiser_id:
        query = query.filter(QianchuanMaterialAssessment.advertiser_id == advertiser_id)
    rows = (
        query.order_by(
            QianchuanMaterialAssessment.advertiser_id,
            QianchuanMaterialAssessment.qianchuan_video_key,
            QianchuanMaterialAssessment.assessment_date.desc(),
            QianchuanMaterialAssessment.assessment_id.desc(),
        )
        .all()
    )
    result = {}
    for row in rows:
        key = (row.advertiser_id, row.qianchuan_video_key)
        result.setdefault(key, row)
    return result


def median_decimal(values: list[Decimal]) -> Decimal | None:
    if not values:
        return None
    return Decimal(str(statistics.median(values))).quantize(Decimal("0.0001"))


def load_performance_rows(db, start_date: str, end_date: str, advertiser_id: str | None = None):
    date_start = parse_date(start_date)
    date_end = parse_date(end_date)
    query = db.query(QianchuanVideoPerformance).filter(
        QianchuanVideoPerformance.date_start == date_start,
        QianchuanVideoPerformance.date_end == date_end,
    )
    if advertiser_id:
        query = query.filter(QianchuanVideoPerformance.advertiser_id == advertiser_id)
    return query.order_by(QianchuanVideoPerformance.operation_score.desc().nullslast()).all()


def build_learning_samples(start_date: str, end_date: str, advertiser_id: str | None = None) -> dict:
    db = SessionLocal()
    built = 0
    skipped_no_assessment = 0
    skipped_excluded = 0
    try:
        performances = load_performance_rows(db, start_date, end_date, advertiser_id=advertiser_id)
        assessments = latest_assessment_map(db, advertiser_id=advertiser_id)

        candidates = []
        for performance in performances:
            assessment = assessments.get((performance.advertiser_id, performance.qianchuan_video_key))
            if not assessment:
                skipped_no_assessment += 1
                continue
            role = learning_role(assessment.primary_assessment_label)
            if not role:
                skipped_excluded += 1
                continue
            candidates.append({"performance": performance, "assessment": assessment, "learning_role": role})

        positive_scores_by_advertiser: dict[str, list[Decimal]] = {}
        for item in candidates:
            if item["learning_role"] != "positive":
                continue
            score = item["performance"].operation_score
            if score is not None:
                positive_scores_by_advertiser.setdefault(item["performance"].advertiser_id, []).append(Decimal(score))

        baseline_by_advertiser = {
            advertiser: median_decimal(scores)
            for advertiser, scores in positive_scores_by_advertiser.items()
        }

        now = datetime.datetime.utcnow()
        date_start = parse_date(start_date)
        date_end = parse_date(end_date)
        role_counts = {"positive": 0, "improvement_reference": 0, "auxiliary_selected": 0}

        for item in candidates:
            performance = item["performance"]
            assessment = item["assessment"]
            role = item["learning_role"]
            operation_score = decimal_or_zero(performance.operation_score)
            baseline = baseline_by_advertiser.get(performance.advertiser_id)
            gap = max((baseline or operation_score) - operation_score, ZERO)
            priority = operation_score + (gap * Decimal("0.3"))

            existing = (
                db.query(QianchuanVideoLearningSample)
                .filter_by(
                    video_id=performance.video_id,
                    advertiser_id=performance.advertiser_id,
                    qianchuan_video_key=performance.qianchuan_video_key,
                    date_start=date_start,
                    date_end=date_end,
                )
                .first()
            )
            if not existing:
                existing = QianchuanVideoLearningSample(
                    video_id=performance.video_id,
                    advertiser_id=performance.advertiser_id,
                    qianchuan_video_key=performance.qianchuan_video_key,
                    date_start=date_start,
                    date_end=date_end,
                    created_at=now,
                )
                db.add(existing)

            existing.file_name = performance.file_name
            existing.material_id = assessment.material_id
            existing.learning_role = role
            existing.primary_assessment_label = assessment.primary_assessment_label
            existing.auxiliary_learning_labels_json = assessment.auxiliary_labels_json or []
            existing.operation_score = operation_score
            existing.positive_baseline_score = baseline
            existing.improvement_gap_score = gap
            existing.learning_priority_score = priority
            existing.avg_roas = performance.avg_roas
            existing.total_spend = performance.total_spend
            existing.total_pay_amount = performance.total_pay_amount
            existing.total_orders = performance.total_orders
            existing.data_confidence = performance.data_confidence
            existing.raw_json = {
                "assessment_id": assessment.assessment_id,
                "performance_id": performance.performance_id,
                "official_labels": assessment.official_labels_json,
            }
            existing.updated_at = now
            built += 1
            role_counts[role] += 1

        db.commit()
        return {
            "date_start": start_date,
            "date_end": end_date,
            "performance_rows": len(performances),
            "built": built,
            "positive": role_counts["positive"],
            "improvement_reference": role_counts["improvement_reference"],
            "auxiliary_selected": role_counts["auxiliary_selected"],
            "skipped_no_assessment": skipped_no_assessment,
            "skipped_excluded": skipped_excluded,
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="Build Qianchuan learning sample pool")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--advertiser-id")
    args = parser.parse_args()

    result = build_learning_samples(args.start_date, args.end_date, advertiser_id=args.advertiser_id)
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
