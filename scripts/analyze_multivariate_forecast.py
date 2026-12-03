"""Backtest an annual multivariate GDP model without touching legacy results.

The model directly predicts h-year cumulative log GDP growth from macro data
available at the forecast origin. Each horizon is fitted independently and
each rolling-origin fold uses only training examples whose targets are already
observed at that cutoff. Feature scaling is fitted on the training fold only.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_paths import data_path

FEATURES = [
    "tang_truong_gdp_thuc_pct",
    "lam_phat_cpi_yoy_pct",
    "trade_to_gdp_pct",
    "can_can_thuong_mai_tren_gdp_pct",
    "von_fdi_thuc_hien_tren_gdp_pct",
]
MODEL = "Ridge_da_bien"
NAIVE = "Naive_cung_mau"
DRIFT = "Drift_cung_mau"
HORIZONS = range(1, 6)
MIN_TRAIN_ORIGINS = 10
RIDGE_ALPHA = 1.0


def read_csv(name: str) -> pd.DataFrame:
    return pd.read_csv(data_path(name), encoding="utf-8-sig")


def write_csv(name: str, frame: pd.DataFrame) -> None:
    frame.to_csv(
        data_path(name, for_write=True), index=False, encoding="utf-8-sig", float_format="%.8f"
    )


def ridge_predict(train_x: np.ndarray, train_y: np.ndarray, test_x: np.ndarray) -> float:
    """Fit a fixed-alpha Ridge model with fold-local feature scaling and intercept."""
    mean_x = train_x.mean(axis=0)
    scale_x = train_x.std(axis=0, ddof=0)
    scale_x[~np.isfinite(scale_x) | (scale_x < 1e-12)] = 1.0
    x_scaled = (train_x - mean_x) / scale_x
    test_scaled = (test_x - mean_x) / scale_x
    mean_y = float(train_y.mean())
    centered_y = train_y - mean_y
    gram = x_scaled.T @ x_scaled + RIDGE_ALPHA * np.eye(x_scaled.shape[1])
    beta = np.linalg.solve(gram, x_scaled.T @ centered_y)
    return float(mean_y + test_scaled @ beta)


def metric_rows(backtest: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict] = []
    for (horizon, model), group in backtest.groupby(["chan_troi_nam", "mo_hinh"], sort=True):
        actual = group["gdp_thuc_thuc_te_usd_2015"].to_numpy(dtype=float)
        predicted = group["gdp_thuc_du_bao_usd_2015"].to_numpy(dtype=float)
        errors = actual - predicted
        rows.append({
            "chan_troi_nam": int(horizon),
            "mo_hinh": model,
            "so_diem_kiem_thu": int(len(group)),
            "nam_du_bao_dau": int(group["nam_du_bao"].min()),
            "nam_du_bao_cuoi": int(group["nam_du_bao"].max()),
            "MAE_usd_2015": float(np.mean(np.abs(errors))),
            "RMSE_usd_2015": float(np.sqrt(np.mean(errors ** 2))),
            "MAPE_pct": float(np.mean(np.abs(errors / actual)) * 100),
            "sMAPE_pct": float(np.mean(2 * np.abs(errors) / (np.abs(actual) + np.abs(predicted))) * 100),
            "MASE_vs_naive_train": float(
                np.mean(group["sai_so_tuyet_doi"].to_numpy() / group["thang_do_mase_train"].to_numpy())
            ),
            "ghi_chu": (
                "Expanding-window rolling-origin; các mô hình dùng cùng cutoff và cùng chân trời. "
                "Ridge dự báo trực tiếp mức tăng log tích lũy; dữ liệu biến giải thích chưa có vintage lịch sử."
            ),
        })
    return pd.DataFrame(rows).sort_values(["chan_troi_nam", "RMSE_usd_2015", "mo_hinh"])


def main() -> None:
    gdp = read_csv("du_lieu_gdp_thuc_va_tang_truong.csv")
    macro = read_csv("du_lieu_so_sanh_dong_luc_gdp.csv")
    gdp["nam"] = pd.to_numeric(gdp["nam"], errors="coerce")
    gdp["gdp_thuc_usd_2015"] = pd.to_numeric(gdp["gdp_thuc_usd_2015"], errors="coerce")
    macro["nam"] = pd.to_numeric(macro["nam"], errors="coerce")
    macro_features = [column for column in FEATURES if column != "tang_truong_gdp_thuc_pct"]
    missing = [column for column in macro_features if column not in macro.columns]
    if missing:
        raise ValueError(f"Thiếu biến đầu vào trong bảng động lực GDP: {missing}")

    gdp = gdp.dropna(subset=["nam", "gdp_thuc_usd_2015"]).copy()
    gdp["nam"] = gdp["nam"].astype(int)
    if gdp["nam"].duplicated().any() or (gdp["gdp_thuc_usd_2015"] <= 0).any():
        raise ValueError("Chuỗi GDP năm có khóa trùng hoặc mức GDP không dương.")
    macro = macro[["nam", *macro_features]].copy()
    for column in macro_features:
        macro[column] = pd.to_numeric(macro[column], errors="coerce")
    if macro["nam"].duplicated().any():
        raise ValueError("Bảng biến giải thích có năm trùng.")

    panel = gdp.merge(macro, on="nam", how="inner").dropna(subset=FEATURES)
    panel = panel.sort_values("nam").reset_index(drop=True)
    if len(panel) < MIN_TRAIN_ORIGINS + max(HORIZONS) + 2:
        raise ValueError(
            f"Chỉ có {len(panel)} năm đầy đủ biến giải thích; không đủ để backtest 1–5 năm "
            f"với ít nhất {MIN_TRAIN_ORIGINS} ví dụ huấn luyện."
        )

    years = panel["nam"].to_numpy(dtype=int)
    x_by_year = {int(row.nam): np.array([getattr(row, col) for col in FEATURES], dtype=float)
                 for row in panel.itertuples(index=False)}
    gdp_by_year = dict(zip(gdp["nam"].astype(int), gdp["gdp_thuc_usd_2015"].astype(float)))
    min_year, max_year = int(gdp["nam"].min()), int(gdp["nam"].max())
    first_feature_year, last_feature_year = int(years[0]), int(years[-1])
    backtest_rows: list[dict] = []

    for horizon in HORIZONS:
        # Each row is a historical forecast example: x at origin s predicts
        # log(GDP[s+h] / GDP[s]); it is trainable at cutoff T only when s+h <= T.
        examples = []
        for origin in years:
            target = int(origin + horizon)
            if target in gdp_by_year:
                examples.append((int(origin), target, x_by_year[int(origin)],
                                 float(np.log(gdp_by_year[target] / gdp_by_year[int(origin)]))))

        for cutoff in range(first_feature_year, max_year - horizon + 1):
            if cutoff not in x_by_year or cutoff not in gdp_by_year or (cutoff + horizon) not in gdp_by_year:
                continue
            train = [row for row in examples if row[1] <= cutoff]
            if len(train) < MIN_TRAIN_ORIGINS:
                continue
            train_x = np.vstack([row[2] for row in train])
            train_y = np.array([row[3] for row in train], dtype=float)
            x_now = x_by_year[cutoff]
            gdp_now = gdp_by_year[cutoff]
            target_year = cutoff + horizon
            actual = gdp_by_year[target_year]
            ridge_growth = ridge_predict(train_x, train_y, x_now)
            log_history = np.log([gdp_by_year[y] for y in range(min_year, cutoff + 1) if y in gdp_by_year])
            drift_step = float(np.diff(log_history).mean()) if len(log_history) > 1 else 0.0
            predictions = {
                MODEL: gdp_now * float(np.exp(ridge_growth)),
                NAIVE: gdp_now,
                DRIFT: gdp_now * float(np.exp(horizon * drift_step)),
            }
            train_levels = np.array([gdp_by_year[y] for y in range(min_year, cutoff + 1) if y in gdp_by_year], dtype=float)
            mase_scale = float(np.abs(np.diff(train_levels)).mean()) if len(train_levels) > 1 else np.nan
            for model, predicted in predictions.items():
                error = float(actual - predicted)
                backtest_rows.append({
                    "nam_goc_du_bao": cutoff,
                    "nam_du_bao": target_year,
                    "chan_troi_nam": horizon,
                    "mo_hinh": model,
                    "gdp_thuc_thuc_te_usd_2015": actual,
                    "gdp_thuc_du_bao_usd_2015": predicted,
                    "sai_so_usd_2015": error,
                    "sai_so_tuyet_doi": abs(error),
                    "sai_so_pct": error / actual * 100,
                    "so_diem_huan_luyen": len(train) if model == MODEL else cutoff - min_year + 1,
                    "thang_do_mase_train": mase_scale,
                    "so_bien_giai_thich": len(FEATURES) if model == MODEL else 0,
                    "alpha_ridge": RIDGE_ALPHA if model == MODEL else np.nan,
                })

    backtest = pd.DataFrame(backtest_rows).sort_values(["chan_troi_nam", "nam_goc_du_bao", "mo_hinh"])
    if backtest.empty:
        raise ValueError("Không tạo được điểm kiểm thử đa biến; kiểm tra độ phủ biến và chuỗi GDP.")
    expected_horizons = set(HORIZONS)
    if set(backtest["chan_troi_nam"].astype(int)) != expected_horizons:
        raise ValueError("Backtest đa biến không tạo đủ các chân trời 1–5 năm.")
    coverage = backtest.groupby("chan_troi_nam").agg(
        n_cutoff=("nam_goc_du_bao", "nunique"), n_models=("mo_hinh", "nunique")
    )
    if not coverage["n_models"].eq(3).all():
        raise ValueError("Các mô hình đa biến và baseline không dùng chung đủ cutoff.")
    for horizon, group in backtest.groupby("chan_troi_nam"):
        cutoff_sets = [set(model_rows["nam_goc_du_bao"]) for _, model_rows in group.groupby("mo_hinh")]
        if len(cutoff_sets) != 3 or any(cutoffs != cutoff_sets[0] for cutoffs in cutoff_sets[1:]):
            raise ValueError(f"Các mô hình không dùng cùng tập cutoff ở chân trời {horizon} năm.")

    metrics = metric_rows(backtest)
    latest_year = max_year
    future_rows: list[dict] = []
    for horizon in HORIZONS:
        examples = []
        for origin in years:
            target = int(origin + horizon)
            if target in gdp_by_year:
                examples.append((int(origin), target, x_by_year[int(origin)],
                                 float(np.log(gdp_by_year[target] / gdp_by_year[int(origin)]))))
        train = [row for row in examples if row[1] <= latest_year]
        if len(train) < MIN_TRAIN_ORIGINS or latest_year not in x_by_year:
            raise ValueError(f"Không đủ dữ liệu để tạo dự báo tương lai ở chân trời {horizon} năm.")
        growth = ridge_predict(np.vstack([row[2] for row in train]),
                               np.array([row[3] for row in train], dtype=float),
                               x_by_year[latest_year])
        levels = np.array([gdp_by_year[y] for y in range(min_year, latest_year + 1) if y in gdp_by_year], dtype=float)
        drift = float(np.diff(np.log(levels)).mean())
        forecasts = {
            MODEL: gdp_by_year[latest_year] * float(np.exp(growth)),
            NAIVE: gdp_by_year[latest_year],
            DRIFT: gdp_by_year[latest_year] * float(np.exp(horizon * drift)),
        }
        for model, predicted in forecasts.items():
            future_rows.append({
                "nam_goc_du_bao": latest_year,
                "nam_du_bao": latest_year + horizon,
                "chan_troi_nam": horizon,
                "mo_hinh": model,
                "gdp_thuc_du_bao_usd_2015": predicted,
                "so_diem_huan_luyen": len(train) if model == MODEL else latest_year - min_year + 1,
                "so_bien_giai_thich": len(FEATURES) if model == MODEL else 0,
                "ghi_chu": "Dự báo trực tiếp theo chân trời từ dữ liệu tại năm gốc; không phải số liệu chính thức.",
            })

    future = pd.DataFrame(future_rows).sort_values(["nam_du_bao", "mo_hinh"])
    backtest["bien_giai_thich"] = " | ".join(FEATURES)
    backtest["ghi_chu"] = (
        "Ridge đa biến trực tiếp; expanding-window rolling-origin; biến đầu vào tại năm gốc; "
        "scaler chỉ fit trên tập huấn luyện; kết quả hồi cứu dùng dữ liệu đã hiệu chỉnh, chưa có vintage."
    )
    write_csv("du_lieu_du_bao_da_bien_rolling_origin.csv", backtest)
    write_csv("so_sanh_hieu_qua_du_bao_da_bien_theo_chan_troi.csv", metrics)
    write_csv("du_bao_gdp_da_bien_den_2030.csv", future)

    print(
        f"Multivariate backtest complete: features {first_feature_year}-{last_feature_year}; "
        f"{len(backtest)} model-origin-horizon rows; origins by horizon: "
        + ", ".join(f"h{h}={int(coverage.loc[h, 'n_cutoff'])}" for h in HORIZONS)
    )
    print(metrics[["chan_troi_nam", "mo_hinh", "so_diem_kiem_thu", "MAE_usd_2015", "RMSE_usd_2015", "MAPE_pct"]].to_string(index=False))
    print(f"Point forecasts through {latest_year + max(HORIZONS)} saved; no prediction intervals included.")


if __name__ == "__main__":
    main()
