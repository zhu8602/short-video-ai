import csv
import datetime
import io
import json
import unittest
from decimal import Decimal
from types import SimpleNamespace

from scripts.build_qianchuan_ranking import (
    BUSINESS_WEIGHTS,
    CONFIDENCE_WEIGHTS,
    CONTENT_SIGNAL_WEIGHTS,
    SCORING_VERSION,
    V4_WEIGHTS,
    priority_band,
    scoring_components,
)
from scripts.export_qianchuan_ranking import performance_to_dict
from scripts.match_qianchuan_videos import exact_name_key, generate_candidates
from services.qianchuan_utils import csv_safe_row


def video(video_id: int, file_name: str, normalized_name: str | None = None):
    return SimpleNamespace(
        video_id=video_id,
        file_name=file_name,
        source_dir="/csv/source.csv",
        external_video_key_hint=None,
        normalized_name=normalized_name,
    )


def material(key: str, name: str, normalized_name: str | None = None):
    return SimpleNamespace(
        advertiser_id="adv",
        qianchuan_video_key=key,
        material_id=key,
        aweme_item_id=None,
        material_name=name,
        normalized_material_name=normalized_name,
    )


class QianchuanScoringRegressionTest(unittest.TestCase):
    def test_v5_weights_remove_quality_and_normalize_remaining_decision(self):
        self.assertEqual(SCORING_VERSION, "v5_no_quality_calibrated_80")
        self.assertAlmostEqual(V4_WEIGHTS["content_signal_score"], 45 / 92)
        self.assertAlmostEqual(V4_WEIGHTS["business_score"], 32 / 92)
        self.assertAlmostEqual(V4_WEIGHTS["confidence_score"], 15 / 92)
        self.assertNotIn("quality_label_score", V4_WEIGHTS)
        self.assertEqual(
            CONTENT_SIGNAL_WEIGHTS,
            {
                "three_second_play_rate": 25,
                "finish_rate": 8,
                "avg_watch_duration": 4,
                "ctr": 5,
                "play_click_scale": 3,
            },
        )
        self.assertEqual(BUSINESS_WEIGHTS, {"roas": 14, "pay_amount": 9, "orders": 5, "cvr": 4})
        self.assertEqual(CONFIDENCE_WEIGHTS, {"spend": 6, "impressions": 3, "clicks": 3, "sample_confidence": 3})

    def test_risk_flag_no_longer_changes_priority_band(self):
        self.assertEqual(priority_band(Decimal("10"), risk_excluded=False), "C")
        self.assertEqual(priority_band(Decimal("99"), risk_excluded=True), "A")

    def test_excluded_quality_label_is_diagnostic_only(self):
        record = {
            "total_clicks": 1000,
            "total_impressions": 10000,
            "total_play_count": 5000,
            "total_orders": 100,
            "total_conversions": 100,
            "avg_3s_play_rate": Decimal("90"),
            "avg_finish_rate": Decimal("80"),
            "avg_watch_duration": Decimal("30"),
            "avg_ctr": Decimal("10"),
            "avg_roas": Decimal("5"),
            "total_pay_amount": Decimal("10000"),
            "avg_cvr": Decimal("10"),
            "total_spend": Decimal("1000"),
            "data_confidence": "high",
            "quality_label": "low_quality",
        }
        maxes = {
            "total_clicks": 1000,
            "total_impressions": 10000,
            "total_play_count": 5000,
            "avg_watch_duration": Decimal("30"),
            "total_pay_amount": Decimal("10000"),
            "sample_orders": 100,
            "total_spend": Decimal("1000"),
        }

        detail = scoring_components(record, maxes)

        self.assertTrue(detail["risk_excluded"])
        self.assertGreater(detail["operation_score"], Decimal("39.0"))


class QianchuanMatchingRegressionTest(unittest.TestCase):
    def test_exact_name_unique_match_is_auto_matched(self):
        rows = generate_candidates([video(1, "A.mp4")], [material("m1", "A.mp4")], {})

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["candidate_status"], "matched")
        self.assertEqual(rows[0]["match_method"], "auto_exact_name")

    def test_duplicate_local_exact_name_stays_pending(self):
        rows = generate_candidates(
            [video(1, "A.mp4"), video(2, "A.mp4")],
            [material("m1", "A.mp4")],
            {},
        )

        self.assertEqual([row["candidate_status"] for row in rows], ["pending", "pending"])

    def test_duplicate_material_exact_name_stays_pending(self):
        rows = generate_candidates(
            [video(1, "A.mp4")],
            [material("m1", "A.mp4"), material("m2", "A.mp4")],
            {},
        )

        self.assertEqual([row["candidate_status"] for row in rows], ["pending", "pending"])

    def test_similar_name_is_not_used_unless_requested(self):
        local_video = video(1, "A final.mp4", normalized_name="afinal")
        qianchuan_material = material("m1", "A-final-copy.mp4", normalized_name="afinalcopy")

        default_rows = generate_candidates([local_video], [qianchuan_material], {})
        similar_rows = generate_candidates([local_video], [qianchuan_material], {}, include_similar=True)

        self.assertEqual(default_rows[0]["candidate_status"], "unmatched")
        self.assertEqual(similar_rows[0]["candidate_status"], "pending")

    def test_exact_name_key_keeps_full_name_but_normalizes_unicode(self):
        self.assertEqual(exact_name_key(" cafe\u0301 (1).mp4 "), exact_name_key("café (1).mp4"))
        self.assertNotEqual(exact_name_key("café (1).mp4"), exact_name_key("café.mp4"))


class QianchuanExportRegressionTest(unittest.TestCase):
    def test_csv_safe_row_serializes_nested_fields_as_standard_json(self):
        row = {
            "file_name": "素材.mp4",
            "scoring_detail_json": {"weights": {"version": "v4"}, "score": Decimal("12.34")},
            "auxiliary_labels_json": ["优质", "可提升"],
            "none_value": None,
        }

        safe = csv_safe_row(row)

        self.assertEqual(safe["none_value"], "")
        self.assertEqual(json.loads(safe["scoring_detail_json"])["weights"]["version"], "v4")
        self.assertEqual(json.loads(safe["auxiliary_labels_json"]), ["优质", "可提升"])

    def test_performance_export_csv_detail_is_json_parseable(self):
        row = SimpleNamespace(
            video_id=1,
            file_name="素材.mp4",
            advertiser_id="adv",
            qianchuan_video_key="m1",
            date_start=datetime.date(2026, 5, 1),
            date_end=datetime.date(2026, 6, 1),
            avg_roas=Decimal("2.5"),
            total_spend=Decimal("100"),
            total_pay_amount=Decimal("250"),
            total_impressions=1000,
            total_clicks=100,
            total_conversions=10,
            total_orders=10,
            total_basic_spend=Decimal("90"),
            total_play_count=500,
            total_finish_count=100,
            avg_3s_play_rate=Decimal("40"),
            avg_finish_rate=Decimal("20"),
            avg_watch_duration=Decimal("3.5"),
            metric_coverage="enhanced",
            raw_operation_score=Decimal("48.5"),
            score_calibration_multiplier=Decimal("1.0825"),
            operation_score=Decimal("52.5"),
            priority_band="C",
            sort_score=Decimal("52.5"),
            data_confidence="high",
            scoring_detail_json={
                "weights": {"version": "v5_no_quality_calibrated_80"},
                "component_scores": {"content_signal_score": Decimal("40")},
                "risk_excluded": False,
                "quality_label": "unknown",
            },
        )
        item = performance_to_dict(row, rank=1)
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=list(item.keys()))
        writer.writeheader()
        writer.writerow(csv_safe_row(item))
        output.seek(0)

        exported = next(csv.DictReader(output))

        detail = json.loads(exported["scoring_detail_json"])
        self.assertEqual(detail["weights"]["version"], "v5_no_quality_calibrated_80")
        self.assertEqual(exported["raw_operation_score"], "48.5")
        self.assertEqual(exported["score_calibration_multiplier"], "1.0825")


if __name__ == "__main__":
    unittest.main()
