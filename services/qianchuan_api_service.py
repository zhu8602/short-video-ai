"""Qianchuan API client and response normalization helpers."""
import json
import datetime
import time
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import requests

from config.settings import settings
from services.qianchuan_utils import (
    first_value,
    normalize_video_name,
    qianchuan_video_key_from_name,
    qianchuan_video_key_from_row,
    stringify,
    to_date,
    to_decimal,
    to_int,
    unwrap_items,
)


QIANCHUAN_VIDEO_DIMENSIONS = [
    "stat_time_day",
    "roi2_material_video_name",
    "roi2_material_video_type",
    "roi2_material_upload_time",
    "material_id",
]

QIANCHUAN_VIDEO_METRICS = [
    "stat_cost_for_roi2",
    "basic_stat_cost_for_roi2_v2",
    "live_show_count_for_roi2_v2",
    "live_watch_count_for_roi2_v2",
    "live_cvr_rate_for_roi2_v2",
    "live_convert_rate_for_roi2_v2",
    "total_pay_order_count_for_roi2",
    "total_pay_order_gmv_include_coupon_for_roi2",
    "total_prepay_and_pay_order_roi2",
    "total_cost_per_pay_order_for_roi2",
    "total_ecpm_for_roi2",
    "total_cpc_for_roi2",
    "video_avg_watch_duration_for_roi2",
    "video_play_count_for_roi2_v2",
    "video_play_finish_count_for_roi2_v2",
    "video_play_finish_rate_for_roi2_v2",
    "video_play_duration_3s_rate_for_roi2",
]


QIANCHUAN_MATERIAL_REPORT_FIELDS = [
    "stat_cost",
    "show_cnt",
    "click_cnt",
    "pay_order_count",
    "pay_order_amount",
    "prepay_and_pay_order_roi",
]


QIANCHUAN_MATERIAL_NAME_FIELDS = [
    "material_id",
    "material_type",
    "material_info",
    "video_material",
    "aweme_item_id",
    "cover_url",
    "title",
    "name",
]


DEFAULT_QIANCHUAN_MATERIALS_ENDPOINT = "/open_api/v1.0/qianchuan/material/get/"
DEFAULT_QIANCHUAN_MATERIAL_ASSESSMENTS_ENDPOINT = "/open_api/2/file/material_attributes/list/"


LABEL_ALIASES = {
    "high_quality": {
        "high_quality",
        "highquality",
        "excellent",
        "good",
        "quality",
        "优质",
        "优质素材",
    },
    "improvable": {
        "improvable",
        "can_improve",
        "canimprove",
        "improvement",
        "promotable",
        "可提升",
        "可提升素材",
    },
    "low_efficiency": {
        "low_efficiency",
        "lowefficiency",
        "inefficient",
        "low_effect",
        "loweffect",
        "低效",
        "低效素材",
    },
    "low_quality": {
        "low_quality",
        "lowquality",
        "poor",
        "bad",
        "inferior",
        "低质",
        "低质素材",
    },
    "copied": {
        "copied",
        "duplicate",
        "搬运",
        "搬运素材",
    },
    "first_publish": {
        "first_publish",
        "firstpublish",
        "first",
        "original",
        "首发",
        "首发素材",
    },
}


class QianchuanAPIError(RuntimeError):
    pass


class QianchuanAPIService:
    """Small wrapper around Qianchuan/OceanEngine read APIs.

    Endpoint paths are intentionally configurable because Qianchuan API
    permissions and exact report endpoints vary by app capability.
    """

    def __init__(self, access_token: str | None = None, api_base: str | None = None):
        self.access_token = access_token if access_token is not None else settings.QIANCHUAN_ACCESS_TOKEN
        self.api_base = (api_base or settings.QIANCHUAN_API_BASE).rstrip("/") + "/"

    def _url(self, endpoint: str) -> str:
        if endpoint.startswith("http://") or endpoint.startswith("https://"):
            return endpoint
        return urljoin(self.api_base, endpoint.lstrip("/"))

    def _request(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        if not self.access_token:
            raise QianchuanAPIError("QIANCHUAN_ACCESS_TOKEN is not configured")
        headers = {"Access-Token": self.access_token}
        last_error = None
        for attempt in range(1, 4):
            try:
                response = requests.get(self._url(endpoint), params=params, headers=headers, timeout=60)
                response.raise_for_status()
                break
            except requests.RequestException as exc:
                last_error = exc
                if attempt == 3:
                    raise QianchuanAPIError(f"Qianchuan HTTP error after {attempt} attempts: {exc}") from exc
                time.sleep(attempt * 1.5)
        payload = response.json()
        code = payload.get("code")
        if code not in (None, 0, "0"):
            raise QianchuanAPIError(f"Qianchuan API error: {payload}")
        return payload

    def _post_request(self, endpoint: str, body: dict[str, Any]) -> dict[str, Any]:
        if not self.access_token:
            raise QianchuanAPIError("QIANCHUAN_ACCESS_TOKEN is not configured")
        headers = {"Access-Token": self.access_token, "Content-Type": "application/json"}
        last_error = None
        for attempt in range(1, 4):
            try:
                response = requests.post(self._url(endpoint), json=body, headers=headers, timeout=60)
                response.raise_for_status()
                break
            except requests.RequestException as exc:
                last_error = exc
                if attempt == 3:
                    raise QianchuanAPIError(f"Qianchuan HTTP error after {attempt} attempts: {exc}") from exc
                time.sleep(attempt * 1.5)
        payload = response.json()
        code = payload.get("code")
        if code not in (None, 0, "0"):
            raise QianchuanAPIError(f"Qianchuan API error: {payload}")
        return payload

    def _fetch_paged(self, endpoint: str, params: dict[str, Any], page_size: int = 100) -> list[dict[str, Any]]:
        if not endpoint:
            raise QianchuanAPIError("Qianchuan endpoint is not configured")

        rows: list[dict[str, Any]] = []
        page = 1
        while True:
            page_params = dict(params)
            page_params.setdefault("page", page)
            page_params.setdefault("page_size", page_size)
            payload = self._request(endpoint, page_params)
            items = unwrap_items(payload)
            rows.extend(items)

            data = payload.get("data", {}) if isinstance(payload, dict) else {}
            page_info = data.get("page_info") or data.get("page") or {}
            total_page = page_info.get("total_page") or page_info.get("total_pages")
            total_number = page_info.get("total_number") or page_info.get("total")
            if total_page and page >= int(total_page):
                break
            if total_number and len(rows) >= int(total_number):
                break
            if len(items) < page_size:
                break
            page += 1
        return rows

    def fetch_accounts(self, page_size: int = 100) -> list[dict[str, Any]]:
        rows = self._fetch_paged(settings.QIANCHUAN_ACCOUNTS_ENDPOINT, {}, page_size=page_size)
        return [normalize_account(row) for row in rows]

    def fetch_shop_advertisers(self, shop_id: str | None = None, page_size: int = 100) -> list[dict[str, Any]]:
        shop_id = shop_id or settings.QIANCHUAN_SHOP_ID
        if not shop_id:
            raise QianchuanAPIError("QIANCHUAN_SHOP_ID is not configured")

        endpoint = settings.QIANCHUAN_SHOP_ADVERTISERS_ENDPOINT
        if not endpoint:
            raise QianchuanAPIError("QIANCHUAN_SHOP_ADVERTISERS_ENDPOINT is not configured")

        payload = self._request(endpoint, {"shop_id": shop_id, "page": 1, "page_size": page_size})
        data = payload.get("data", {}) if isinstance(payload, dict) else {}
        adv_rows = data.get("adv_id_list") or []
        adv_ids = data.get("list") or []
        by_id = {}
        for row in adv_rows:
            adv_id = stringify(row.get("adv_id")) if isinstance(row, dict) else stringify(row)
            if adv_id:
                by_id[adv_id] = row if isinstance(row, dict) else {"adv_id": adv_id}
        for adv_id in adv_ids:
            adv_id_text = stringify(adv_id)
            if adv_id_text:
                by_id.setdefault(adv_id_text, {"adv_id": adv_id_text})
        return [normalize_shop_advertiser(row, shop_id=shop_id) for row in by_id.values()]

    def fetch_report_config(self, advertiser_id: str, data_topic: str | None = None) -> dict[str, Any]:
        endpoint = settings.QIANCHUAN_REPORT_CONFIG_ENDPOINT
        if not endpoint:
            raise QianchuanAPIError("QIANCHUAN_REPORT_CONFIG_ENDPOINT is not configured")
        topic = data_topic or settings.QIANCHUAN_REPORT_DATA_TOPIC
        return self._request(
            endpoint,
            {"advertiser_id": advertiser_id, "data_topics": json.dumps([topic], ensure_ascii=False)},
        )

    def fetch_materials(self, advertiser_id: str, page_size: int = 100) -> list[dict[str, Any]]:
        rows = self._fetch_paged(
            settings.QIANCHUAN_MATERIALS_ENDPOINT or DEFAULT_QIANCHUAN_MATERIALS_ENDPOINT,
            {"advertiser_id": advertiser_id},
            page_size=page_size,
        )
        return [normalize_material(row, advertiser_id=advertiser_id) for row in rows]

    def fetch_material_names(
        self,
        advertiser_id: str,
        start_date: str,
        end_date: str,
        material_ids: list[str] | None = None,
        page_size: int = 100,
    ) -> list[dict[str, Any]]:
        """Fetch material detail rows and normalize possible video titles.

        Qianchuan material APIs vary slightly by app permission. The request
        keeps the officially required marketing filters and then filters by
        material_id locally, so a missing ID filter does not block the name
        completion workflow.
        """
        endpoint = settings.QIANCHUAN_MATERIALS_ENDPOINT or DEFAULT_QIANCHUAN_MATERIALS_ENDPOINT
        rows = self._fetch_paged(
            endpoint,
            build_material_name_params(advertiser_id, start_date, end_date),
            page_size=normalize_material_page_size(page_size),
        )
        wanted = {str(item) for item in material_ids or [] if item}
        normalized_rows = [normalize_material(row, advertiser_id=advertiser_id) for row in rows]
        if wanted:
            normalized_rows = [
                row
                for row in normalized_rows
                if row.get("material_id") in wanted or row.get("qianchuan_video_key") in wanted
            ]
        return normalized_rows

    def fetch_metrics(
        self,
        advertiser_id: str,
        start_date: str,
        end_date: str,
        page_size: int = 100,
    ) -> list[dict[str, Any]]:
        endpoint = settings.QIANCHUAN_METRICS_ENDPOINT
        if "uni_promotion" in endpoint:
            rows = self.fetch_recent_material_metrics(advertiser_id, start_date, end_date, page_size=page_size)
        else:
            rows = self._fetch_paged(
                endpoint,
                {"advertiser_id": advertiser_id, "start_date": start_date, "end_date": end_date},
                page_size=page_size,
            )
        return [normalize_metric(row, advertiser_id=advertiser_id) for row in rows]

    def fetch_material_report_metrics(
        self,
        advertiser_id: str,
        start_date: str,
        end_date: str,
        page_size: int = 100,
    ) -> list[dict[str, Any]]:
        """Fetch recent video-material metrics using the Qianchuan all-domain report.

        The Qianchuan backend page "全域数据 -> 素材数据 -> 视频素材 -> 推商品"
        exposes the recent material metrics we need. Its closest open API
        surface is the uni_promotion custom report topic
        SITE_PROMOTION_POST_DATA_VIDEO. The older report/material endpoint is
        kept only as a compatibility fallback because it can return historical
        rows while missing recent all-domain material data.
        """
        rows = self.fetch_recent_material_metrics(
            advertiser_id=advertiser_id,
            start_date=start_date,
            end_date=end_date,
            page_size=page_size,
        )
        if not rows:
            endpoint = settings.QIANCHUAN_REPORT_MATERIAL_ENDPOINT
            rows = self._fetch_paged(
                endpoint,
                build_material_report_metric_params(advertiser_id, start_date, end_date),
                page_size=page_size,
            )
        enriched_rows = []
        for row in rows:
            row = dict(row)
            row.setdefault("advertiser_id", advertiser_id)
            if not report_row_has_stat_date(row):
                row.setdefault("stat_date", end_date)
            row.setdefault("report_start_date", start_date)
            row.setdefault("report_end_date", end_date)
            enriched_rows.append(row)
        return enriched_rows

    def fetch_recent_material_metrics(
        self,
        advertiser_id: str,
        start_date: str,
        end_date: str,
        page_size: int = 100,
    ) -> list[dict[str, Any]]:
        endpoint = settings.QIANCHUAN_METRICS_ENDPOINT
        if not endpoint:
            raise QianchuanAPIError("QIANCHUAN_METRICS_ENDPOINT is not configured")
        rows = []
        anchor_ids = qianchuan_anchor_ids() or self.fetch_authorized_aweme_ids(advertiser_id)
        aggregate_types = ["0", "7"]
        ecp_app_ids = ["1", "2"]
        for anchor_id in anchor_ids:
            for aggregate_type in aggregate_types:
                rows.extend(
                    self._fetch_paged(
                        endpoint,
                        build_uni_promotion_metric_params(
                            advertiser_id,
                            start_date,
                            end_date,
                            anchor_id=anchor_id,
                            aggregate_smart_bid_type=aggregate_type,
                            ecp_app_ids=ecp_app_ids,
                        ),
                        page_size=normalize_page_size(page_size),
                    )
                )
        return rows

    def fetch_authorized_aweme_ids(self, advertiser_id: str) -> list[str]:
        payload = self._request(
            "/open_api/v1.0/qianchuan/aweme/authorized/get/",
            {"advertiser_id": advertiser_id, "page": 1, "page_size": 100},
        )
        data = payload.get("data", {}) if isinstance(payload, dict) else {}
        rows = data.get("aweme_id_list") or []
        result = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            aweme_id = stringify(row.get("aweme_id"))
            if aweme_id and aweme_id not in result:
                result.append(aweme_id)
        return result

    def fetch_material_assessments(
        self,
        advertiser_id: str,
        material_ids: list[str] | None = None,
        page_size: int = 100,
    ) -> list[dict[str, Any]]:
        endpoint = settings.QIANCHUAN_MATERIAL_ASSESSMENTS_ENDPOINT or DEFAULT_QIANCHUAN_MATERIAL_ASSESSMENTS_ENDPOINT
        rows: list[dict[str, Any]] = []
        chunks = chunked([item for item in material_ids or [] if item], page_size) or [[]]
        for material_id_chunk in chunks:
            params = build_material_assessment_params(advertiser_id, material_id_chunk)
            try:
                payload = self._request(endpoint, params)
            except QianchuanAPIError as get_error:
                try:
                    payload = self._post_request(endpoint, build_material_assessment_body(advertiser_id, material_id_chunk))
                except QianchuanAPIError:
                    raise get_error
            items = unwrap_items(payload)
            if not items and isinstance(payload, dict):
                items = [{"payload": payload, "material_ids": material_id_chunk}]
            for item in items:
                enriched = dict(item)
                enriched.setdefault("advertiser_id", advertiser_id)
                rows.append(enriched)
        return [normalize_material_assessment(row, advertiser_id=advertiser_id) for row in rows]


def load_fixture(path: str) -> list[dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return unwrap_items(payload)


def normalize_account(row: dict[str, Any]) -> dict[str, Any]:
    advertiser_id = stringify(first_value(row, ["advertiser_id", "account_id", "id"]))
    account_name = stringify(first_value(row, ["account_name", "advertiser_name", "name"]))
    return {
        "advertiser_id": advertiser_id,
        "account_name": account_name,
        "auth_status": stringify(first_value(row, ["auth_status", "status"])),
        "raw_json": row,
    }


def normalize_shop_advertiser(row: dict[str, Any], shop_id: str) -> dict[str, Any]:
    advertiser_id = stringify(first_value(row, ["adv_id", "advertiser_id", "account_id", "id"]))
    return {
        "advertiser_id": advertiser_id,
        "account_name": stringify(first_value(row, ["account_name", "advertiser_name", "name"]))
        or (f"qianchuan-adv-{advertiser_id}" if advertiser_id else None),
        "auth_status": "shop_linked",
        "raw_json": {"shop_id": shop_id, **row},
    }


def normalize_page_size(page_size: int) -> int:
    allowed = [10, 20, 50, 100, 200]
    return page_size if page_size in allowed else 100


def normalize_material_page_size(page_size: int) -> int:
    allowed = [10, 20, 50, 100]
    return page_size if page_size in allowed else 100


def chunked(items: list[str], size: int) -> list[list[str]]:
    if not items:
        return []
    size = max(1, size)
    return [items[index:index + size] for index in range(0, len(items), size)]


def qianchuan_anchor_ids() -> list[str]:
    return [item.strip() for item in settings.QIANCHUAN_ANCHOR_IDS.split(",") if item.strip()]


def build_uni_promotion_metric_params(
    advertiser_id: str,
    start_date: str,
    end_date: str,
    anchor_id: str | None = None,
    aggregate_smart_bid_type: str = "0",
    ecp_app_ids: list[str] | None = None,
) -> dict[str, Any]:
    filters = [
        {"field": "anchor_id", "type": 1, "operator": 7, "values": [anchor_id] if anchor_id else []},
        {"field": "aggregate_smart_bid_type", "type": 1, "operator": 7, "values": [str(aggregate_smart_bid_type)]},
        {"field": "ecp_app_id", "type": 1, "operator": 7, "values": [str(item) for item in (ecp_app_ids or ["1", "2"])]},
    ]

    fields = unique_preserve_order([*QIANCHUAN_VIDEO_DIMENSIONS, *QIANCHUAN_VIDEO_METRICS])
    params = {
        "advertiser_id": advertiser_id,
        "data_topic": settings.QIANCHUAN_REPORT_DATA_TOPIC,
        "fields": json.dumps(fields, ensure_ascii=False),
        "dimensions": json.dumps(QIANCHUAN_VIDEO_DIMENSIONS, ensure_ascii=False),
        "metrics": json.dumps(QIANCHUAN_VIDEO_METRICS, ensure_ascii=False),
        "order_by": "[]",
        "start_time": f"{start_date} 00:00:00",
        "end_time": f"{end_date} 23:59:59",
        "filters": json.dumps(filters, ensure_ascii=False),
    }
    return params


def unique_preserve_order(items: list[str]) -> list[str]:
    seen = set()
    result = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def report_row_has_stat_date(row: dict[str, Any]) -> bool:
    if any(row.get(key) for key in ("stat_date", "stat_time_day", "stat_time", "date", "day")):
        return True
    dimensions = row.get("dimensions")
    if isinstance(dimensions, dict):
        return any(key in dimensions for key in ("stat_time_day", "stat_date", "stat_time", "date", "day"))
    if isinstance(dimensions, list):
        for item in dimensions:
            if isinstance(item, dict) and (item.get("field") or item.get("name")) in {
                "stat_time_day",
                "stat_date",
                "stat_time",
                "date",
                "day",
            }:
                return True
    return False


def build_material_report_metric_params(advertiser_id: str, start_date: str, end_date: str) -> dict[str, Any]:
    filtering = {
        "marketing_goal": "VIDEO_PROM_GOODS",
        "material_type": "video",
    }
    return {
        "advertiser_id": advertiser_id,
        "start_date": start_date,
        "end_date": end_date,
        "fields": json.dumps(QIANCHUAN_MATERIAL_REPORT_FIELDS, ensure_ascii=False),
        "filtering": json.dumps(filtering, ensure_ascii=False),
    }


def build_material_name_params(advertiser_id: str, start_date: str, end_date: str) -> dict[str, Any]:
    filtering = {
        "marketing_goal": "VIDEO_PROM_GOODS",
        "marketing_scene": "FEED",
        "material_type": "VIDEO",
        "start_time": f"{start_date} 00:00:00",
        "end_time": f"{end_date} 23:59:59",
    }
    return {
        "advertiser_id": advertiser_id,
        "marketing_goal": "VIDEO_PROM_GOODS",
        "marketing_scene": "FEED",
        "fields": json.dumps(QIANCHUAN_MATERIAL_NAME_FIELDS, ensure_ascii=False),
        "filtering": json.dumps(filtering, ensure_ascii=False),
        "start_time": f"{start_date} 00:00:00",
        "end_time": f"{end_date} 23:59:59",
    }


def build_material_assessment_params(advertiser_id: str, material_ids: list[str]) -> dict[str, Any]:
    params = {
        "advertiser_id": advertiser_id,
        "advertiser_ids": json.dumps([advertiser_id], ensure_ascii=False),
        "material_type": "VIDEO",
        "page": 1,
        "page_size": max(1, len(material_ids)) if material_ids else 100,
    }
    if material_ids:
        params["material_ids"] = json.dumps(material_ids, ensure_ascii=False)
        params["file_ids"] = json.dumps(material_ids, ensure_ascii=False)
    return params


def build_material_assessment_body(advertiser_id: str, material_ids: list[str]) -> dict[str, Any]:
    body = {
        "advertiser_id": advertiser_id,
        "advertiser_ids": [advertiser_id],
        "material_type": "VIDEO",
        "page": 1,
        "page_size": max(1, len(material_ids)) if material_ids else 100,
    }
    if material_ids:
        body["material_ids"] = material_ids
        body["file_ids"] = material_ids
    return body


def nested_first_value(data: Any, paths: list[list[str]]) -> Any:
    for path in paths:
        value = data
        for key in path:
            if not isinstance(value, dict) or key not in value:
                value = None
                break
            value = value.get(key)
        if value not in (None, ""):
            return value
    return None


def recursive_values(data: Any):
    if isinstance(data, dict):
        for key, value in data.items():
            yield key
            yield from recursive_values(value)
    elif isinstance(data, list):
        for item in data:
            yield from recursive_values(item)
    elif data not in (None, ""):
        yield data


def normalize_label_text(value: Any) -> str | None:
    if value in (None, "") or isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text:
        return None
    compact = text.lower().replace(" ", "").replace("-", "_")
    for label, aliases in LABEL_ALIASES.items():
        if compact in aliases or text in aliases:
            return label
        if any(alias in compact for alias in aliases if all(ord(char) < 128 for char in alias)):
            return label
        if any(alias in text for alias in aliases if any(ord(char) >= 128 for char in alias)):
            return label
    return None


def extract_assessment_labels(row: dict[str, Any]) -> list[str]:
    labels = []
    seen = set()
    for value in recursive_values(row):
        label = normalize_label_text(value)
        if label and label not in seen:
            seen.add(label)
            labels.append(label)

    boolean_label_keys = {
        "is_high_quality": "high_quality",
        "high_quality": "high_quality",
        "is_improvable": "improvable",
        "improvable": "improvable",
        "is_low_quality": "low_quality",
        "low_quality": "low_quality",
        "is_copied": "copied",
        "copied": "copied",
        "is_first_publish": "first_publish",
        "first_publish": "first_publish",
    }
    for key, value in row.items():
        label = boolean_label_keys.get(str(key).lower())
        if label and value is True and label not in seen:
            seen.add(label)
            labels.append(label)
    return labels or ["unknown"]


def primary_assessment_label(labels: list[str]) -> str:
    for label in ["high_quality", "first_publish", "improvable", "low_efficiency", "low_quality", "copied"]:
        if label in labels:
            return label
    return "unknown"


def normalize_material_assessment(row: dict[str, Any], advertiser_id: str | None = None) -> dict[str, Any]:
    material_id = stringify(
        nested_first_value(row, [["material_info", "material_id"], ["video_material", "material_id"]])
        or first_value(row, ["material_id", "file_id", "video_id", "creative_material_id", "id"])
    )
    qianchuan_video_key = qianchuan_video_key_from_row(row) or material_id
    labels = extract_assessment_labels(row)
    primary_label = primary_assessment_label(labels)
    assessment_date = to_date(first_value(row, ["assessment_date", "date", "stat_date", "updated_at", "create_time"]))
    return {
        "advertiser_id": stringify(first_value(row, ["advertiser_id"])) or advertiser_id,
        "qianchuan_video_key": qianchuan_video_key,
        "material_id": material_id,
        "assessment_date": assessment_date or datetime.date.today(),
        "official_labels_json": labels,
        "primary_assessment_label": primary_label,
        "auxiliary_labels_json": [label for label in labels if label != primary_label],
        "is_high_quality": "high_quality" in labels,
        "is_improvable": "improvable" in labels,
        "raw_json": row.get("payload", row),
    }


def normalize_material(row: dict[str, Any], advertiser_id: str | None = None) -> dict[str, Any]:
    qianchuan_video_key = qianchuan_video_key_from_row(row)
    material_name = stringify(
        nested_first_value(
            row,
            [
                ["material_info", "video_material", "title"],
                ["material_info", "video_material", "name"],
                ["material_info", "title"],
                ["video_material", "title"],
                ["video_material", "name"],
            ],
        )
        or first_value(row, ["material_name", "video_name", "creative_name", "title", "name", "file_name"])
    )
    material_id = stringify(
        nested_first_value(
            row,
            [
                ["material_info", "video_material", "material_id"],
                ["video_material", "material_id"],
            ],
        )
        or first_value(row, ["material_id", "creative_material_id"])
    )
    video_id = stringify(
        nested_first_value(
            row,
            [
                ["material_info", "video_material", "video_id"],
                ["video_material", "video_id"],
            ],
        )
    )
    qianchuan_video_key = qianchuan_video_key or material_id or video_id
    return {
        "advertiser_id": stringify(first_value(row, ["advertiser_id"])) or advertiser_id,
        "qianchuan_video_key": qianchuan_video_key,
        "material_id": material_id,
        "aweme_item_id": stringify(
            nested_first_value(row, [["material_info", "video_material", "aweme_item_id"], ["video_material", "aweme_item_id"]])
            or first_value(row, ["aweme_item_id", "item_id"])
        ),
        "material_name": material_name,
        "normalized_material_name": normalize_video_name(material_name),
        "material_type": stringify(first_value(row, ["material_type", "type"])),
        "cover_url": stringify(first_value(row, ["cover_url", "image_url", "poster_url"])),
        "raw_json": row,
    }


def normalize_metric(row: dict[str, Any], advertiser_id: str | None = None) -> dict[str, Any]:
    row = flatten_report_row(row)
    adv_id = stringify(first_value(row, ["advertiser_id"])) or advertiser_id
    material_name = stringify(
        first_value(
            row,
            [
                "material_name",
                "roi2_material_video_name",
                "video_name",
                "creative_name",
                "title",
                "name",
                "file_name",
            ],
        )
    )
    qianchuan_video_key = qianchuan_video_key_from_row(row) or qianchuan_video_key_from_name(adv_id, material_name)
    stat_date = to_date(first_value(row, ["stat_date", "stat_time_day", "stat_time", "date", "day"]))
    material_id = stringify(first_value(row, ["material_id", "creative_material_id"]))
    return {
        "advertiser_id": adv_id,
        "qianchuan_video_key": qianchuan_video_key,
        "material_id": material_id,
        "stat_date": stat_date,
        "spend": to_decimal(first_value(row, ["spend", "stat_cost_for_roi2", "stat_cost", "cost"])),
        "impressions": to_int(first_value(row, ["impressions", "live_show_count_for_roi2_v2", "show_cnt", "show"])),
        "clicks": to_int(first_value(row, ["clicks", "live_watch_count_for_roi2_v2", "click_cnt", "click"])),
        "ctr": to_decimal(first_value(row, ["ctr", "live_cvr_rate_for_roi2_v2", "click_rate"])),
        "conversions": to_int(
            first_value(row, ["conversions", "total_pay_order_count_for_roi2", "pay_order_count", "convert_cnt", "conversion"])
        ),
        "cvr": to_decimal(first_value(row, ["cvr", "live_convert_rate_for_roi2_v2", "convert_rate"])),
        "roas": to_decimal(first_value(row, ["roas", "total_prepay_and_pay_order_roi2", "prepay_and_pay_order_roi", "roi"])),
        "orders": to_int(first_value(row, ["orders", "total_pay_order_count_for_roi2", "pay_order_count", "order_cnt"])),
        "pay_amount": to_decimal(
            first_value(
                row,
                [
                    "pay_amount",
                    "total_pay_order_gmv_include_coupon_for_roi2",
                    "pay_order_amount",
                    "total_pay_amount",
                    "gmv",
                ],
            )
        ),
        "material_name": material_name,
        "material_type": stringify(first_value(row, ["material_type", "roi2_material_video_type", "type"])),
        "raw_json": row,
    }


def flatten_report_row(row: dict[str, Any]) -> dict[str, Any]:
    flattened = dict(row)
    for key in ("dimensions", "metrics", "fields", "dimension_data", "metric_data", "stat_data"):
        value = row.get(key)
        if isinstance(value, dict):
            for nested_key, nested_value in value.items():
                if key in {"dimensions", "dimension_data"}:
                    flattened[nested_key] = unwrap_dimension_value(nested_value)
                else:
                    flattened[nested_key] = unwrap_metric_value(nested_value)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    field = item.get("field") or item.get("name")
                    if field and "value" in item:
                        flattened[field] = unwrap_metric_value(item.get("value"))
    return flattened


def unwrap_dimension_value(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    for key in ("ValueStr", "value_str", "Value", "value", "ShortValueStr"):
        if key in value and value[key] not in (None, ""):
            return value[key]
    return value


def unwrap_metric_value(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    for key in ("Value", "value", "ValueStr", "value_str", "ShortValueStr"):
        if key in value and value[key] not in (None, ""):
            return value[key]
    return value
