"""Receita linear_direta_h2_yt_v1, exclusivamente no desenvolvimento congelado."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from statistics import fmean
import csv

if __package__:
    from . import avaliar_baselines as base
else:
    import avaliar_baselines as base


MODEL_ID = "linear_direta_h2_yt_v1"


class InvalidModel(ValueError):
    """Falha explícita de ajuste/previsão; sem clipping ou fallback."""


@dataclass(frozen=True)
class Fit:
    intercept: float
    slope: float
    pairs: int
    train_mse: float


def fit_h2(history: list[int]) -> Fit:
    if len(history) < base.MIN_HISTORY:
        raise InvalidModel("Histórico inferior a 36 meses.")
    if any(not math.isfinite(v) or v < 0 for v in history):
        raise InvalidModel("Valor inválido no histórico de ajuste.")
    # Cada preditor em u recebe o rótulo u+2; último rótulo é t.
    x, z = history[:-2], history[2:]
    mean_x, mean_z = fmean(x), fmean(z)
    denominator = math.fsum((v - mean_x) ** 2 for v in x)
    if not math.isfinite(denominator) or denominator <= 0:
        raise InvalidModel("Variância do preditor nula ou não finita.")
    numerator = math.fsum((a - mean_x) * (b - mean_z) for a, b in zip(x, z))
    slope = numerator / denominator
    intercept = mean_z - slope * mean_x
    if not all(math.isfinite(v) for v in (intercept, slope)):
        raise InvalidModel("Coeficientes não finitos.")
    train_mse = fmean((intercept + slope * a - b) ** 2 for a, b in zip(x, z))
    if not math.isfinite(train_mse):
        raise InvalidModel("Perda de ajuste não finita.")
    return Fit(intercept, slope, len(x), train_mse)


def predict(fit: Fit, latest: int) -> float:
    forecast = fit.intercept + fit.slope * latest
    if not math.isfinite(forecast) or forecast < 0:
        raise InvalidModel("Previsão negativa ou não finita; não corrigida.")
    return forecast


def evaluate_development(series: dict[str, base.Observation]) -> list[dict]:
    rows = []
    for target in base.month_range(base.TARGET_START, base.TARGET_END):
        origin = base.shift_month(target, -2)
        months = base.month_range(base.HISTORY_START, origin)
        observations = [series[m] for m in months]
        truth = series[target]
        if truth.phase != 3 or any(o.phase not in (2, 3) for o in observations):
            raise ValueError(f"Fase inelegível em {origin} / {target}.")
        history = [o.value for o in observations]
        row = {
            "bloco": "desenvolvimento", "metodo": MODEL_ID,
            "origem_t": origin, "mes_alvo": target,
            "mes_emissao_simulada": base.shift_month(origin, 1),
            "timestamp_emissao_real": None,
            "historico_inicio": base.HISTORY_START, "historico_fim": origin,
            "n_meses_historico": len(history),
            "origem_ajuste_inicio": base.HISTORY_START,
            "origem_ajuste_fim": base.shift_month(origin, -2),
            "rotulo_ajuste_inicio": base.shift_month(base.HISTORY_START, 2),
            "rotulo_ajuste_fim": origin,
            "n_pares_ajuste": len(history) - 2,
            "intercepto": None, "peso": None,
            "mse_ajuste": None,
            "mse_ajuste_persistencia": fmean((a - b) ** 2 for a, b in zip(history[:-2], history[2:])),
            "previsao": None,
            "observado": truth.value, "fase_rotulo_no_snapshot": truth.phase,
            "fase_ultimo_mes_no_snapshot": observations[-1].phase,
            "erro": None, "escala_mase": base.seasonal_scale(history),
            "estado": "falha", "motivo": None,
            "disponibilidade_historica": "nao_reconstruida_snapshot_revisado",
        }
        try:
            fit = fit_h2(history)
            row.update(intercepto=fit.intercept, peso=fit.slope, mse_ajuste=fit.train_mse)
            forecast = predict(fit, history[-1])
            row.update(previsao=forecast, erro=forecast - truth.value, estado="ok")
        except (InvalidModel, OverflowError) as exc:
            row["motivo"] = str(exc)
        rows.append(row)
    if len(rows) != 70:
        raise ValueError("Número inesperado de origens; não omitir falhas.")
    return rows


def load_frozen_baselines(folder: Path, source_hash: str) -> list[dict]:
    manifest = json.loads((folder / "manifesto.json").read_text(encoding="utf-8"))
    if manifest["fonte_sha256"] != source_hash or manifest["horizonte"] != 2:
        raise ValueError("Baselines e regressão não compartilham o mesmo snapshot/horizonte.")
    with (folder / "previsoes_desenvolvimento.csv").open(encoding="utf-8-sig", newline="") as stream:
        records = list(csv.DictReader(stream, delimiter=";"))
    expected = set(base.month_range(base.TARGET_START, base.TARGET_END))
    if len(records) != 280:
        raise ValueError("Baselines congelados sem cobertura completa.")
    rows = []
    for method in base.METHODS:
        selected = [r for r in records if r["metodo"] == method]
        if len(selected) != 70 or {r["mes_alvo"] for r in selected} != expected:
            raise ValueError("Origens dos baselines incompatíveis.")
        for r in selected:
            if r["origem_t"] != base.shift_month(r["mes_alvo"], -2):
                raise ValueError("Baseline com origem incompatível.")
            rows.append({**r, "previsao": float(r["previsao"]), "observado": int(r["observado"]),
                         "erro": float(r["erro"]), "escala_mase": float(r["escala_mase"]) if r["escala_mase"] else None})
    return rows


def score_complete(rows: list[dict], baselines: list[dict]) -> tuple[list[dict], list[dict]]:
    if len(rows) != 70 or any(r["estado"] != "ok" for r in rows):
        return [], []  # Falhas continuam no log; não selecionar sobre subconjunto favorável.
    methods = {m: [r for r in baselines if r["metodo"] == m] for m in base.METHODS}
    expected = {r["mes_alvo"] for r in rows}
    if len(expected) != 70 or any({r["mes_alvo"] for r in group} != expected for group in methods.values()):
        raise ValueError("Origens de comparação diferentes.")
    for group in methods.values():
        truth = {r["mes_alvo"]: r["observado"] for r in group}
        if any(truth[r["mes_alvo"]] != r["observado"] for r in rows):
            raise ValueError("Versões dos rótulos diferentes.")
    all_rows = baselines + rows
    totals, annual = [], []
    for period in ["desenvolvimento"] + sorted({r["mes_alvo"][:4] for r in rows}):
        groups = {m: [r for r in all_rows if r["metodo"] == m and (period == "desenvolvimento" or r["mes_alvo"].startswith(period))] for m in (*base.METHODS, MODEL_ID)}
        scores = {m: base.metrics(group) for m, group in groups.items()}
        seasonal = scores["sazonal_ingenuo"]["mae"]
        latest = scores["ultimo_valor"]["mae"]
        for method, score in scores.items():
            result = {"periodo": period, "metodo": method, **score,
                      "ganho_mae_vs_sazonal": 1 - score["mae"] / seasonal if seasonal else None,
                      "ganho_mae_vs_ultimo_valor": 1 - score["mae"] / latest if latest else None}
            (totals if period == "desenvolvimento" else annual).append(result)
    return totals, annual


def run(input_path: Path, baseline_folder: Path, output_path: Path) -> dict:
    input_path, baseline_folder, output_path = input_path.resolve(), baseline_folder.resolve(), output_path.resolve()
    if output_path.is_relative_to(input_path.parent):
        raise ValueError("Saída não pode ficar na pasta da fonte ou dentro dela.")
    if output_path.exists():
        raise FileExistsError("Pasta de saída já existe; não sobrescrever resultados.")
    source_hash = base.sha256(input_path)
    source = base.load_development_series(input_path)
    frozen = load_frozen_baselines(baseline_folder, source_hash)
    rows = evaluate_development(source)
    totals, annual = score_complete(rows, frozen)
    if base.sha256(input_path) != source_hash:
        raise RuntimeError("Fonte mudou durante a execução.")
    failures = [r for r in rows if r["estado"] != "ok"]
    baseline = next((r for r in totals if r["metodo"] == "ultimo_valor"), None)
    model = next((r for r in totals if r["metodo"] == MODEL_ID), None)
    pass_numeric = bool(model and baseline and model["mae"] < baseline["mae"] - 1)
    manifest = {
        "modelo_id": MODEL_ID, "protocolo_versao": base.PROTOCOL_VERSION,
        "executado_utc": datetime.now(timezone.utc).isoformat(),
        "avaliacao": "retrospectiva_desenvolvimento_snapshot_revisado",
        "fonte_sha256": source_hash, "script_sha256": base.sha256(Path(__file__)),
        "codigo_baselines_sha256": base.sha256(Path(base.__file__)),
        "baselines_manifesto_sha256": base.sha256(baseline_folder / "manifesto.json"),
        "baselines_previsoes_sha256": base.sha256(baseline_folder / "previsoes_desenvolvimento.csv"),
        "origens_planejadas": 70, "origens_validas": 70 - len(failures), "falhas": len(failures),
        "criterio": "MAE modelo < MAE ultimo_valor - 1; mesmas 70 origens, sem falhas",
        "limite_mae_estrito": baseline["mae"] - 1 if baseline else None,
        "elegivel_numerico": pass_numeric,
        "escolha_uso_desenvolvimento": MODEL_ID if pass_numeric else "ultimo_valor",
        "estado_escolha": "provisoria; sem avaliação da reserva ou validação operacional",
        "ensemble_usado": False, "reserva_avaliada": False, "extensoes_avaliadas": False,
        "novas_dependencias": False,
        "perda_otimizacao": "soma dos quadrados nos pares de ajuste; MSE registrado por origem",
        "metricas_satisfacao_usuarios": "nao_coletadas",
    }
    output_path.mkdir(parents=True)
    base.write_csv(output_path / "previsoes_coeficientes.csv", rows)
    if totals:
        base.write_csv(output_path / "comparacao_metricas.csv", totals)
        base.write_csv(output_path / "comparacao_por_ano.csv", annual)
    (output_path / "manifesto.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=base.ROOT / "data/raw/BaseMunicipioMensal.csv")
    parser.add_argument("--baselines", type=Path, default=base.ROOT / "sdd/baselines_desenvolvimento_v1")
    parser.add_argument("--output", type=Path, default=base.ROOT / "sdd/regressao_desenvolvimento_v1")
    args = parser.parse_args()
    print(json.dumps(run(args.input, args.baselines, args.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
