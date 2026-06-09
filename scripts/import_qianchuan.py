#!/usr/bin/env python3
"""千川投流数据导入脚本 - 读取Excel并入库"""
import os
import sys
import argparse
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
from models.db import SessionLocal, QianchuanData


def setup_logging():
    log_dir = os.path.expanduser("~/.short_video_ai/logs")
    os.makedirs(log_dir, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(os.path.join(log_dir, "import_qianchuan.log")),
        ],
    )


def map_excel_to_db(df, db):
    """将千川Excel数据映射为标准字段并入库"""
    col_map = {
        "创意名称": "video_id_key",
        "消耗": "spend",
        "展现量": "impressions",
        "点击量": "clicks",
        "CTR": "ctr",
        "转化量": "conversions",
        "CVR": "cvr",
        "ROI": "roas",
        "日期": "report_date",
    }

    renamed = {}
    for col in df.columns:
        for std_name, hint in col_map.items():
            if std_name in col or hint in col.lower():
                renamed[col] = std_name
                break

    df = df.rename(columns=renamed)

    results = []
    for _, row in df.iterrows():
        qd = QianchuanData(
            video_id=None,
            spend=float(row.get("spend", 0)) if pd.notna(row.get("spend")) else None,
            impressions=int(row.get("impressions", 0)),
            clicks=int(row.get("clicks", 0)),
            roas=float(str(row.get("roas", ""))) if pd.notna(row.get("roas")) else None,
        )
        db.add(qd)
        results.append({"spend": qd.spend, "roas": qd.roas})

    try:
        db.commit()
    except Exception as e:
        db.rollback()
        logging.error(f"入库失败: {e}")
        return []

    logging.info(f"成功导入 {len(results)} 条千川数据")
    return results


def main():
    setup_logging()
    parser = argparse.ArgumentParser(description="千川投流数据导入")
    parser.add_argument("excel_path", nargs="?", help="Excel文件路径")
    parser.add_argument("--dir", help="从指定目录批量导入")
    args = parser.parse_args()

    db = SessionLocal()

    try:
        if args.dir:
            excel_dir = os.path.expanduser(args.dir)
            for fpath in Path(excel_dir).glob("*.xlsx"):
                df = pd.read_excel(fpath)
                map_excel_to_db(df, db)
                print(f"导入完成: {fpath.name}")
        elif args.excel_path:
            df = pd.read_excel(args.excel_path)
            results = map_excel_to_db(df, db)
            for r in results[:5]:
                print(r)
        else:
            parser.print_help()
    finally:
        db.close()


if __name__ == "__main__":
    main()
