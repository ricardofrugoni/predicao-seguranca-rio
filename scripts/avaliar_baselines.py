"""Avaliação retrospectiva dos quatro baselines, apenas no desenvolvimento v1.

Executar da raiz: python -B scripts/avaliar_baselines.py
Não coleta dados, não ajusta modelos e não avalia a reserva de 2024–2025.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from statistics import fmean


ROOT = Path(__file__).resolve().parents[1]
HISTORY_START = "2014-01"
TARGET_START = "2018-01"
TARGET_END = "2023-10"
HORIZON = 2
MIN_HISTORY = 36
MUNICIPALITY = "3304557"
METHODS = ("ultimo_valor", "sazonal_ingenuo", "media3", "media12")
PROTOCOL_VERSION = "1.0"


@dataclass(frozen=True)
class Observation:
    value: int
    phase: int


def shift_month(month: str, offset: int) -> str:
    year, number = map(int, month.split("-"))
    if not 1 <= number <= 12:
        raise ValueError(f"Mês inválido: {month}")
    index = year * 12 + number - 1 + offset
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def month_range(start: str, end: str) -> list[str]:
    result = []
    current = start
    while current <= end:
        result.append(current)
        current = shift_month(current, 1)
    return result


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_development_series(path: Path) -> dict[str, Observation]:
    """Não interpreta valores/ fases posteriores ao último alvo de desenvolvimento."""
    series: dict[str, Observation] = {}
    with path.open(encoding="latin-1", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";")
        required = {"fmun_cod", "ano", "mes", "fase", "roubo_rua"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("CSV não contém os campos obrigatórios.")
        for row in reader:
            if row["fmun_cod"] != MUNICIPALITY:
                continue
            month = f"{int(row['ano']):04d}-{int(row['mes']):02d}"
            if month < HISTORY_START or month > TARGET_END:
                continue
            shift_month(month, 0)
            if month in series:
                raise ValueError(f"Chave duplicada na capital: {month}")
            value = float(row["roubo_rua"])
            if not math.isfinite(value) or value < 0 or not value.is_integer():
                raise ValueError(f"Contagem inválida em {month}")
            phase = int(row["fase"])
            if phase not in (2, 3):
                raise ValueError(f"Fase de entrada não elegível em {month}")
            series[month] = Observation(int(value), phase)
    expected = set(month_range(HISTORY_START, TARGET_END))
    if set(series) != expected:
        raise ValueError("Cobertura mensal incompleta no desenvolvimento; sem imputação.")
    return series


def forecast_baselines(history: list[int]) -> dict[str, float]:
    if len(history) < MIN_HISTORY:
        raise ValueError("Histórico insuficiente: mínimo de 36 meses.")
    if any(not math.isfinite(v) or v < 0 for v in history):
        raise ValueError("Histórico contém valor inválido.")
    return {
        "ultimo_valor": float(history[-1]),
        # Alvo s=t+2; mesmo mês anterior s-12=t-10, índice -11 no prefixo.
        "sazonal_ingenuo": float(history[-11]),
        "media3": fmean(history[-3:]),
        "media12": fmean(history[-12:]),
    }


def seasonal_scale(history: list[int]) -> float | None:
    if len(history) < MIN_HISTORY:
        raise ValueError("Histórico insuficiente para a escala sazonal.")
    scale = fmean(abs(a - b) for a, b in zip(history[12:], history[:-12]))
    return scale if scale > 0 else None


def metrics(rows: list[dict]) -> dict:
    if not rows:
        raise ValueError("Nenhuma origem para avaliar.")
    errors = [r["erro"] for r in rows]
    if any(not math.isfinite(e) for e in errors):
        raise ValueError("Erro não finito; não omitir silenciosamente uma origem.")
    scaled = [abs(r["erro"]) / r["escala_mase"] for r in rows if r["escala_mase"] is not None]
    return {
        "n_origens": len(rows),
        "mae": fmean(abs(e) for e in errors),
        "rmse": math.sqrt(fmean(e * e for e in errors)),
        "vies": fmean(errors),
        "mase": fmean(scaled) if scaled else None,
        "n_mase": len(scaled),
    }


def score_tables(predictions: list[dict]) -> tuple[list[dict], list[dict]]:
    totals, annual = [], []
    for period in ["desenvolvimento"] + sorted({r["mes_alvo"][:4] for r in predictions}):
        group = predictions if period == "desenvolvimento" else [r for r in predictions if r["mes_alvo"].startswith(period)]
        methods = {method: [r for r in group if r["metodo"] == method] for method in METHODS}
        reference_origins = {r["mes_alvo"] for r in methods["sazonal_ingenuo"]}
        if not reference_origins or any({r["mes_alvo"] for r in rows} != reference_origins or len(rows) != len(reference_origins) for rows in methods.values()):
            raise ValueError("Métodos sem as mesmas origens: comparação não elegível.")
        scores = {method: metrics(rows) for method, rows in methods.items()}
        reference_mae = scores["sazonal_ingenuo"]["mae"]
        for method in METHODS:
            row = {"periodo": period, "metodo": method, **scores[method]}
            row["ganho_mae_vs_sazonal"] = 1 - row["mae"] / reference_mae if reference_mae else None
            (totals if period == "desenvolvimento" else annual).append(row)
    return totals, annual


def evaluate_development(series: dict[str, Observation]) -> list[dict]:
    predictions = []
    for target in month_range(TARGET_START, TARGET_END):
        origin = shift_month(target, -HORIZON)
        months = month_range(HISTORY_START, origin)
        observations = [series[month] for month in months]
        if any(o.phase not in (2, 3) for o in observations):
            raise ValueError(f"Entrada com fase não elegível na origem {origin}")
        history = [o.value for o in observations]
        forecasts = forecast_baselines(history)
        scale = seasonal_scale(history)
        truth = series[target]
        if truth.phase != 3:
            raise ValueError(f"Rótulo de desenvolvimento sem fase 3: {target}")
        for method, forecast in forecasts.items():
            if not math.isfinite(forecast) or forecast < 0:
                raise ValueError(f"Previsão inválida: {method}, {origin}")
            predictions.append({
                "bloco": "desenvolvimento", "metodo": method,
                "origem_t": origin, "mes_alvo": target,
                "mes_emissao_simulada": shift_month(origin, 1),
                "timestamp_emissao_real": None,
                "historico_inicio": HISTORY_START, "historico_fim": origin,
                "n_meses_historico": len(history),
                "fase_ultimo_mes_no_snapshot": observations[-1].phase,
                "referencia_sazonal": shift_month(target, -12),
                "previsao": forecast, "observado": truth.value,
                "fase_rotulo_no_snapshot": truth.phase,
                "erro": forecast - truth.value, "escala_mase": scale,
                "disponibilidade_historica": "nao_reconstruida_snapshot_revisado",
            })
    if len(predictions) != 70 * len(METHODS):
        raise ValueError("Cobertura inesperada de desenvolvimento.")
    return predictions


def choose_baseline(scores: list[dict]) -> str:
    minimum = min(r["mae"] for r in scores)
    tied = [r for r in scores if r["mae"] <= minimum + 1]
    # Os quatro baselines têm o mesmo grau de simplicidade nesta comparação.
    winner = min(tied, key=lambda r: (r["rmse"], abs(r["vies"]), METHODS.index(r["metodo"])))
    return winner["metodo"]


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)


def run(input_path: Path, output_path: Path) -> dict:
    input_path, output_path = input_path.resolve(), output_path.resolve()
    if output_path.is_relative_to(input_path.parent):
        raise ValueError("Saída não pode ficar na pasta da fonte ou dentro dela.")
    if output_path.exists():
        raise FileExistsError("Pasta de saída já existe; resultados não serão sobrescritos.")
    source_hash = sha256(input_path)
    series = load_development_series(input_path)
    predictions = evaluate_development(series)
    totals, annual = score_tables(predictions)
    if sha256(input_path) != source_hash:
        raise RuntimeError("O arquivo-fonte mudou durante a avaliação.")
    manifest = {
        "protocolo_versao": PROTOCOL_VERSION,
        "avaliacao": "retrospectiva_desenvolvimento_snapshot_revisado",
        "executado_utc": datetime.now(timezone.utc).isoformat(),
        "fonte": str(input_path), "fonte_sha256": source_hash,
        "script_sha256": sha256(Path(__file__)),
        "alvo": "roubo_rua", "fmun_cod": MUNICIPALITY, "horizonte": HORIZON,
        "primeiro_alvo": TARGET_START, "ultimo_alvo": TARGET_END,
        "origens_por_metodo": 70, "previsoes_retrospectivas": len(predictions),
        "valores_posteriores_a_out2023_interpretados": False,
        "reserva_avaliada": False, "extensoes_avaliadas": False,
        "disponibilidade_historica_reconstruida": False,
        "parametros_treinados": False, "novas_dependencias": False,
        "ordem_desempate_ids": list(METHODS),
        "simplicidade_baselines": "equivalente",
        "baseline_selecionado_desenvolvimento": choose_baseline(totals),
        "referencia_fixa_ganho": "sazonal_ingenuo",
    }
    output_path.mkdir(parents=True)
    write_csv(output_path / "previsoes_desenvolvimento.csv", predictions)
    write_csv(output_path / "metricas_desenvolvimento.csv", totals)
    write_csv(output_path / "metricas_por_ano.csv", annual)
    (output_path / "manifesto.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "data/raw/BaseMunicipioMensal.csv")
    parser.add_argument("--output", type=Path, default=ROOT / "sdd/baselines_desenvolvimento_v1")
    args = parser.parse_args()
    print(json.dumps(run(args.input, args.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
