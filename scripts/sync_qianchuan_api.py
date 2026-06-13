#!/usr/bin/env python3
"""Sync Qianchuan accounts, materials, and daily metrics into PostgreSQL."""
import argparse
import datetime
import sys
from pathlib import Path

from sqlalchemy import or_

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import settings
from models.db import (
    QianchuanAccount,
    QianchuanMaterialAssessment,
    QianchuanMaterial,
    QianchuanSyncRun,
    QianchuanVideoMetricDaily,
    SessionLocal,
)
from services.qianchuan_api_service import (
    QianchuanAPIError,
    QianchuanAPIService,
    load_fixture,
    normalize_account,
    normalize_material_assessment,
    normalize_material,
    normalize_metric,
)
from services.qianchuan_utils import normalize_video_name


def advertiser_ids_from_settings() -> list[str]:
    return [item.strip() for item in settings.QIANCHUAN_ADVERTISER_IDS.split(",") if item.strip()]


def advertiser_ids_from_shop() -> list[str]:
    if not settings.QIANCHUAN_SHOP_ID:
        return []
    service = QianchuanAPIService()
    rows = service.fetch_shop_advertisers(shop_id=settings.QIANCHUAN_SHOP_ID)
    return [row["advertiser_id"] for row in rows if row.get("advertiser_id")]


def create_sync_run(db, sync_type, advertiser_id=None, start_date=None, end_date=None, params=None):
    sync_run = QianchuanSyncRun(
        sync_type=sync_type,
        advertiser_id=advertiser_id,
        start_date=start_date,
        end_date=end_date,
        status="running",
        request_params_json=params or {},
    )
    db.add(sync_run)
    db.commit()
    return sync_run


def finish_sync_run(db, sync_run, status, summary=None, error_message=None):
    sync_run.status = status
    sync_run.result_summary_json = summary or {}
    sync_run.error_message = error_message
    sync_run.finished_at = datetime.datetime.utcnow()
    db.commit()


def upsert_accounts(db, rows: list[dict]) -> int:
    count = 0
    now = datetime.datetime.utcnow()
    for row in rows:
        account = normalize_account(row)
        advertiser_id = account.get("advertiser_id")
        if not advertiser_id:
            continue
        existing = db.query(QianchuanAccount).filter_by(advertiser_id=advertiser_id).first()
        if not existing:
            existing = QianchuanAccount(advertiser_id=advertiser_id, created_at=now)
            db.add(existing)
        existing.account_name = account.get("account_name")
        existing.auth_status = account.get("auth_status")
        existing.raw_json = account.get("raw_json")
        existing.last_sync_at = now
        existing.updated_at = now
        count += 1
    db.commit()
    return count


def upsert_materials(db, rows: list[dict], advertiser_id: str | None = None) -> int:
    count = 0
    now = datetime.datetime.utcnow()
    for row in rows:
        material = normalize_material(row, advertiser_id=advertiser_id)
        adv_id = material.get("advertiser_id")
        video_key = material.get("qianchuan_video_key")
        if not adv_id or not video_key:
            continue
        existing = (
            db.query(QianchuanMaterial)
            .filter_by(advertiser_id=adv_id, qianchuan_video_key=video_key)
            .first()
        )
        if not existing:
            existing = QianchuanMaterial(
                advertiser_id=adv_id,
                qianchuan_video_key=video_key,
                created_at=now,
            )
            db.add(existing)
        existing.material_id = material.get("material_id")
        existing.aweme_item_id = material.get("aweme_item_id")
        existing.material_name = material.get("material_name")
        existing.normalized_material_name = material.get("normalized_material_name")
        existing.material_type = material.get("material_type")
        existing.cover_url = material.get("cover_url")
        existing.raw_json = material.get("raw_json")
        existing.updated_at = now
        count += 1
    db.commit()
    return count


def material_ids_for_name_sync(db, advertiser_id: str, include_named: bool = False) -> list[str]:
    query = db.query(QianchuanMaterial).filter(
        QianchuanMaterial.advertiser_id == advertiser_id,
        QianchuanMaterial.material_id.isnot(None),
    )
    if not include_named:
        query = query.filter(
            or_(
                QianchuanMaterial.material_name.is_(None),
                QianchuanMaterial.material_name == "",
            )
        )
    rows = query.order_by(QianchuanMaterial.material_row_id).all()
    seen = set()
    material_ids = []
    for row in rows:
        if row.material_id and row.material_id not in seen:
            seen.add(row.material_id)
            material_ids.append(row.material_id)
    return material_ids


def material_ids_for_assessment_sync(db, advertiser_id: str) -> list[str]:
    rows = (
        db.query(QianchuanMaterial)
        .filter(
            QianchuanMaterial.advertiser_id == advertiser_id,
            QianchuanMaterial.material_id.isnot(None),
        )
        .order_by(QianchuanMaterial.material_row_id)
        .all()
    )
    seen = set()
    material_ids = []
    for row in rows:
        if row.material_id and row.material_id not in seen:
            seen.add(row.material_id)
            material_ids.append(row.material_id)
    return material_ids


def upsert_material_names(db, rows: list[dict], advertiser_id: str | None = None) -> dict:
    count = 0
    named = 0
    missing_name = 0
    now = datetime.datetime.utcnow()
    for row in rows:
        material = (
            row
            if row.get("qianchuan_video_key") and ("raw_json" in row or "normalized_material_name" in row)
            else normalize_material(row, advertiser_id=advertiser_id)
        )
        adv_id = material.get("advertiser_id")
        material_id = material.get("material_id")
        video_key = material.get("qianchuan_video_key") or material_id
        if not adv_id or not video_key:
            continue

        existing = None
        if material_id:
            existing = (
                db.query(QianchuanMaterial)
                .filter_by(advertiser_id=adv_id, material_id=material_id)
                .first()
            )
        if not existing:
            existing = (
                db.query(QianchuanMaterial)
                .filter_by(advertiser_id=adv_id, qianchuan_video_key=video_key)
                .first()
            )
        if not existing:
            existing = QianchuanMaterial(
                advertiser_id=adv_id,
                qianchuan_video_key=video_key,
                created_at=now,
            )
            db.add(existing)

        existing.material_id = material_id or existing.material_id
        existing.aweme_item_id = material.get("aweme_item_id") or existing.aweme_item_id
        existing.material_type = material.get("material_type") or existing.material_type
        existing.cover_url = material.get("cover_url") or existing.cover_url
        if material.get("material_name"):
            existing.material_name = material["material_name"]
            existing.normalized_material_name = material.get("normalized_material_name")
            named += 1
        else:
            missing_name += 1
        existing.raw_json = material.get("raw_json") or row
        existing.updated_at = now
        count += 1
    db.commit()
    return {"written": count, "named": named, "missing_name": missing_name}


def upsert_material_assessments(db, rows: list[dict], advertiser_id: str | None = None) -> dict:
    count = 0
    high_quality = 0
    improvable = 0
    unknown = 0
    now = datetime.datetime.utcnow()
    for row in rows:
        assessment = (
            row
            if row.get("qianchuan_video_key") and "primary_assessment_label" in row
            else normalize_material_assessment(row, advertiser_id=advertiser_id)
        )
        adv_id = assessment.get("advertiser_id")
        video_key = assessment.get("qianchuan_video_key") or assessment.get("material_id")
        assessment_date = assessment.get("assessment_date")
        if not adv_id or not video_key or not assessment_date:
            continue

        existing = (
            db.query(QianchuanMaterialAssessment)
            .filter_by(
                advertiser_id=adv_id,
                qianchuan_video_key=video_key,
                assessment_date=assessment_date,
            )
            .first()
        )
        if not existing:
            existing = QianchuanMaterialAssessment(
                advertiser_id=adv_id,
                qianchuan_video_key=video_key,
                assessment_date=assessment_date,
                created_at=now,
            )
            db.add(existing)

        existing.material_id = assessment.get("material_id")
        existing.official_labels_json = assessment.get("official_labels_json") or []
        existing.primary_assessment_label = assessment.get("primary_assessment_label") or "unknown"
        existing.auxiliary_labels_json = assessment.get("auxiliary_labels_json") or []
        existing.is_high_quality = bool(assessment.get("is_high_quality"))
        existing.is_improvable = bool(assessment.get("is_improvable"))
        existing.raw_json = assessment.get("raw_json") or row
        existing.updated_at = now
        high_quality += 1 if existing.is_high_quality else 0
        improvable += 1 if existing.is_improvable else 0
        unknown += 1 if existing.primary_assessment_label == "unknown" else 0
        count += 1

    db.commit()
    return {
        "written": count,
        "high_quality": high_quality,
        "improvable": improvable,
        "unknown": unknown,
    }


def ensure_material_from_metric(db, metric: dict, material_cache: dict | None = None):
    material_name = metric.get("material_name")
    adv_id = metric.get("advertiser_id")
    video_key = metric.get("qianchuan_video_key")
    if not adv_id or not video_key:
        return
    cache_key = (adv_id, video_key)
    if material_cache is not None and cache_key in material_cache:
        existing = material_cache[cache_key]
    else:
        existing = (
            db.query(QianchuanMaterial)
            .filter_by(advertiser_id=adv_id, qianchuan_video_key=video_key)
            .first()
        )
    now = datetime.datetime.utcnow()
    if not existing:
        existing = QianchuanMaterial(
            advertiser_id=adv_id,
            qianchuan_video_key=video_key,
            created_at=now,
        )
        db.add(existing)
    if material_cache is not None:
        material_cache[cache_key] = existing
    existing.material_id = metric.get("material_id") or existing.material_id
    if material_name:
        existing.material_name = material_name
        existing.normalized_material_name = normalize_video_name(material_name)
    existing.material_type = metric.get("material_type") or existing.material_type
    existing.updated_at = now


def upsert_metrics(db, rows: list[dict], advertiser_id: str | None = None) -> int:
    count = 0
    now = datetime.datetime.utcnow()
    material_cache = {}
    metric_cache = {}
    for row in rows:
        metric = normalize_metric(row, advertiser_id=advertiser_id)
        adv_id = metric.get("advertiser_id")
        video_key = metric.get("qianchuan_video_key")
        stat_date = metric.get("stat_date")
        if not adv_id or not video_key or not stat_date:
            continue
        ensure_material_from_metric(db, metric, material_cache=material_cache)
        metric_key = (adv_id, video_key, stat_date)
        if metric_key in metric_cache:
            existing = metric_cache[metric_key]
        else:
            existing = (
                db.query(QianchuanVideoMetricDaily)
                .filter_by(advertiser_id=adv_id, qianchuan_video_key=video_key, stat_date=stat_date)
                .first()
            )
        if not existing:
            existing = QianchuanVideoMetricDaily(
                advertiser_id=adv_id,
                qianchuan_video_key=video_key,
                stat_date=stat_date,
                created_at=now,
            )
            db.add(existing)
        metric_cache[metric_key] = existing
        existing.material_id = metric.get("material_id")
        existing.spend = metric.get("spend")
        existing.impressions = metric.get("impressions")
        existing.clicks = metric.get("clicks")
        existing.ctr = metric.get("ctr")
        existing.conversions = metric.get("conversions")
        existing.cvr = metric.get("cvr")
        existing.roas = metric.get("roas")
        existing.orders = metric.get("orders")
        existing.pay_amount = metric.get("pay_amount")
        existing.raw_json = metric.get("raw_json")
        existing.updated_at = now
        count += 1
    db.commit()
    return count


def delete_metrics_for_window(db, advertiser_id: str | None, start_date: datetime.date | None, end_date: datetime.date | None) -> int:
    if not advertiser_id or not start_date or not end_date:
        return 0
    deleted = (
        db.query(QianchuanVideoMetricDaily)
        .filter(
            QianchuanVideoMetricDaily.advertiser_id == advertiser_id,
            QianchuanVideoMetricDaily.stat_date >= start_date,
            QianchuanVideoMetricDaily.stat_date <= end_date,
        )
        .delete(synchronize_session=False)
    )
    db.flush()
    return int(deleted or 0)


def fetch_rows(mode, advertiser_id, start_date, end_date, fixture, page_size):
    if fixture:
        return load_fixture(fixture)
    service = QianchuanAPIService()
    if mode == "accounts":
        return service.fetch_accounts(page_size=page_size)
    if mode == "shop-advertisers":
        return service.fetch_shop_advertisers(shop_id=settings.QIANCHUAN_SHOP_ID, page_size=page_size)
    if mode == "materials":
        return service.fetch_materials(advertiser_id=advertiser_id, page_size=page_size)
    if mode == "material-names":
        db = SessionLocal()
        try:
            material_ids = material_ids_for_name_sync(db, advertiser_id=advertiser_id)
        finally:
            db.close()
        if not material_ids:
            return []
        return service.fetch_material_names(
            advertiser_id=advertiser_id,
            start_date=start_date,
            end_date=end_date,
            material_ids=material_ids,
            page_size=page_size,
        )
    if mode == "material-assessments":
        db = SessionLocal()
        try:
            material_ids = material_ids_for_assessment_sync(db, advertiser_id=advertiser_id)
        finally:
            db.close()
        if not material_ids:
            return []
        return service.fetch_material_assessments(
            advertiser_id=advertiser_id,
            material_ids=material_ids,
            page_size=page_size,
        )
    if mode == "material-metrics":
        return service.fetch_material_report_metrics(
            advertiser_id=advertiser_id,
            start_date=start_date,
            end_date=end_date,
            page_size=page_size,
        )
    if mode == "metrics":
        return service.fetch_metrics(
            advertiser_id=advertiser_id,
            start_date=start_date,
            end_date=end_date,
            page_size=page_size,
        )
    raise ValueError(f"unsupported mode: {mode}")


def check_report_config(advertiser_id: str) -> dict:
    service = QianchuanAPIService()
    payload = service.fetch_report_config(advertiser_id=advertiser_id)
    configs = payload.get("data", {}).get("custom_config_datas", []) if isinstance(payload, dict) else []
    dimensions = set()
    metrics = set()
    for config in configs:
        for item in config.get("dimensions", []) or []:
            if item.get("field"):
                dimensions.add(item["field"])
        for item in config.get("metrics", []) or []:
            if item.get("field"):
                metrics.add(item["field"])
    required_dimensions = {"stat_time_day", "roi2_material_video_name", "material_id"}
    required_metrics = {
        "stat_cost_for_roi2",
        "live_show_count_for_roi2_v2",
        "live_watch_count_for_roi2_v2",
        "total_pay_order_count_for_roi2",
        "total_pay_order_gmv_include_coupon_for_roi2",
        "total_prepay_and_pay_order_roi2",
    }
    return {
        "data_topic": settings.QIANCHUAN_REPORT_DATA_TOPIC,
        "dimensions_count": len(dimensions),
        "metrics_count": len(metrics),
        "dimensions_found": sorted(dimensions),
        "metrics_found": sorted(metrics),
        "missing_dimensions": sorted(required_dimensions - dimensions),
        "missing_metrics": sorted(required_metrics - metrics),
    }


def compact_report_config_summary(summary: dict) -> dict:
    return {
        "data_topic": summary.get("data_topic"),
        "dimensions_count": summary.get("dimensions_count", len(summary.get("dimensions_found", []))),
        "metrics_count": summary.get("metrics_count", len(summary.get("metrics_found", []))),
        "missing_dimensions": summary.get("missing_dimensions", []),
        "missing_metrics": summary.get("missing_metrics", []),
    }


def sync_one(mode, advertiser_id=None, start_date=None, end_date=None, fixture=None, page_size=100) -> dict:
    db = SessionLocal()
    parsed_start = datetime.datetime.strptime(start_date, "%Y-%m-%d").date() if start_date else None
    parsed_end = datetime.datetime.strptime(end_date, "%Y-%m-%d").date() if end_date else None
    sync_run = create_sync_run(
        db,
        sync_type=mode,
        advertiser_id=advertiser_id,
        start_date=parsed_start,
        end_date=parsed_end,
        params={
            "mode": mode,
            "advertiser_id": advertiser_id,
            "start_date": start_date,
            "end_date": end_date,
            "fixture": fixture,
        },
    )
    try:
        if mode == "report-config":
            if not advertiser_id:
                raise ValueError("--advertiser-id is required for report-config")
            summary = check_report_config(advertiser_id)
            status = "success" if not summary["missing_dimensions"] and not summary["missing_metrics"] else "failed"
            finish_sync_run(
                db,
                sync_run,
                status,
                summary=summary,
                error_message=None if status == "success" else "required report fields are missing",
            )
            if status != "success":
                raise RuntimeError(f"required report fields are missing: {summary}")
            return compact_report_config_summary(summary)

        api_warning = None
        try:
            rows = fetch_rows(mode, advertiser_id, start_date, end_date, fixture, page_size)
        except QianchuanAPIError as exc:
            if mode not in {"material-names", "material-assessments"}:
                raise
            rows = []
            api_warning = str(exc)
        deleted = 0
        if mode in {"accounts", "shop-advertisers"}:
            written = upsert_accounts(db, rows)
        elif mode == "materials":
            written = upsert_materials(db, rows, advertiser_id=advertiser_id)
        elif mode == "material-names":
            name_summary = upsert_material_names(db, rows, advertiser_id=advertiser_id)
            written = name_summary["written"]
        elif mode == "material-assessments":
            assessment_summary = upsert_material_assessments(db, rows, advertiser_id=advertiser_id)
            written = assessment_summary["written"]
        elif mode in {"metrics", "material-metrics"}:
            if rows:
                deleted = delete_metrics_for_window(db, advertiser_id, parsed_start, parsed_end)
            written = upsert_metrics(db, rows, advertiser_id=advertiser_id)
        else:
            raise ValueError(f"unsupported mode: {mode}")
        summary = {"fetched": len(rows), "written": written}
        if mode in {"metrics", "material-metrics"}:
            summary["deleted_existing"] = deleted
        if mode == "material-names":
            summary.update(name_summary)
            if api_warning:
                summary["api_warning"] = api_warning
        if mode == "material-assessments":
            summary.update(assessment_summary)
            if api_warning:
                summary["api_warning"] = api_warning
        finish_sync_run(db, sync_run, "success", summary=summary)
        return summary
    except Exception as exc:
        db.rollback()
        finish_sync_run(db, sync_run, "failed", error_message=str(exc))
        raise
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="Sync Qianchuan API data")
    parser.add_argument(
        "--mode",
        required=True,
        choices=[
            "accounts",
            "shop-advertisers",
            "report-config",
            "materials",
            "material-names",
            "material-assessments",
            "metrics",
            "material-metrics",
            "all",
        ],
    )
    parser.add_argument("--advertiser-id", help="Qianchuan advertiser id")
    parser.add_argument("--start-date", help="YYYY-MM-DD for metrics")
    parser.add_argument("--end-date", help="YYYY-MM-DD for metrics")
    parser.add_argument("--fixture", help="Local JSON fixture for the selected mode")
    parser.add_argument("--page-size", type=int, default=100)
    args = parser.parse_args()

    if args.mode == "all":
        if not args.start_date or not args.end_date:
            raise SystemExit("--start-date and --end-date are required for --mode all")
        advertiser_ids = [args.advertiser_id] if args.advertiser_id else []
        if not advertiser_ids and settings.QIANCHUAN_SHOP_ID:
            advertiser_ids = advertiser_ids_from_shop()
        if not advertiser_ids:
            advertiser_ids = advertiser_ids_from_settings()
        if not advertiser_ids:
            raise SystemExit("--advertiser-id, QIANCHUAN_ADVERTISER_IDS, or QIANCHUAN_SHOP_ID is required for --mode all")
        print("accounts:", sync_one("accounts", fixture=args.fixture, page_size=args.page_size))
        if settings.QIANCHUAN_SHOP_ID:
            print("shop-advertisers:", sync_one("shop-advertisers", page_size=args.page_size))
        summary = {"metrics_success": 0, "metrics_failed": 0, "failures": []}
        for advertiser_id in advertiser_ids:
            try:
                print("report-config:", advertiser_id, sync_one("report-config", advertiser_id=advertiser_id))
                print(
                    "metrics:",
                    advertiser_id,
                    sync_one(
                        "metrics",
                        advertiser_id=advertiser_id,
                        start_date=args.start_date,
                        end_date=args.end_date,
                        page_size=args.page_size,
                    ),
                )
                summary["metrics_success"] += 1
            except Exception as exc:
                summary["metrics_failed"] += 1
                summary["failures"].append({"advertiser_id": advertiser_id, "error": str(exc)})
                print("metrics_failed:", advertiser_id, exc)
        print("all_summary:", summary)
        return

    if args.mode in {"materials", "material-names", "material-assessments", "metrics", "material-metrics", "report-config"} and not args.advertiser_id:
        raise SystemExit(f"--advertiser-id is required for {args.mode}")
    if args.mode in {"material-names", "metrics", "material-metrics"} and (not args.start_date or not args.end_date):
        raise SystemExit(f"--start-date and --end-date are required for {args.mode}")

    print(
        sync_one(
            args.mode,
            advertiser_id=args.advertiser_id,
            start_date=args.start_date,
            end_date=args.end_date,
            fixture=args.fixture,
            page_size=args.page_size,
        )
    )


if __name__ == "__main__":
    main()
