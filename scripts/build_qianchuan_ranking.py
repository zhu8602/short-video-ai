#!/usr/bin/env python3
"""Build local video ranking from matched Qianchuan daily metrics."""
import argparse
import datetime
import math
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models.db import (
    QianchuanMaterialAssessment,
    QianchuanVideoLink,
    QianchuanVideoMetricDaily,
    QianchuanVideoPerformance,
    SessionLocal,
    Video,
)
from services.qianchuan_utils import to_decimal, to_int


ZERO = Decimal("0")
SCORING_VERSION = "v5_no_quality_calibrated_80"
SCORE_CALIBRATION_TARGET = Decimal("80")
SCORE_CALIBRATION_FLOOR = Decimal("45")
WEIGHT_BASE = {
    "content_signal_score": Decimal("45"),
    "business_score": Decimal("32"),
    "confidence_score": Decimal("15"),
}
WEIGHT_BASE_TOTAL = sum(WEIGHT_BASE.values(), ZERO)
V4_WEIGHTS = {
    key: float(value / WEIGHT_BASE_TOTAL)
    for key, value in WEIGHT_BASE.items()
}
CONTENT_SIGNAL_WEIGHTS = {
    "three_second_play_rate": 25,
    "finish_rate": 8,
    "avg_watch_duration": 4,
    "ctr": 5,
    "play_click_scale": 3,
}
BUSINESS_WEIGHTS = {
    "roas": 14,
    "pay_amount": 9,
    "orders": 5,
    "cvr": 4,
}
CONFIDENCE_WEIGHTS = {
    "spend": 6,
    "impressions": 3,
    "clicks": 3,
    "sample_confidence": 3,
}
QUALITY_LABEL_SCORES = {
    "high_quality": 100.0,
    "first_publish": 85.0,
    "improvable": 75.0,
    "unknown": 50.0,
    "low_efficiency": 40.0,
    "low_quality": 0.0,
    "copied": 0.0,
    "violation": 0.0,
}
EXCLUDED_QUALITY_LABELS = {"low_quality", "copied", "violation"}
QUALITY_LABEL_ALIASES = {
    "8": "high_quality",
    "优质": "high_quality",
    "优质素材": "high_quality",
    "6": "first_publish",
    "首发": "first_publish",
    "首发素材": "first_publish",
    "可提升": "improvable",
    "可提升素材": "improvable",
    "5": "low_efficiency",
    "低效": "low_efficiency",
    "低效素材": "low_efficiency",
    "10": "low_quality",
    "低质": "low_quality",
    "低质素材": "low_quality",
    "4": "copied",
    "搬运": "copied",
    "搬运素材": "copied",
    "同质化": "copied",
    "违规": "violation",
}


def parse_date(value: str) -> datetime.date:
    return datetime.datetime.strptime(value, "%Y-%m-%d").date()


def dsum(values) -> Decimal:
    total = ZERO
    for value in values:
        if value is not None:
            total += Decimal(value)
    return total


def isum(values) -> int:
    return sum(int(value or 0) for value in values)


def weighted_roas(metrics: list[QianchuanVideoMetricDaily], total_spend: Decimal, total_pay_amount: Decimal):
    if total_spend > 0 and total_pay_amount > 0:
        return total_pay_amount / total_spend
    weighted_total = ZERO
    weighted_spend = ZERO
    roas_values = []
    for metric in metrics:
        if metric.roas is None:
            continue
        roas_value = Decimal(metric.roas)
        roas_values.append(roas_value)
        if metric.spend:
            spend = Decimal(metric.spend)
            weighted_total += roas_value * spend
            weighted_spend += spend
    if weighted_spend > 0:
        return weighted_total / weighted_spend
    if roas_values:
        return sum(roas_values, ZERO) / Decimal(len(roas_values))
    return None


def data_confidence(total_spend: Decimal, total_conversions: int, total_clicks: int) -> str:
    if total_spend >= Decimal("100") and total_conversions >= 3:
        return "high"
    if total_spend >= Decimal("50") or total_clicks >= 20:
        return "medium"
    return "low"


def confidence_score(confidence: str) -> float:
    return {"high": 100.0, "medium": 75.0, "low": 45.0}.get(confidence, 45.0)


def confidence_multiplier(confidence: str) -> float:
    return {"high": 1.0, "medium": 0.85, "low": 0.55}.get(confidence, 0.55)


def score_by_max(value, max_value) -> float:
    value_float = float(value or 0)
    max_float = float(max_value or 0)
    if value_float <= 0 or max_float <= 0:
        return 0.0
    return min(100.0, math.log1p(value_float) / math.log1p(max_float) * 100.0)


def score_by_inverse(value, min_value, max_value) -> float:
    value_float = float(value or 0)
    min_float = float(min_value or 0)
    max_float = float(max_value or 0)
    if value_float <= 0 or min_float <= 0 or max_float <= 0:
        return 0.0
    if max_float == min_float:
        return 100.0
    return min(100.0, max(0.0, (max_float - value_float) / (max_float - min_float) * 100.0))


def roi_score(avg_roas) -> float:
    if avg_roas is None:
        return 0.0
    return min(100.0, max(0.0, float(avg_roas)) / 5.0 * 100.0)


def rate_score(rate_value) -> float:
    if rate_value is None:
        return 0.0
    rate_float = float(rate_value)
    if rate_float <= 1:
        rate_float *= 100
    return min(100.0, max(0.0, rate_float))


def priority_band(operation_score: Decimal | None, risk_excluded: bool = False) -> str:
    if operation_score is None:
        return "C"
    if operation_score >= Decimal("80"):
        return "A"
    if operation_score >= Decimal("60"):
        return "B"
    return "C"


def weighted_average_score(parts: dict[str, float], weights: dict[str, int | float]) -> float:
    weight_total = sum(float(value) for value in weights.values())
    if weight_total <= 0:
        return 0.0
    return sum(float(parts.get(key, 0.0)) * float(weight) for key, weight in weights.items()) / weight_total


def normalize_quality_label(value) -> str | None:
    if value in (None, ""):
        return None
    if isinstance(value, list):
        for item in value:
            label = normalize_quality_label(item)
            if label:
                return label
        return None
    text = str(value).strip()
    if not text:
        return None
    if text in QUALITY_LABEL_SCORES:
        return text
    if text in QUALITY_LABEL_ALIASES:
        return QUALITY_LABEL_ALIASES[text]
    compact = text.lower().replace(" ", "").replace("-", "_")
    if compact in QUALITY_LABEL_SCORES:
        return compact
    if compact in QUALITY_LABEL_ALIASES:
        return QUALITY_LABEL_ALIASES[compact]
    for alias, label in QUALITY_LABEL_ALIASES.items():
        if alias and alias in text:
            return label
    return None


def infer_quality_label(metrics: list[QianchuanVideoMetricDaily], assessment: QianchuanMaterialAssessment | None) -> str:
    if assessment and assessment.primary_assessment_label:
        return normalize_quality_label(assessment.primary_assessment_label) or "unknown"
    for metric in metrics:
        raw_label = raw_metric_value(metric, ["roi2_material_advice", "material_advice", "primary_assessment_label"])
        label = normalize_quality_label(raw_label)
        if label:
            return label
    return "unknown"


def quality_label_score(label: str | None) -> float:
    return QUALITY_LABEL_SCORES.get(label or "unknown", QUALITY_LABEL_SCORES["unknown"])


def scoring_components(record: dict, maxes: dict) -> dict:
    traffic_score = (
        score_by_max(record["total_clicks"], maxes["total_clicks"])
        + score_by_max(record["total_impressions"], maxes["total_impressions"])
    ) / 2.0
    sample_orders = max(record["total_orders"], record["total_conversions"])
    play_click_scale_score = (
        score_by_max(record.get("total_play_count"), maxes.get("total_play_count"))
        + score_by_max(record["total_clicks"], maxes["total_clicks"])
    ) / 2.0
    content_parts = {
        "three_second_play_rate": rate_score(record.get("avg_3s_play_rate")),
        "finish_rate": rate_score(record.get("avg_finish_rate")),
        "avg_watch_duration": score_by_max(record.get("avg_watch_duration"), maxes.get("avg_watch_duration")),
        "ctr": rate_score(record.get("avg_ctr")),
        "play_click_scale": play_click_scale_score,
    }
    business_parts = {
        "roas": roi_score(record["avg_roas"]),
        "pay_amount": score_by_max(record["total_pay_amount"], maxes["total_pay_amount"]),
        "orders": score_by_max(sample_orders, maxes["sample_orders"]),
        "cvr": rate_score(record.get("avg_cvr")),
    }
    confidence_parts = {
        "spend": score_by_max(record["total_spend"], maxes["total_spend"]),
        "impressions": score_by_max(record["total_impressions"], maxes["total_impressions"]),
        "clicks": score_by_max(record["total_clicks"], maxes["total_clicks"]),
        "sample_confidence": confidence_score(record["data_confidence"]),
    }
    quality_label = record.get("quality_label") or "unknown"
    component_scores = {
        "content_signal_score": weighted_average_score(content_parts, CONTENT_SIGNAL_WEIGHTS),
        "business_score": weighted_average_score(business_parts, BUSINESS_WEIGHTS),
        "confidence_score": weighted_average_score(confidence_parts, CONFIDENCE_WEIGHTS),
        "quality_label_score": quality_label_score(quality_label),
    }
    raw_score = (
        component_scores["content_signal_score"] * V4_WEIGHTS["content_signal_score"]
        + component_scores["business_score"] * V4_WEIGHTS["business_score"]
        + component_scores["confidence_score"] * V4_WEIGHTS["confidence_score"]
    )
    multiplier = confidence_multiplier(record["data_confidence"])
    final_score = raw_score * multiplier
    risk_excluded = quality_label in EXCLUDED_QUALITY_LABELS
    return {
        **component_scores,
        "operation_score": Decimal(str(round(min(100.0, max(0.0, final_score)), 4))),
        "raw_score": round(min(100.0, max(0.0, raw_score)), 4),
        "confidence_multiplier": multiplier,
        "content_parts": content_parts,
        "business_parts": business_parts,
        "confidence_parts": confidence_parts,
        "quality_label": quality_label,
        "risk_excluded": risk_excluded,
        "traffic_score": traffic_score,
        "play_click_scale_score": play_click_scale_score,
    }


def weighted_operation_score(record: dict, maxes: dict) -> Decimal:
    return scoring_components(record, maxes)["operation_score"]


def calibrated_operation_score(score_detail: dict, top_raw_operation_score: Decimal) -> Decimal:
    base_score = Decimal(score_detail["operation_score"])
    if base_score <= 0 or top_raw_operation_score <= 0:
        return ZERO
    if top_raw_operation_score >= SCORE_CALIBRATION_TARGET:
        calibrated = base_score
    else:
        raw_ratio = min(Decimal("1"), max(ZERO, base_score / top_raw_operation_score))
        calibrated = SCORE_CALIBRATION_FLOOR + (SCORE_CALIBRATION_TARGET - SCORE_CALIBRATION_FLOOR) * raw_ratio
    return Decimal(str(round(min(100.0, max(0.0, float(calibrated))), 4)))


def json_decimal(value):
    if isinstance(value, Decimal):
        return float(value)
    return value


def raw_metric_value(metric: QianchuanVideoMetricDaily, keys: list[str]):
    raw = metric.raw_json or {}
    if not isinstance(raw, dict):
        return None
    for key in keys:
        value = raw.get(key)
        if value not in (None, ""):
            return value
    return None


def raw_decimal(metric: QianchuanVideoMetricDaily, keys: list[str]) -> Decimal | None:
    return to_decimal(raw_metric_value(metric, keys))


def raw_int(metric: QianchuanVideoMetricDaily, keys: list[str]) -> int | None:
    return to_int(raw_metric_value(metric, keys))


def weighted_raw_average(
    metrics: list[QianchuanVideoMetricDaily],
    value_keys: list[str],
    weight_keys: list[str] | None = None,
) -> Decimal | None:
    weighted_total = ZERO
    weight_total = ZERO
    values = []
    for metric in metrics:
        value = raw_decimal(metric, value_keys)
        if value is None:
            continue
        values.append(value)
        weight = None
        if weight_keys:
            weight = raw_decimal(metric, weight_keys)
        if weight is None or weight <= 0:
            weight = Decimal(metric.spend or 0)
        if weight and weight > 0:
            weighted_total += value * weight
            weight_total += weight
    if weight_total > 0:
        return weighted_total / weight_total
    if values:
        return sum(values, ZERO) / Decimal(len(values))
    return None


def enhanced_metric_summary(metrics: list[QianchuanVideoMetricDaily]) -> dict:
    total_basic_spend = dsum(
        raw_decimal(metric, ["basic_stat_cost_for_roi2_v2", "basic_spend"]) for metric in metrics
    )
    total_play_count = isum(
        raw_int(metric, ["video_play_count_for_roi2_v2", "video_play_count"]) for metric in metrics
    )
    total_finish_count = isum(
        raw_int(metric, ["video_play_finish_count_for_roi2_v2", "video_play_finish_count"]) for metric in metrics
    )
    avg_3s_play_rate = weighted_raw_average(
        metrics,
        ["video_play_duration_3s_rate_for_roi2", "three_second_play_rate"],
        ["video_play_count_for_roi2_v2", "live_show_count_for_roi2_v2"],
    )
    avg_finish_rate = weighted_raw_average(
        metrics,
        ["video_play_finish_rate_for_roi2_v2", "video_finish_rate"],
        ["video_play_count_for_roi2_v2", "live_show_count_for_roi2_v2"],
    )
    avg_watch_duration = weighted_raw_average(
        metrics,
        ["video_avg_watch_duration_for_roi2", "video_avg_watch_duration"],
        ["video_play_count_for_roi2_v2", "live_show_count_for_roi2_v2"],
    )
    has_enhanced = any(
        value not in (None, ZERO, 0)
        for value in [
            total_basic_spend,
            total_play_count,
            total_finish_count,
            avg_3s_play_rate,
            avg_finish_rate,
            avg_watch_duration,
        ]
    )
    return {
        "total_basic_spend": total_basic_spend if total_basic_spend > 0 else None,
        "total_play_count": total_play_count or None,
        "total_finish_count": total_finish_count or None,
        "avg_3s_play_rate": avg_3s_play_rate,
        "avg_finish_rate": avg_finish_rate,
        "avg_watch_duration": avg_watch_duration,
        "metric_coverage": "enhanced" if has_enhanced else "basic",
    }


def normalize_source_dir(source_dir: str | None) -> str | None:
    if not source_dir:
        return None
    return str(Path(source_dir).expanduser().resolve())


def parse_datetime(value: str | None):
    if not value:
        return None
    return datetime.datetime.fromisoformat(value)


def build_ranking(
    start_date: str,
    end_date: str,
    advertiser_id: str | None = None,
    source_dir: str | None = None,
    seen_after: str | None = None,
) -> dict:
    date_start = parse_date(start_date)
    date_end = parse_date(end_date)
    db = SessionLocal()
    built = 0
    skipped = 0
    try:
        link_query = db.query(QianchuanVideoLink).filter(QianchuanVideoLink.match_status == "matched")
        if advertiser_id:
            link_query = link_query.filter(QianchuanVideoLink.advertiser_id == advertiser_id)
        normalized_source_dir = normalize_source_dir(source_dir)
        if normalized_source_dir:
            link_query = link_query.join(Video, QianchuanVideoLink.video_id == Video.video_id).filter(
                Video.source_dir == normalized_source_dir
            )
        parsed_seen_after = parse_datetime(seen_after)
        if parsed_seen_after:
            if not normalized_source_dir:
                link_query = link_query.join(Video, QianchuanVideoLink.video_id == Video.video_id)
            link_query = link_query.filter(Video.last_seen_at >= parsed_seen_after)
        links = link_query.all()
        assessment_query = db.query(QianchuanMaterialAssessment)
        if advertiser_id:
            assessment_query = assessment_query.filter(QianchuanMaterialAssessment.advertiser_id == advertiser_id)
        assessment_rows = (
            assessment_query.order_by(
                QianchuanMaterialAssessment.advertiser_id,
                QianchuanMaterialAssessment.qianchuan_video_key,
                QianchuanMaterialAssessment.assessment_date.desc(),
                QianchuanMaterialAssessment.assessment_id.desc(),
            )
            .all()
        )
        assessment_map = {}
        for assessment in assessment_rows:
            assessment_map.setdefault((assessment.advertiser_id, assessment.qianchuan_video_key), assessment)

        records = []
        for link in links:
            metrics = (
                db.query(QianchuanVideoMetricDaily)
                .filter(
                    QianchuanVideoMetricDaily.advertiser_id == link.advertiser_id,
                    QianchuanVideoMetricDaily.qianchuan_video_key == link.qianchuan_video_key,
                    QianchuanVideoMetricDaily.stat_date >= date_start,
                    QianchuanVideoMetricDaily.stat_date <= date_end,
                )
                .all()
            )
            if not metrics:
                skipped += 1
                continue

            total_spend = dsum(metric.spend for metric in metrics)
            total_impressions = isum(metric.impressions for metric in metrics)
            total_clicks = isum(metric.clicks for metric in metrics)
            total_conversions = isum(metric.conversions for metric in metrics)
            total_orders = isum(metric.orders for metric in metrics)
            total_pay_amount = dsum(metric.pay_amount for metric in metrics)
            avg_ctr = Decimal(total_clicks) / Decimal(total_impressions) if total_impressions else None
            avg_cvr = Decimal(total_conversions) / Decimal(total_clicks) if total_clicks else None
            avg_roas = weighted_roas(metrics, total_spend, total_pay_amount)
            max_roas = max((Decimal(metric.roas) for metric in metrics if metric.roas is not None), default=None)
            confidence = data_confidence(total_spend, max(total_conversions, total_orders), total_clicks)
            enhanced = enhanced_metric_summary(metrics)
            sample_orders = max(total_conversions, total_orders)
            cost_per_order = total_spend / Decimal(sample_orders) if total_spend > 0 and sample_orders else None
            assessment = assessment_map.get((link.advertiser_id, link.qianchuan_video_key))
            quality_label = infer_quality_label(metrics, assessment)

            records.append(
                {
                    "link": link,
                    "total_spend": total_spend,
                    "total_impressions": total_impressions,
                    "total_clicks": total_clicks,
                    "avg_ctr": avg_ctr,
                    "total_conversions": total_conversions,
                    "avg_cvr": avg_cvr,
                    "avg_roas": avg_roas,
                    "max_roas": max_roas,
                    "total_orders": total_orders,
                    "total_pay_amount": total_pay_amount,
                    "data_confidence": confidence,
                    "cost_per_order": cost_per_order,
                    "quality_label": quality_label,
                    "assessment_id": assessment.assessment_id if assessment else None,
                    **enhanced,
                }
            )

        cost_per_order_values = [record["cost_per_order"] for record in records if record.get("cost_per_order")]
        maxes = {
            "total_spend": max((record["total_spend"] for record in records), default=ZERO),
            "total_pay_amount": max((record["total_pay_amount"] for record in records), default=ZERO),
            "sample_orders": max(
                (max(record["total_orders"], record["total_conversions"]) for record in records),
                default=0,
            ),
            "total_clicks": max((record["total_clicks"] for record in records), default=0),
            "total_impressions": max((record["total_impressions"] for record in records), default=0),
            "total_play_count": max((record["total_play_count"] or 0 for record in records), default=0),
            "avg_watch_duration": max(
                (record["avg_watch_duration"] for record in records if record["avg_watch_duration"] is not None),
                default=ZERO,
            ),
            "avg_cvr": max((record["avg_cvr"] for record in records if record["avg_cvr"] is not None), default=ZERO),
            "min_cost_per_order": min(cost_per_order_values, default=ZERO),
            "max_cost_per_order": max(cost_per_order_values, default=ZERO),
        }

        scored_records = []
        top_raw_operation_score = ZERO
        for record in records:
            score_detail = scoring_components(record, maxes)
            raw_operation_score = score_detail["operation_score"]
            scored_records.append((record, score_detail))
            if raw_operation_score and raw_operation_score > top_raw_operation_score:
                top_raw_operation_score = raw_operation_score

        top_calibration_multiplier = Decimal("1")
        if top_raw_operation_score > 0:
            top_calibration_multiplier = SCORE_CALIBRATION_TARGET / top_raw_operation_score
        total_scored_records = len(scored_records)

        for record, score_detail in scored_records:
            link = record["link"]
            raw_operation_score = score_detail["operation_score"]
            operation_score = calibrated_operation_score(score_detail, top_raw_operation_score)
            row_calibration_multiplier = operation_score / raw_operation_score if raw_operation_score > 0 else ZERO
            raw_ratio = raw_operation_score / top_raw_operation_score if top_raw_operation_score > 0 else ZERO

            existing = (
                db.query(QianchuanVideoPerformance)
                .filter_by(
                    video_id=link.video_id,
                    advertiser_id=link.advertiser_id,
                    qianchuan_video_key=link.qianchuan_video_key,
                    date_start=date_start,
                    date_end=date_end,
                )
                .first()
            )
            if not existing:
                existing = QianchuanVideoPerformance(
                    video_id=link.video_id,
                    advertiser_id=link.advertiser_id,
                    qianchuan_video_key=link.qianchuan_video_key,
                    date_start=date_start,
                    date_end=date_end,
                )
                db.add(existing)

            existing.file_name = link.file_name
            existing.total_spend = record["total_spend"]
            existing.total_impressions = record["total_impressions"]
            existing.total_clicks = record["total_clicks"]
            existing.avg_ctr = record["avg_ctr"]
            existing.total_conversions = record["total_conversions"]
            existing.avg_cvr = record["avg_cvr"]
            existing.avg_roas = record["avg_roas"]
            existing.max_roas = record["max_roas"]
            existing.total_orders = record["total_orders"]
            existing.total_pay_amount = record["total_pay_amount"]
            existing.total_basic_spend = record["total_basic_spend"]
            existing.total_play_count = record["total_play_count"]
            existing.total_finish_count = record["total_finish_count"]
            existing.avg_3s_play_rate = record["avg_3s_play_rate"]
            existing.avg_finish_rate = record["avg_finish_rate"]
            existing.avg_watch_duration = record["avg_watch_duration"]
            existing.raw_operation_score = raw_operation_score
            existing.score_calibration_multiplier = row_calibration_multiplier
            existing.operation_score = operation_score
            existing.priority_band = priority_band(operation_score)
            existing.sort_score = operation_score
            existing.data_confidence = record["data_confidence"]
            existing.metric_coverage = record["metric_coverage"]
            existing.scoring_detail_json = {
                "weights": {
                    "version": SCORING_VERSION,
                    "operation_score": V4_WEIGHTS,
                    "content_signal_score": CONTENT_SIGNAL_WEIGHTS,
                    "business_score": BUSINESS_WEIGHTS,
                    "confidence_score": CONFIDENCE_WEIGHTS,
                },
                "component_scores": {
                    "content_signal_score": round(score_detail["content_signal_score"], 4),
                    "business_score": round(score_detail["business_score"], 4),
                    "confidence_score": round(score_detail["confidence_score"], 4),
                    "quality_label_score": round(score_detail["quality_label_score"], 4),
                    "raw_operation_score": json_decimal(raw_operation_score),
                    "operation_score": json_decimal(operation_score),
                    "raw_score": score_detail["raw_score"],
                    "confidence_multiplier": score_detail["confidence_multiplier"],
                },
                "calibration": {
                    "strategy": "raw_ratio_floor_to_target",
                    "target_top_score": json_decimal(SCORE_CALIBRATION_TARGET),
                    "floor_score": json_decimal(SCORE_CALIBRATION_FLOOR),
                    "window_top_raw_score": json_decimal(top_raw_operation_score),
                    "top_multiplier": json_decimal(top_calibration_multiplier),
                    "row_multiplier": json_decimal(row_calibration_multiplier),
                    "raw_ratio_to_top": json_decimal(raw_ratio),
                    "scored_records": total_scored_records,
                    "applied": True,
                },
                "score_parts": {
                    "content": {key: round(value, 4) for key, value in score_detail["content_parts"].items()},
                    "business": {key: round(value, 4) for key, value in score_detail["business_parts"].items()},
                    "confidence": {key: round(value, 4) for key, value in score_detail["confidence_parts"].items()},
                },
                "quality_label": score_detail["quality_label"],
                "risk_excluded": score_detail["risk_excluded"],
                "risk_policy": "diagnostic_only_no_score_effect",
                "assessment_id": record["assessment_id"],
                "cost_per_order": json_decimal(record["cost_per_order"]),
                "metric_coverage": record["metric_coverage"],
            }
            existing.updated_at = datetime.datetime.utcnow()
            built += 1

        db.commit()
        return {
            "date_start": start_date,
            "date_end": end_date,
            "matched_links": len(links),
            "built": built,
            "skipped_no_metrics": skipped,
            "score_calibration": {
                "strategy": "raw_ratio_floor_to_target",
                "target_top_score": SCORE_CALIBRATION_TARGET,
                "floor_score": SCORE_CALIBRATION_FLOOR,
                "window_top_raw_score": top_raw_operation_score,
                "top_multiplier": top_calibration_multiplier,
                "scored_records": total_scored_records,
            },
        }
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="Build Qianchuan ranking from matched metrics")
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--advertiser-id")
    parser.add_argument("--source-dir", help="Only build ranking for videos scanned from this source_dir")
    parser.add_argument("--seen-after", help="Only build ranking for videos whose last_seen_at is at or after this ISO timestamp")
    args = parser.parse_args()

    result = build_ranking(
        args.start_date,
        args.end_date,
        advertiser_id=args.advertiser_id,
        source_dir=args.source_dir,
        seen_after=args.seen_after,
    )
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
