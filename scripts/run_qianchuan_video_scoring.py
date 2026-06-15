#!/usr/bin/env python3
"""Run the Qianchuan-to-local-video scoring workflow end to end."""
import argparse
import csv
import datetime
import json
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import settings
from models.db import (
    QianchuanMaterial,
    QianchuanVideoLink,
    QianchuanVideoMetricDaily,
    QianchuanVideoPerformance,
    SessionLocal,
    Video,
    init_db,
)
from scripts.build_qianchuan_ranking import build_ranking
from scripts.export_qianchuan_ranking import load_ranking
from scripts.import_qianchuan_material_names import import_material_names
from scripts.match_qianchuan_videos import exact_name_key, export_candidates, import_confirmed, match_videos
from scripts.scan_local_video_names import scan_local_video_csv, scan_local_video_names
from scripts.sync_qianchuan_api import sync_one
from services.qianchuan_api_service import QianchuanAPIService, normalize_metric
from services.qianchuan_utils import csv_safe_row


ENHANCED_METRICS = [
    "video_play_duration_3s_rate_for_roi2",
    "video_play_finish_rate_for_roi2_v2",
    "basic_stat_cost_for_roi2_v2",
    "live_cvr_rate_for_roi2_v2",
    "live_convert_rate_for_roi2_v2",
]


def decimal_to_float(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return value


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=decimal_to_float),
        encoding="utf-8",
    )


def write_ranking_csv(path: Path, items: list[dict]) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    fallback_fields = [
        "rank",
        "video_id",
        "file_name",
        "advertiser_id",
        "qianchuan_video_key",
        "material_id",
        "material_name",
        "date_start",
        "date_end",
        "avg_roas",
        "total_spend",
        "total_pay_amount",
        "total_impressions",
        "total_clicks",
        "total_conversions",
        "total_orders",
        "raw_operation_score",
        "score_calibration_multiplier",
        "operation_score",
        "priority_band",
        "sort_score",
        "data_confidence",
    ]
    fieldnames = list(items[0].keys()) if items else fallback_fields
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(csv_safe_row(item) for item in items)
    return {"output": str(path), "rows": len(items)}


def month_window(month_text: str) -> tuple[str, str]:
    start = datetime.datetime.strptime(month_text, "%Y-%m").date().replace(day=1)
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return start.isoformat(), end.isoformat()


def shift_month(month_start: datetime.date, delta: int) -> datetime.date:
    month_index = month_start.year * 12 + (month_start.month - 1) + delta
    year = month_index // 12
    month = month_index % 12 + 1
    return datetime.date(year, month, 1)


def material_history_windows(end_date: str, months: int) -> list[tuple[str, str]]:
    if months <= 0:
        return []
    current_month = datetime.datetime.strptime(end_date, "%Y-%m-%d").date().replace(day=1)
    windows = []
    for index in range(months):
        start = shift_month(current_month, -index)
        end = shift_month(start, 1)
        windows.append((start.isoformat(), end.isoformat()))
    return windows


def default_probe_months(count: int = 6) -> list[str]:
    month_start = datetime.date.today().replace(day=1)
    months = []
    for _ in range(count):
        months.append(month_start.strftime("%Y-%m"))
        if month_start.month == 1:
            month_start = month_start.replace(year=month_start.year - 1, month=12)
        else:
            month_start = month_start.replace(month=month_start.month - 1)
    return months


def parse_probe_months(value: str | None) -> list[str]:
    if not value:
        return default_probe_months()
    months = [item.strip() for item in value.split(",") if item.strip()]
    if not months:
        return default_probe_months()
    for month in months:
        datetime.datetime.strptime(month, "%Y-%m")
    return months


def metric_totals(rows: list[dict]) -> dict:
    normalized_rows = []
    for row in rows:
        normalized = normalize_metric(row, advertiser_id=str(row.get("advertiser_id") or ""))
        normalized_rows.append(normalized)

    total_spend = sum((row.get("spend") or Decimal("0")) for row in normalized_rows)
    total_pay_amount = sum((row.get("pay_amount") or Decimal("0")) for row in normalized_rows)
    total_orders = sum(int(row.get("orders") or 0) for row in normalized_rows)
    total_clicks = sum(int(row.get("clicks") or 0) for row in normalized_rows)
    total_impressions = sum(int(row.get("impressions") or 0) for row in normalized_rows)
    return {
        "rows": len(rows),
        "total_spend": total_spend,
        "total_pay_amount": total_pay_amount,
        "total_orders": total_orders,
        "total_clicks": total_clicks,
        "total_impressions": total_impressions,
        "has_effective_metrics": total_spend > 0 or total_pay_amount > 0 or total_orders > 0,
    }


def db_metric_totals(advertiser_id: str, start_date: str, end_date: str) -> dict:
    parsed_start = datetime.datetime.strptime(start_date, "%Y-%m-%d").date()
    parsed_end = datetime.datetime.strptime(end_date, "%Y-%m-%d").date()
    db = SessionLocal()
    try:
        metrics = (
            db.query(QianchuanVideoMetricDaily)
            .filter(
                QianchuanVideoMetricDaily.advertiser_id == advertiser_id,
                QianchuanVideoMetricDaily.stat_date >= parsed_start,
                QianchuanVideoMetricDaily.stat_date <= parsed_end,
            )
            .all()
        )
        total_spend = sum((Decimal(metric.spend or 0)) for metric in metrics)
        total_pay_amount = sum((Decimal(metric.pay_amount or 0)) for metric in metrics)
        total_orders = sum(int(metric.orders or 0) for metric in metrics)
        total_clicks = sum(int(metric.clicks or 0) for metric in metrics)
        total_impressions = sum(int(metric.impressions or 0) for metric in metrics)
        return {
            "rows": len(metrics),
            "total_spend": total_spend,
            "total_pay_amount": total_pay_amount,
            "total_orders": total_orders,
            "total_clicks": total_clicks,
            "total_impressions": total_impressions,
            "has_effective_metrics": total_spend > 0 or total_pay_amount > 0 or total_orders > 0,
        }
    finally:
        db.close()


def probe_latest_window(advertiser_id: str, months: list[str], page_size: int) -> dict:
    service = QianchuanAPIService()
    attempts = []
    selected = None
    for month in months:
        start_date, end_date = month_window(month)
        try:
            rows = service.fetch_material_report_metrics(
                advertiser_id=advertiser_id,
                start_date=start_date,
                end_date=end_date,
                page_size=page_size,
            )
            totals = metric_totals(rows)
            attempt = {
                "month": month,
                "start_date": start_date,
                "end_date": end_date,
                **totals,
                "error": None,
            }
        except Exception as exc:
            totals = db_metric_totals(advertiser_id, start_date, end_date)
            attempt = {
                "month": month,
                "start_date": start_date,
                "end_date": end_date,
                **totals,
                "source": "database_cache" if totals["has_effective_metrics"] else "api_failed_no_cache",
                "error": str(exc),
            }
        attempts.append(attempt)
        if attempt.get("has_effective_metrics") and selected is None:
            selected = {
                "month": month,
                "start_date": start_date,
                "end_date": end_date,
                "rows": attempt["rows"],
                "source": attempt.get("source", "api"),
            }
            break
    return {"selected": selected, "attempts": attempts}


def has_confirmations(path: Path) -> bool:
    if not path.exists():
        return False
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if "confirm_status" not in (reader.fieldnames or []):
            return False
        for row in reader:
            if (row.get("confirm_status") or "").strip().lower() in {"matched", "rejected"}:
                return True
    return False


def import_existing_confirmations(export_dir: Path, candidates_path: Path, confirmed_csv: str | None) -> dict:
    sources = []
    if confirmed_csv:
        sources.append(Path(confirmed_csv).expanduser().resolve())
    sources.append(export_dir / "candidates_confirmed.csv")
    if has_confirmations(candidates_path):
        sources.append(candidates_path)

    summary = {"imported": False, "source": None, "result": None}
    for source in sources:
        if not source.exists() or not has_confirmations(source):
            continue
        summary["result"] = import_confirmed(str(source))
        summary["source"] = str(source)
        summary["imported"] = True
        break
    return summary


def parse_iso_datetime(value: str | None):
    if not value:
        return None
    return datetime.datetime.fromisoformat(value)


def db_counts(advertiser_id: str | None = None, source_dir: str | None = None, seen_after: str | None = None) -> dict:
    db = SessionLocal()
    try:
        metrics_query = db.query(QianchuanVideoMetricDaily)
        materials_query = db.query(QianchuanMaterial)
        links_query = db.query(QianchuanVideoLink)
        performance_query = db.query(QianchuanVideoPerformance)
        videos_query = db.query(Video)
        normalized_source_dir = str(Path(source_dir).expanduser().resolve()) if source_dir else None
        if normalized_source_dir:
            videos_query = videos_query.filter(Video.source_dir == normalized_source_dir)
        parsed_seen_after = parse_iso_datetime(seen_after)
        if parsed_seen_after:
            videos_query = videos_query.filter(Video.last_seen_at >= parsed_seen_after)
        if normalized_source_dir or parsed_seen_after:
            video_ids = [video_id for (video_id,) in videos_query.with_entities(Video.video_id).all()]
            links_query = links_query.filter(QianchuanVideoLink.video_id.in_(video_ids or [-1]))
            performance_query = performance_query.filter(QianchuanVideoPerformance.video_id.in_(video_ids or [-1]))
        if advertiser_id:
            metrics_query = metrics_query.filter(QianchuanVideoMetricDaily.advertiser_id == advertiser_id)
            materials_query = materials_query.filter(QianchuanMaterial.advertiser_id == advertiser_id)
            links_query = links_query.filter(QianchuanVideoLink.advertiser_id == advertiser_id)
            performance_query = performance_query.filter(QianchuanVideoPerformance.advertiser_id == advertiser_id)
        return {
            "videos_total": videos_query.count(),
            "qianchuan_materials_total": materials_query.count(),
            "metrics_total": metrics_query.count(),
            "matched_links_total": links_query.filter(QianchuanVideoLink.match_status == "matched").count(),
            "pending_links_total": links_query.filter(QianchuanVideoLink.match_status == "pending").count(),
            "performance_total": performance_query.count(),
        }
    finally:
        db.close()


def metric_coverage_summary(advertiser_id: str, start_date: str, end_date: str) -> dict:
    parsed_start = datetime.datetime.strptime(start_date, "%Y-%m-%d").date()
    parsed_end = datetime.datetime.strptime(end_date, "%Y-%m-%d").date()
    db = SessionLocal()
    try:
        rows = (
            db.query(QianchuanVideoMetricDaily.raw_json)
            .filter(
                QianchuanVideoMetricDaily.advertiser_id == advertiser_id,
                QianchuanVideoMetricDaily.stat_date >= parsed_start,
                QianchuanVideoMetricDaily.stat_date <= parsed_end,
            )
            .all()
        )
        total = len(rows)
        field_counts = {field: 0 for field in ENHANCED_METRICS}
        enhanced_rows = 0
        for (raw_json,) in rows:
            raw = raw_json or {}
            if not isinstance(raw, dict):
                continue
            row_has_enhanced = False
            for field in ENHANCED_METRICS:
                value = raw.get(field)
                if value not in (None, ""):
                    field_counts[field] += 1
                    row_has_enhanced = True
            if row_has_enhanced:
                enhanced_rows += 1
        coverage = "enhanced" if enhanced_rows else "basic"
        return {
            "coverage": coverage,
            "metrics_total": total,
            "enhanced_rows": enhanced_rows,
            "field_counts": field_counts,
        }
    finally:
        db.close()


def sync_material_history(advertiser_id: str, end_date: str, months: int, page_size: int) -> dict:
    summary = {
        "months": months,
        "windows": [],
        "fetched": 0,
        "written": 0,
        "deleted_existing": 0,
        "success": 0,
        "failed": 0,
        "cached": 0,
    }
    for start, end in material_history_windows(end_date, months):
        item = {"start_date": start, "end_date": end}
        try:
            result = sync_one(
                "material-metrics",
                advertiser_id=advertiser_id,
                start_date=start,
                end_date=end,
                page_size=page_size,
            )
            item.update(result)
            item["status"] = "success"
            summary["success"] += 1
            summary["fetched"] += int(result.get("fetched") or 0)
            summary["written"] += int(result.get("written") or 0)
            summary["deleted_existing"] += int(result.get("deleted_existing") or 0)
        except Exception as exc:
            cached_totals = db_metric_totals(advertiser_id, start, end)
            item.update(cached_totals)
            item["error"] = str(exc)
            if cached_totals["has_effective_metrics"]:
                item["status"] = "cached"
                summary["cached"] += 1
            else:
                item["status"] = "failed"
                summary["failed"] += 1
        summary["windows"].append(item)
    return summary


def name_match_diagnostics(
    advertiser_id: str,
    source_dir: str,
    seen_after: str,
    start_date: str,
    end_date: str,
    example_limit: int = 20,
) -> dict:
    parsed_seen_after = parse_iso_datetime(seen_after)
    parsed_start = datetime.datetime.strptime(start_date, "%Y-%m-%d").date()
    parsed_end = datetime.datetime.strptime(end_date, "%Y-%m-%d").date()
    db = SessionLocal()
    try:
        video_query = db.query(Video).filter(Video.source_dir == source_dir)
        if parsed_seen_after:
            video_query = video_query.filter(Video.last_seen_at >= parsed_seen_after)
        videos = video_query.all()
        materials = (
            db.query(QianchuanMaterial)
            .filter(
                QianchuanMaterial.advertiser_id == advertiser_id,
                QianchuanMaterial.material_name.isnot(None),
            )
            .all()
        )
        metric_keys = {
            key
            for (key,) in db.query(QianchuanVideoMetricDaily.qianchuan_video_key)
            .filter(
                QianchuanVideoMetricDaily.advertiser_id == advertiser_id,
                QianchuanVideoMetricDaily.stat_date >= parsed_start,
                QianchuanVideoMetricDaily.stat_date <= parsed_end,
            )
            .distinct()
            .all()
        }

        materials_by_name = {}
        for material in materials:
            key = exact_name_key(material.material_name)
            if key:
                materials_by_name.setdefault(key, []).append(material)

        video_name_counts = {}
        for video in videos:
            key = exact_name_key(video.file_name)
            if key:
                video_name_counts[key] = video_name_counts.get(key, 0) + 1

        exact_rows = []
        auto_matchable = 0
        exact_with_metrics = 0
        ambiguous = 0
        for video in videos:
            key = exact_name_key(video.file_name)
            if not key:
                continue
            matched_materials = materials_by_name.get(key, [])
            if not matched_materials:
                continue
            is_unique_video_name = video_name_counts.get(key) == 1
            is_unique_material_name = len(matched_materials) == 1
            if is_unique_video_name and is_unique_material_name:
                auto_matchable += 1
            else:
                ambiguous += 1
            for material in matched_materials:
                has_metrics = material.qianchuan_video_key in metric_keys
                if has_metrics:
                    exact_with_metrics += 1
                if len(exact_rows) < example_limit:
                    exact_rows.append(
                        {
                            "file_name": video.file_name,
                            "material_name": material.material_name,
                            "material_id": material.material_id,
                            "qianchuan_video_key": material.qianchuan_video_key,
                            "auto_matchable": is_unique_video_name and is_unique_material_name,
                            "has_metrics_in_window": has_metrics,
                        }
                    )

        return {
            "local_videos_scanned": len(videos),
            "qianchuan_materials_named": len(materials),
            "distinct_local_names": len(video_name_counts),
            "distinct_material_names": len(materials_by_name),
            "exact_name_candidates": sum(len(materials_by_name.get(exact_name_key(video.file_name), [])) for video in videos),
            "auto_matchable_exact_names": auto_matchable,
            "ambiguous_exact_names": ambiguous,
            "exact_name_candidates_with_metrics": exact_with_metrics,
            "examples": exact_rows,
        }
    finally:
        db.close()


def resolve_window(args) -> dict:
    if args.start_date and args.end_date:
        return {
            "selected": {
                "start_date": args.start_date,
                "end_date": args.end_date,
                "month": None,
                "rows": None,
                "manual": True,
            },
            "attempts": [],
        }
    if args.start_date or args.end_date:
        raise SystemExit("--start-date and --end-date must be provided together")
    months = parse_probe_months(args.probe_months)
    result = probe_latest_window(args.advertiser_id, months, page_size=args.page_size)
    return result


def run_workflow(args) -> dict:
    export_dir = Path(args.export_dir).expanduser().resolve()
    export_dir.mkdir(parents=True, exist_ok=True)
    candidates_path = export_dir / "candidates.csv"
    ranking_path = export_dir / "ranking.csv"
    health_path = export_dir / "health_report.json"

    report = {
        "advertiser_id": args.advertiser_id,
        "input_dir": args.input_dir,
        "local_video_csv": args.local_video_csv,
        "export_dir": str(export_dir),
        "metric_coverage": "basic",
        "enhanced_metrics_pending": ENHANCED_METRICS,
        "steps": {},
        "warnings": [],
    }

    window_result = resolve_window(args)
    selected = window_result["selected"]
    report["window_probe"] = window_result
    if not selected and args.allow_zero_window:
        zero_fallback = next((attempt for attempt in window_result["attempts"] if attempt.get("rows", 0) > 0), None)
        if zero_fallback:
            selected = {
                "month": zero_fallback["month"],
                "start_date": zero_fallback["start_date"],
                "end_date": zero_fallback["end_date"],
                "rows": zero_fallback["rows"],
                "zero_metric_fallback": True,
            }
            report["warnings"].append("no effective metric window found; using latest non-empty zero-metric window because --allow-zero-window was set")
    report["selected_window"] = selected

    if not selected:
        report["warnings"].append("no effective Qianchuan metric window found in probe months")
        report["steps"]["db_counts"] = db_counts(args.advertiser_id)
        write_json(health_path, report)
        raise SystemExit(f"no effective Qianchuan metric window found; health_report written: {health_path}")

    if args.dry_run:
        if args.local_video_csv:
            report["steps"]["scan_local_videos"] = scan_local_video_csv(args.local_video_csv, dry_run=True)
        else:
            report["steps"]["scan_local_videos"] = scan_local_video_names(args.input_dir, dry_run=True)
        report["steps"]["db_counts"] = db_counts(
            args.advertiser_id,
            source_dir=report["steps"]["scan_local_videos"]["input_dir"],
        )
        write_json(health_path, report)
        print(json.dumps(report, ensure_ascii=False, indent=2, default=decimal_to_float))
        return report

    init_db()

    start_date = selected["start_date"]
    end_date = selected["end_date"]
    if args.material_history_months > 0:
        report["steps"]["sync_material_history"] = sync_material_history(
            args.advertiser_id,
            end_date=end_date,
            months=args.material_history_months,
            page_size=args.page_size,
        )
        if report["steps"]["sync_material_history"]["failed"]:
            report["warnings"].append(
                f"{report['steps']['sync_material_history']['failed']} material history windows failed without cache"
            )

    if args.skip_material_metrics_sync:
        report["steps"]["sync_material_metrics"] = {
            "skipped": True,
            "using_cached_metrics": True,
            **db_metric_totals(args.advertiser_id, start_date, end_date),
        }
    else:
        try:
            report["steps"]["sync_material_metrics"] = sync_one(
                "material-metrics",
                advertiser_id=args.advertiser_id,
                start_date=start_date,
                end_date=end_date,
                page_size=args.page_size,
            )
        except Exception as exc:
            cached_totals = db_metric_totals(args.advertiser_id, start_date, end_date)
            if not cached_totals["has_effective_metrics"]:
                raise
            report["steps"]["sync_material_metrics"] = {
                "error": str(exc),
                "using_cached_metrics": True,
                **cached_totals,
            }
            report["warnings"].append("Qianchuan API sync failed; using existing cached metrics in database for scoring")
    report["steps"]["metric_coverage"] = metric_coverage_summary(args.advertiser_id, start_date, end_date)
    report["metric_coverage"] = report["steps"]["metric_coverage"]["coverage"]

    if args.skip_material_names_sync:
        report["steps"]["sync_material_names"] = {"skipped": True, "using_existing_material_names": True}
    else:
        try:
            report["steps"]["sync_material_names"] = sync_one(
                "material-names",
                advertiser_id=args.advertiser_id,
                start_date=start_date,
                end_date=end_date,
                page_size=args.page_size,
            )
        except Exception as exc:
            report["steps"]["sync_material_names"] = {"error": str(exc)}
            report["warnings"].append("material names API failed; use --material-csv if names are missing")

    if args.material_csv:
        report["steps"]["import_material_csv"] = import_material_names(
            args.material_csv,
            advertiser_id=args.advertiser_id,
            dry_run=False,
        )

    if args.local_video_csv:
        report["steps"]["scan_local_videos"] = scan_local_video_csv(args.local_video_csv, dry_run=False)
    else:
        report["steps"]["scan_local_videos"] = scan_local_video_names(args.input_dir, dry_run=False)
    scoped_source_dir = report["steps"]["scan_local_videos"]["input_dir"]
    scan_seen_after = report["steps"]["scan_local_videos"]["scan_started_at"]
    report["steps"]["name_match_diagnostics"] = name_match_diagnostics(
        args.advertiser_id,
        source_dir=scoped_source_dir,
        seen_after=scan_seen_after,
        start_date=start_date,
        end_date=end_date,
    )
    report["steps"]["import_confirmations"] = import_existing_confirmations(
        export_dir,
        candidates_path,
        args.confirmed_csv,
    )
    if args.auto_apply:
        report["steps"]["auto_match"] = match_videos(
            advertiser_id=args.advertiser_id,
            apply=True,
            start_date=start_date,
            end_date=end_date,
            source_dir=scoped_source_dir,
            seen_after=scan_seen_after,
        )
    else:
        report["steps"]["auto_match"] = {"applied": False}
    report["steps"]["export_candidates"] = export_candidates(
        str(candidates_path),
        advertiser_id=args.advertiser_id,
        start_date=start_date,
        end_date=end_date,
        max_candidates_per_video=args.max_candidates_per_video,
        source_dir=scoped_source_dir,
        seen_after=scan_seen_after,
    )
    report["steps"]["build_ranking"] = build_ranking(
        start_date,
        end_date,
        advertiser_id=args.advertiser_id,
        source_dir=scoped_source_dir,
        seen_after=scan_seen_after,
    )

    ranking_items = load_ranking(
        limit=args.top,
        advertiser_id=args.advertiser_id,
        start_date=start_date,
        end_date=end_date,
        source_dir=scoped_source_dir,
        seen_after=scan_seen_after,
    )
    report["steps"]["export_ranking"] = write_ranking_csv(ranking_path, ranking_items)
    report["steps"]["db_counts"] = db_counts(args.advertiser_id, source_dir=scoped_source_dir, seen_after=scan_seen_after)

    if report["steps"]["db_counts"]["matched_links_total"] == 0:
        report["warnings"].append(
            "no matched local-video links yet; make local file names exactly equal Qianchuan material names or fill candidates.csv confirm_status"
        )
    if report["steps"]["name_match_diagnostics"]["auto_matchable_exact_names"] == 0:
        report["warnings"].append(
            "current scan has zero unique exact file-name matches against Qianchuan material names; ranking will stay empty until names match or candidates are confirmed"
        )
    if report["steps"]["export_ranking"]["rows"] == 0:
        report["warnings"].append("ranking.csv has no rows because no matched links have metrics in the selected window")

    write_json(health_path, report)
    print(f"selected_window: {start_date} ~ {end_date}")
    print(f"health_report: {health_path}")
    print(f"candidates_csv: {candidates_path}")
    print(f"ranking_csv: {ranking_path}")
    print(f"ranking_rows: {report['steps']['export_ranking']['rows']}")
    if report["warnings"]:
        print("warnings:")
        for warning in report["warnings"]:
            print(f"- {warning}")
    return report


def main():
    parser = argparse.ArgumentParser(description="Run Qianchuan local-video scoring workflow")
    parser.add_argument("--advertiser-id", default="1744002440663055")
    parser.add_argument("--auto-latest-window", action="store_true", help="Probe recent months and use newest effective window")
    parser.add_argument("--probe-months", help="Comma-separated months, newest first, e.g. 2026-06,2026-05,2026-04")
    parser.add_argument(
        "--start-date",
        "--date-start",
        dest="start_date",
        help="YYYY-MM-DD. Explicit scoring window start; overrides --auto-latest-window when paired with --end-date",
    )
    parser.add_argument(
        "--end-date",
        "--date-end",
        dest="end_date",
        help="YYYY-MM-DD. Explicit scoring window end; overrides --auto-latest-window when paired with --start-date",
    )
    parser.add_argument("--input-dir", default=settings.NAS_MOUNT_PATH)
    parser.add_argument("--local-video-csv", help="WizTree-style CSV containing a 文件名称 column; overrides --input-dir")
    parser.add_argument("--export-dir", default=settings.QIANCHUAN_INPUT_DIR)
    parser.add_argument("--material-csv", help="Optional Qianchuan backend export for material_id -> material_name")
    parser.add_argument("--confirmed-csv", help="Optional manually confirmed candidates CSV")
    parser.add_argument(
        "--material-history-months",
        type=int,
        default=6,
        help="Backfill Qianchuan material metrics month by month before scoring, so historical material names can be used for matching. Use 0 to disable.",
    )
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--top", type=int, default=100)
    parser.add_argument("--max-candidates-per-video", type=int, default=5)
    parser.add_argument("--skip-material-metrics-sync", action="store_true", help="Use cached metrics in database for the selected window")
    parser.add_argument("--skip-material-names-sync", action="store_true", help="Use existing material names instead of calling the material names API")
    parser.add_argument("--no-auto-apply", dest="auto_apply", action="store_false", help="Only export candidates; do not write auto matched/pending links")
    parser.add_argument("--allow-zero-window", action="store_true", help="Use the newest non-empty probe window even when spend/GMV/orders are all zero")
    parser.add_argument("--dry-run", action="store_true")
    parser.set_defaults(auto_apply=True)
    args = parser.parse_args()

    if not args.start_date and not args.end_date:
        args.auto_latest_window = True
    run_workflow(args)


if __name__ == "__main__":
    main()
