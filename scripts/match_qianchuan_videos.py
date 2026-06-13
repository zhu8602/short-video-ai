#!/usr/bin/env python3
"""Match local video file names to Qianchuan video/material identities."""
import argparse
import csv
import datetime
import sys
import unicodedata
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path

from sqlalchemy import or_

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from models.db import (
    QianchuanMaterial,
    QianchuanVideoLink,
    QianchuanVideoMetricDaily,
    SessionLocal,
    Video,
)
from services.qianchuan_utils import normalize_video_name


CANDIDATE_FIELDS = [
    "candidate_status",
    "confidence",
    "match_reason",
    "video_id",
    "file_name",
    "source_dir",
    "advertiser_id",
    "qianchuan_video_key",
    "material_id",
    "material_name",
    "spend",
    "pay_amount",
    "orders",
    "roas",
    "confirm_status",
]


ZERO = Decimal("0")


def parse_date(value: str | None):
    if not value:
        return None
    return datetime.datetime.strptime(value, "%Y-%m-%d").date()


def material_identity_values(material: QianchuanMaterial) -> set[str]:
    return {
        value
        for value in [
            material.qianchuan_video_key,
            material.material_id,
            material.aweme_item_id,
        ]
        if value
    }


def exact_name_key(value: str | None) -> str:
    """Compare full file/material names without removing dates, spaces, or suffix markers."""
    if not value:
        return ""
    return unicodedata.normalize("NFC", str(value).strip())


def decimal_sum(values) -> Decimal:
    total = ZERO
    for value in values:
        if value is not None:
            total += Decimal(value)
    return total


def int_sum(values) -> int:
    return sum(int(value or 0) for value in values)


def decimal_to_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return format(value.quantize(Decimal("0.0001")), "f").rstrip("0").rstrip(".")
    return str(value)


def load_metric_summaries(db, advertiser_id: str | None = None, start_date: str | None = None, end_date: str | None = None):
    query = db.query(QianchuanVideoMetricDaily)
    if advertiser_id:
        query = query.filter(QianchuanVideoMetricDaily.advertiser_id == advertiser_id)
    parsed_start = parse_date(start_date)
    parsed_end = parse_date(end_date)
    if parsed_start:
        query = query.filter(QianchuanVideoMetricDaily.stat_date >= parsed_start)
    if parsed_end:
        query = query.filter(QianchuanVideoMetricDaily.stat_date <= parsed_end)

    grouped = {}
    for metric in query.all():
        key = (metric.advertiser_id, metric.qianchuan_video_key)
        grouped.setdefault(key, []).append(metric)

    summaries = {}
    for key, metrics in grouped.items():
        spend = decimal_sum(metric.spend for metric in metrics)
        pay_amount = decimal_sum(metric.pay_amount for metric in metrics)
        orders = int_sum(metric.orders for metric in metrics)
        if spend > 0 and pay_amount > 0:
            roas = pay_amount / spend
        else:
            roas_values = [Decimal(metric.roas) for metric in metrics if metric.roas is not None]
            roas = sum(roas_values, ZERO) / Decimal(len(roas_values)) if roas_values else None
        summaries[key] = {
            "spend": spend,
            "pay_amount": pay_amount,
            "orders": orders,
            "roas": roas,
        }
    return summaries


def upsert_link(
    db,
    video: Video,
    material: QianchuanMaterial,
    match_method: str,
    confidence: int,
    status: str,
    note: str | None = None,
):
    existing = (
        db.query(QianchuanVideoLink)
        .filter_by(
            video_id=video.video_id,
            advertiser_id=material.advertiser_id,
            qianchuan_video_key=material.qianchuan_video_key,
        )
        .first()
    )
    now = datetime.datetime.utcnow()
    if not existing:
        existing = QianchuanVideoLink(
            video_id=video.video_id,
            advertiser_id=material.advertiser_id,
            qianchuan_video_key=material.qianchuan_video_key,
            created_at=now,
        )
        db.add(existing)
    existing.file_name = video.file_name
    existing.material_id = material.material_id
    existing.match_method = match_method
    existing.match_confidence = confidence
    existing.match_status = status
    existing.note = note
    existing.updated_at = now
    return existing


def reject_competing_pending_links(db, accepted_link: QianchuanVideoLink) -> int:
    rows = (
        db.query(QianchuanVideoLink)
        .filter(
            QianchuanVideoLink.link_id != accepted_link.link_id,
            QianchuanVideoLink.match_status == "pending",
            or_(
                QianchuanVideoLink.video_id == accepted_link.video_id,
                (
                    (QianchuanVideoLink.advertiser_id == accepted_link.advertiser_id)
                    & (QianchuanVideoLink.qianchuan_video_key == accepted_link.qianchuan_video_key)
                ),
            ),
        )
        .all()
    )
    now = datetime.datetime.utcnow()
    for row in rows:
        row.match_status = "rejected"
        row.note = "auto rejected after another candidate was confirmed"
        row.updated_at = now
    return len(rows)


def normalize_source_dir(source_dir: str | None) -> str | None:
    if not source_dir:
        return None
    return str(Path(source_dir).expanduser().resolve())


def parse_datetime(value: str | None):
    if not value:
        return None
    return datetime.datetime.fromisoformat(value)


def load_videos_and_materials(
    db,
    advertiser_id: str | None = None,
    source_dir: str | None = None,
    seen_after: str | None = None,
):
    video_query = db.query(Video).order_by(Video.video_id)
    normalized_source_dir = normalize_source_dir(source_dir)
    if normalized_source_dir:
        video_query = video_query.filter(Video.source_dir == normalized_source_dir)
    parsed_seen_after = parse_datetime(seen_after)
    if parsed_seen_after:
        video_query = video_query.filter(Video.last_seen_at >= parsed_seen_after)
    videos = video_query.all()
    material_query = db.query(QianchuanMaterial).order_by(QianchuanMaterial.material_row_id)
    if advertiser_id:
        material_query = material_query.filter(QianchuanMaterial.advertiser_id == advertiser_id)
    materials = material_query.all()
    return videos, materials


def candidate_row(
    video: Video,
    material: QianchuanMaterial | None,
    status: str,
    confidence: int,
    reason: str | None,
    metric_summaries: dict,
) -> dict:
    metric = metric_summaries.get((material.advertiser_id, material.qianchuan_video_key), {}) if material else {}
    return {
        "candidate_status": status,
        "confidence": confidence,
        "match_reason": reason or "",
        "video_id": video.video_id,
        "file_name": video.file_name,
        "source_dir": video.source_dir or "",
        "advertiser_id": material.advertiser_id if material else "",
        "qianchuan_video_key": material.qianchuan_video_key if material else "",
        "material_id": material.material_id if material else "",
        "material_name": material.material_name if material else "",
        "spend": decimal_to_text(metric.get("spend")),
        "pay_amount": decimal_to_text(metric.get("pay_amount")),
        "orders": metric.get("orders", ""),
        "roas": decimal_to_text(metric.get("roas")),
        "confirm_status": "",
    }


def generate_candidates(
    videos: list[Video],
    materials: list[QianchuanMaterial],
    metric_summaries: dict,
    max_candidates_per_video: int = 5,
    include_similar: bool = False,
) -> list[dict]:
    material_exact_counts = {}
    video_exact_counts = {}
    for material in materials:
        key = exact_name_key(material.material_name)
        if key:
            material_exact_counts[key] = material_exact_counts.get(key, 0) + 1
    for video in videos:
        key = exact_name_key(video.file_name)
        if key:
            video_exact_counts[key] = video_exact_counts.get(key, 0) + 1

    rows = []
    for video in videos:
        candidates: list[tuple[QianchuanMaterial, str, int, str, str]] = []
        seen = set()

        video_exact_name = exact_name_key(video.file_name)
        if video_exact_name:
            exact_matches = [
                material
                for material in materials
                if exact_name_key(material.material_name) == video_exact_name
            ]
            unique_exact = (
                len(exact_matches) == 1
                and material_exact_counts.get(video_exact_name) == 1
                and video_exact_counts.get(video_exact_name) == 1
            )
            for material in exact_matches:
                key = (material.advertiser_id, material.qianchuan_video_key)
                if key in seen:
                    continue
                candidates.append(
                    (
                        material,
                        "auto_exact_name",
                        100 if unique_exact else 90,
                        "matched" if unique_exact else "pending",
                        "local file name exactly equals Qianchuan material name"
                        if unique_exact
                        else "exact names are identical but not unique; needs confirmation",
                    )
                )
                seen.add(key)

        if video.external_video_key_hint:
            id_matches = [
                material for material in materials if video.external_video_key_hint in material_identity_values(material)
            ]
            for material in id_matches:
                key = (material.advertiser_id, material.qianchuan_video_key)
                if key in seen:
                    continue
                candidates.append(
                    (
                        material,
                        "manual_id_hint",
                        90 if len(id_matches) == 1 else 80,
                        "pending",
                        "file name contains a material/video id, but name is not an exact match; needs confirmation",
                    )
                )
                seen.add(key)

        if include_similar:
            similar_candidates = []
            for material in materials:
                key = (material.advertiser_id, material.qianchuan_video_key)
                if key in seen or not video.normalized_name or not material.normalized_material_name:
                    continue
                score = int(SequenceMatcher(None, video.normalized_name, material.normalized_material_name).ratio() * 100)
                if score >= 70:
                    similar_candidates.append(
                        (
                            material,
                            "auto_similar_name",
                            score,
                            "pending",
                            "name is similar but not exactly identical; needs manual confirmation",
                        )
                    )
            similar_candidates.sort(key=lambda item: item[2], reverse=True)
            candidates.extend(similar_candidates[:max_candidates_per_video])

        if not candidates:
            rows.append(candidate_row(video, None, "unmatched", 0, "no reliable material candidate", metric_summaries))
            continue

        candidates.sort(key=lambda item: item[2], reverse=True)
        for material, method, confidence, status, reason in candidates[:max_candidates_per_video]:
            row = candidate_row(video, material, status, confidence, reason, metric_summaries)
            row["match_method"] = method
            rows.append(row)
    return rows


def match_videos(
    advertiser_id: str | None = None,
    apply: bool = False,
    start_date: str | None = None,
    end_date: str | None = None,
    source_dir: str | None = None,
    seen_after: str | None = None,
    include_similar: bool = False,
) -> dict:
    db = SessionLocal()
    try:
        videos, materials = load_videos_and_materials(
            db,
            advertiser_id=advertiser_id,
            source_dir=source_dir,
            seen_after=seen_after,
        )
        metric_summaries = load_metric_summaries(db, advertiser_id=advertiser_id, start_date=start_date, end_date=end_date)
        candidates = generate_candidates(videos, materials, metric_summaries, include_similar=include_similar)

        summary = {
            "local_videos": len(videos),
            "qianchuan_materials": len(materials),
            "matched": 0,
            "pending": 0,
            "unmatched": 0,
            "rejected": 0,
            "applied": apply,
            "examples": [],
        }

        first_candidate_by_video = {}
        for row in candidates:
            first_candidate_by_video.setdefault(row["video_id"], row)
        for row in first_candidate_by_video.values():
            summary[row["candidate_status"]] += 1
            if len(summary["examples"]) < 20:
                summary["examples"].append(row)

        if apply:
            material_map = {
                (material.advertiser_id, material.qianchuan_video_key): material
                for material in materials
            }
            video_map = {video.video_id: video for video in videos}
            matched_video_ids = {
                int(row["video_id"])
                for row in candidates
                if row["candidate_status"] == "matched" and row.get("video_id")
            }
            matched_material_keys = {
                (row["advertiser_id"], row["qianchuan_video_key"])
                for row in candidates
                if row["candidate_status"] == "matched" and row.get("advertiser_id") and row.get("qianchuan_video_key")
            }
            for row in candidates:
                if row["candidate_status"] not in {"matched", "pending"}:
                    continue
                material_key = (row["advertiser_id"], row["qianchuan_video_key"])
                if row["candidate_status"] == "pending" and (
                    int(row["video_id"]) in matched_video_ids or material_key in matched_material_keys
                ):
                    continue
                video = video_map.get(int(row["video_id"]))
                material = material_map.get(material_key)
                if not video or not material:
                    continue
                link = upsert_link(
                    db,
                    video,
                    material,
                    row.get("match_method") or row["candidate_status"],
                    int(row["confidence"]),
                    row["candidate_status"],
                    row["match_reason"],
                )
                if row["candidate_status"] == "matched":
                    reject_competing_pending_links(db, link)
            db.commit()
        return summary
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def export_candidates(
    output: str,
    advertiser_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    max_candidates_per_video: int = 5,
    source_dir: str | None = None,
    seen_after: str | None = None,
    include_similar: bool = False,
) -> dict:
    db = SessionLocal()
    try:
        videos, materials = load_videos_and_materials(
            db,
            advertiser_id=advertiser_id,
            source_dir=source_dir,
            seen_after=seen_after,
        )
        metric_summaries = load_metric_summaries(db, advertiser_id=advertiser_id, start_date=start_date, end_date=end_date)
        rows = generate_candidates(
            videos,
            materials,
            metric_summaries,
            max_candidates_per_video=max_candidates_per_video,
            include_similar=include_similar,
        )
        output_path = Path(output).expanduser().resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = [*CANDIDATE_FIELDS, "match_method"]
        with output_path.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        return {
            "output": str(output_path),
            "local_videos": len(videos),
            "qianchuan_materials": len(materials),
            "candidates": len(rows),
        }
    finally:
        db.close()


def read_confirmed_rows(path: str) -> list[dict]:
    source = Path(path).expanduser().resolve()
    with source.open("r", encoding="utf-8-sig", newline="") as file:
        return [dict(row) for row in csv.DictReader(file)]


def material_from_confirmed_row(db, row: dict) -> QianchuanMaterial | None:
    advertiser_id = (row.get("advertiser_id") or "").strip()
    qianchuan_video_key = (row.get("qianchuan_video_key") or "").strip()
    material_id = (row.get("material_id") or "").strip()
    if not advertiser_id:
        return None
    query = db.query(QianchuanMaterial).filter(QianchuanMaterial.advertiser_id == advertiser_id)
    if qianchuan_video_key:
        material = query.filter(QianchuanMaterial.qianchuan_video_key == qianchuan_video_key).first()
        if material:
            return material
    if material_id:
        material = query.filter(QianchuanMaterial.material_id == material_id).first()
        if material:
            return material
        now = datetime.datetime.utcnow()
        material_name = (row.get("material_name") or "").strip() or None
        material = QianchuanMaterial(
            advertiser_id=advertiser_id,
            qianchuan_video_key=qianchuan_video_key or material_id,
            material_id=material_id,
            material_name=material_name,
            normalized_material_name=normalize_video_name(material_name),
            created_at=now,
            updated_at=now,
        )
        db.add(material)
        return material
    return None


def import_confirmed(path: str) -> dict:
    rows = read_confirmed_rows(path)
    summary = {"rows": len(rows), "matched": 0, "rejected": 0, "skipped": 0, "auto_rejected": 0}
    db = SessionLocal()
    try:
        for row in rows:
            status = (row.get("confirm_status") or "").strip().lower()
            if status not in {"matched", "rejected"}:
                summary["skipped"] += 1
                continue
            video_id_text = (row.get("video_id") or "").strip()
            if not video_id_text:
                summary["skipped"] += 1
                continue
            video = db.query(Video).filter(Video.video_id == int(video_id_text)).first()
            material = material_from_confirmed_row(db, row)
            if not video or not material:
                summary["skipped"] += 1
                continue

            link = upsert_link(
                db,
                video,
                material,
                match_method="manual_csv",
                confidence=100 if status == "matched" else int(row.get("confidence") or 0),
                status=status,
                note="imported from candidate confirmation csv",
            )
            summary[status] += 1
            if status == "matched":
                summary["auto_rejected"] += reject_competing_pending_links(db, link)

        db.commit()
        return summary
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def list_pending(limit: int):
    db = SessionLocal()
    try:
        rows = (
            db.query(QianchuanVideoLink)
            .filter(QianchuanVideoLink.match_status == "pending")
            .order_by(QianchuanVideoLink.match_confidence.desc(), QianchuanVideoLink.link_id)
            .limit(limit)
            .all()
        )
        for row in rows:
            print(
                f"link_id={row.link_id} video_id={row.video_id} file={row.file_name} "
                f"advertiser_id={row.advertiser_id} key={row.qianchuan_video_key} "
                f"confidence={row.match_confidence} note={row.note or ''}"
            )
        print(f"count: {len(rows)}")
    finally:
        db.close()


def confirm_link(video_id: int, qianchuan_video_key: str, advertiser_id: str | None = None):
    db = SessionLocal()
    try:
        video = db.query(Video).filter(Video.video_id == video_id).first()
        if not video:
            raise SystemExit(f"video not found: {video_id}")
        material_query = db.query(QianchuanMaterial).filter(
            QianchuanMaterial.qianchuan_video_key == qianchuan_video_key
        )
        if advertiser_id:
            material_query = material_query.filter(QianchuanMaterial.advertiser_id == advertiser_id)
        materials = material_query.all()
        if not materials:
            raise SystemExit(f"material not found: {qianchuan_video_key}")
        if len(materials) > 1:
            raise SystemExit("--advertiser-id is required because multiple materials share this key")
        link = upsert_link(
            db,
            video,
            materials[0],
            match_method="manual",
            confidence=100,
            status="matched",
            note="manual confirmation",
        )
        rejected = reject_competing_pending_links(db, link)
        db.commit()
        print(f"confirmed link_id={link.link_id}, auto_rejected={rejected}")
    finally:
        db.close()


def main():
    parser = argparse.ArgumentParser(description="Match local videos with Qianchuan materials")
    parser.add_argument("--advertiser-id")
    parser.add_argument("--start-date", help="Optional metric window for candidate spend/ROI columns")
    parser.add_argument("--end-date", help="Optional metric window for candidate spend/ROI columns")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--list-pending", action="store_true")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--video-id", type=int)
    parser.add_argument("--qianchuan-video-key")
    parser.add_argument("--export-candidates", help="Write candidate CSV for manual review")
    parser.add_argument("--import-confirmed", help="Import candidate CSV after confirm_status is filled")
    parser.add_argument("--max-candidates-per-video", type=int, default=5)
    parser.add_argument("--include-similar-candidates", action="store_true", help="Also generate slower fuzzy-name pending candidates")
    parser.add_argument("--source-dir", help="Only match videos scanned from this source_dir")
    parser.add_argument("--seen-after", help="Only match videos whose last_seen_at is at or after this ISO timestamp")
    args = parser.parse_args()

    if args.list_pending:
        list_pending(args.limit)
        return
    if args.confirm:
        if not args.video_id or not args.qianchuan_video_key:
            raise SystemExit("--video-id and --qianchuan-video-key are required for --confirm")
        confirm_link(args.video_id, args.qianchuan_video_key, advertiser_id=args.advertiser_id)
        return
    if args.export_candidates:
        summary = export_candidates(
            args.export_candidates,
            advertiser_id=args.advertiser_id,
            start_date=args.start_date,
            end_date=args.end_date,
            max_candidates_per_video=args.max_candidates_per_video,
            source_dir=args.source_dir,
            seen_after=args.seen_after,
            include_similar=args.include_similar_candidates,
        )
        for key, value in summary.items():
            print(f"{key}: {value}")
        return
    if args.import_confirmed:
        summary = import_confirmed(args.import_confirmed)
        for key, value in summary.items():
            print(f"{key}: {value}")
        return
    if not args.dry_run and not args.apply:
        raise SystemExit("use --dry-run, --apply, --export-candidates, or --import-confirmed")

    summary = match_videos(
        advertiser_id=args.advertiser_id,
        apply=args.apply,
        start_date=args.start_date,
        end_date=args.end_date,
        source_dir=args.source_dir,
        seen_after=args.seen_after,
        include_similar=args.include_similar_candidates,
    )
    for key, value in summary.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
