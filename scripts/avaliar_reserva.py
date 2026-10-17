"""Avaliação final congelada: último valor h=2, reserva 2024–2025.

Somente biblioteca padrão. Não treina, não seleciona método e não avalia 2026.
Resultados existentes nunca são sobrescritos.
"""
from __future__ import annotations
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import uuid

if __package__:
    from . import avaliar_baselines as base
else:
    import avaliar_baselines as base

ROOT = base.ROOT
SOURCE = ROOT/'data/raw/BaseMunicipioMensal.csv'
FREEZE = ROOT/'sdd/congelamento_ultimo_valor_reserva_v1'
OUT = ROOT/'sdd/avaliacao_final_reserva_v1'
TARGETS = tuple(base.month_range('2024-01', '2025-12'))
ORIGINS = tuple(base.shift_month(s, -2) for s in TARGETS)
METHODS = ('ultimo_valor', 'sazonal_ingenuo')


def utc():
    return datetime.now(timezone.utc).isoformat()


def save_json(path, data):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write('\n')


def load_window(path, start, end):
    """Interpreta contagens/fases somente na janela solicitada, nunca em 2026."""
    if not base.HISTORY_START <= start <= end <= TARGETS[-1]:
        raise ValueError('Janela fora do escopo congelado.')
    series = {}
    with path.open(encoding='latin-1', newline='') as stream:
        reader = csv.DictReader(stream, delimiter=';')
        required = {'fmun_cod', 'ano', 'mes', 'roubo_rua', 'fase'}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError('Campos obrigatórios ausentes.')
        for row in reader:
            if row['fmun_cod'] != base.MUNICIPALITY:
                continue
            month = f"{int(row['ano']):04d}-{int(row['mes']):02d}"
            if not start <= month <= end:
                continue
            base.shift_month(month, 0)
            if month in series:
                raise ValueError(f'Chave duplicada: {month}')
            value = float(row['roubo_rua'])
            if not math.isfinite(value) or value < 0 or not value.is_integer():
                raise ValueError(f'Contagem inválida: {month}')
            phase = int(row['fase'])
            if phase not in (2, 3):
                raise ValueError(f'Fase inválida: {month}, fase={phase}')
            series[month] = base.Observation(int(value), phase)
    if set(series) != set(base.month_range(start, end)):
        raise ValueError(f'Cobertura incompleta: {start}..{end}')
    return series


def predict_origin(path, origin):
    if origin not in ORIGINS:
        raise ValueError('Origem fora da reserva congelada.')
    observations = load_window(path, base.HISTORY_START, origin)
    months = base.month_range(base.HISTORY_START, origin)
    history = [observations[m].value for m in months]
    if len(history) < base.MIN_HISTORY:
        raise ValueError('Histórico insuficiente.')
    # Somente as duas expressões congeladas; não calcular outros candidatos.
    predictions = {'ultimo_valor':float(history[-1]), 'sazonal_ingenuo':float(history[-11])}
    scale = base.seasonal_scale(history)
    return [dict(bloco='reserva_retrospectiva', metodo=method, origem_t=origin,
                 mes_alvo=base.shift_month(origin, 2),
                 mes_emissao_simulada=base.shift_month(origin, 1),
                 timestamp_emissao_real=None, historico_inicio=base.HISTORY_START,
                 historico_fim=origin, n_meses_historico=len(months),
                 fase_ultimo_mes_no_snapshot=observations[origin].phase,
                 referencia_sazonal=base.shift_month(origin, -10),
                 previsao=value, escala_mase=scale, estado_previsao='ok', motivo_previsao=None,
                 disponibilidade_historica='nao_reconstruida_snapshot_revisado')
            for method, value in predictions.items()]


def generate_predictions(path):
    rows = []
    for origin in ORIGINS:
        try:
            group = predict_origin(path, origin)
            if any(not math.isfinite(r['previsao']) or r['previsao']<0 for r in group):
                raise ValueError('Previsão inválida; sem clipping/fallback.')
            rows.extend(group)
        except (ValueError, OSError, OverflowError) as exc:
            for method in METHODS:
                rows.append(dict(bloco='reserva_retrospectiva', metodo=method,
                    origem_t=origin, mes_alvo=base.shift_month(origin, 2),
                    mes_emissao_simulada=base.shift_month(origin, 1), timestamp_emissao_real=None,
                    historico_inicio=base.HISTORY_START, historico_fim=origin,
                    n_meses_historico=None, fase_ultimo_mes_no_snapshot=None,
                    referencia_sazonal=base.shift_month(origin, -10), previsao=None,
                    escala_mase=None, estado_previsao='falha', motivo_previsao=str(exc),
                    disponibilidade_historica='nao_reconstruida_snapshot_revisado'))
    return rows


def join_labels(path, predictions):
    labels = {}
    for target in TARGETS:
        try:
            label = load_window(path, target, target)[target]
            labels[target] = (label, None if label.phase==3 else f'Alvo sem fase 3: {target}, fase={label.phase}')
        except (ValueError, OSError, OverflowError) as exc:
            labels[target] = (None, str(exc))
    rows = []
    for pred in predictions:
        label, reason = labels[pred['mes_alvo']]
        valid = pred['estado_previsao']=='ok' and label is not None and reason is None
        rows.append(dict(**pred, observado=label.value if label else None,
                         fase_rotulo_no_snapshot=label.phase if label else None,
                         erro=pred['previsao']-label.value if valid else None,
                         estado_pontuacao='ok' if valid else 'falha',
                         motivo_pontuacao=reason or pred['motivo_previsao']))
    return rows


def score_tables(rows):
    expected = {(m, s) for m in METHODS for s in TARGETS}
    if len(rows)!=48 or {(r['metodo'],r['mes_alvo']) for r in rows} != expected:
        raise ValueError('Não omitir ou duplicar métodos/origens.')
    scores = []
    for period in ('reserva_2024_2025','2024','2025'):
        group = rows if period=='reserva_2024_2025' else [r for r in rows if r['mes_alvo'].startswith(period)]
        count = 24 if period=='reserva_2024_2025' else 12
        # Não publicar resultado principal com denominador parcial.
        if any(r['estado_pontuacao']!='ok' for r in group):
            continue
        by_method = {m:base.metrics([r for r in group if r['metodo']==m]) for m in METHODS}
        ref = by_method['sazonal_ingenuo']['mae']
        for method in METHODS:
            if by_method[method]['n_origens'] != count:
                raise ValueError('Denominador inesperado.')
            scores.append(dict(periodo=period, metodo=method, **by_method[method],
                ganho_mae_vs_sazonal=1-by_method[method]['mae']/ref if ref else None))
    return scores


def verify_freeze():
    contract = json.loads((FREEZE/'contrato_congelamento.json').read_text(encoding='utf-8'))
    evidence = json.loads((FREEZE/'verificacao_preparacao.json').read_text(encoding='utf-8'))
    for name, digest in evidence['artefatos_preparados'].items():
        if base.sha256(FREEZE/name)!=digest:
            raise ValueError(f'Congelamento alterado: {name}')
    protected = evidence['hashes_depois'].copy()
    for path in FREEZE.iterdir():
        if path.is_file():
            protected[str(path.relative_to(ROOT))] = base.sha256(path)
    # Novos arquivos de implementação/teste registrados antes de acessar a reserva.
    for path in (Path(__file__), ROOT/'tests/test_reserva.py'):
        protected[str(path.relative_to(ROOT))] = base.sha256(path)
    for name, digest in protected.items():
        if base.sha256(ROOT/name)!=digest:
            raise ValueError(f'Arquivo congelado alterado: {name}')
    if base.sha256(SOURCE)!=contract['integridade']['snapshot_sha256']:
        raise ValueError('Snapshot não corresponde ao congelado.')
    with (FREEZE/'calendario_reserva_planejado.csv').open(encoding='utf-8-sig') as stream:
        calendar = list(csv.DictReader(stream, delimiter=';'))
    if len(calendar)!=24 or tuple(r['mes_alvo_s'] for r in calendar)!=TARGETS or tuple(r['ultimo_mes_observado_t'] for r in calendar)!=ORIGINS:
        raise ValueError('Calendário fora do plano congelado.')
    for row in calendar:
        origin = row['ultimo_mes_observado_t']
        if (row['historico_inicio']!=base.HISTORY_START or row['historico_fim']!=origin
            or row['referencia_sazonal_s_menos_12']!=base.shift_month(origin,-10)
            or row['mes_emissao_simulada']!=base.shift_month(origin,1)
            or int(row['meses_historico'])!=len(base.month_range(base.HISTORY_START,origin))):
            raise ValueError('Corte inconsistente no calendário.')
    return contract, protected


def guard_output(source, output):
    if output.resolve().is_relative_to(source.resolve().parent):
        raise ValueError('Saída não pode ficar junto à fonte.')
    if output.exists():
        raise FileExistsError('Resultados anteriores não serão sobrescritos.')


def run():
    guard_output(SOURCE, OUT)
    contract, protected = verify_freeze()
    OUT.mkdir()
    run_id = 'reserva_v1_'+uuid.uuid4().hex
    manifest = dict(run_id=run_id,inicio_utc=utc(),estado='iniciada',
        autorizacao='Pedido explícito do usuário para implementar e executar a reserva 2024–2025.',
        contrato_id=contract['id'],contrato_sha256=base.sha256(FREEZE/'contrato_congelamento.json'),
        fonte=str(SOURCE),fonte_sha256=base.sha256(SOURCE),hashes_antes=protected,
        metodos=list(METHODS),metodo_escolhido='ultimo_valor',referencia_fixa='sazonal_ingenuo',
        treino_realizado=False,novas_dependencias=False,extensoes_avaliadas=False,
        selecao_reaberta=False,reserva_consumida=True,
        disponibilidade_historica_reconstruida=False,teste_totalmente_intocado=False)
    save_json(OUT/'manifesto_inicio.json',manifest)
    try:
        predictions = generate_predictions(SOURCE)
        base.write_csv(OUT/'previsoes_congeladas.csv', predictions)
        prediction_digest = base.sha256(OUT/'previsoes_congeladas.csv')
        save_json(OUT/'congelamento_previsoes.json',dict(run_id=run_id,gravado_utc=utc(),
            sha256=prediction_digest,n_linhas=len(predictions),rotulos_unidos=False,
            nota='Nenhum rótulo corrente usado na previsão. Meses anteriores permitidos são entradas de origens posteriores.'))
        # Somente depois de fechar/gravar/hashar todas as previsões unir rótulos.
        scored = join_labels(SOURCE, predictions)
        base.write_csv(OUT/'previsoes_pontuadas.csv',scored)
        scores = score_tables(scored)
        if scores:
            base.write_csv(OUT/'metricas_reserva.csv',scores)
        failures = [r for r in scored if r['estado_pontuacao']!='ok']
        coverage = {m:dict(tentativas=24,previsoes_validas=sum(r['estado_previsao']=='ok' for r in scored if r['metodo']==m),
                         origens_pontuadas=sum(r['estado_pontuacao']=='ok' for r in scored if r['metodo']==m)) for m in METHODS}
        save_json(OUT/'cobertura_falhas.json',dict(cobertura=coverage,falhas=failures,
                  avaliacao_completa=len(scored)==48 and not failures,
                  politica='Não reportar bloco principal incompleto; recortes completos eventualmente disponíveis não o substituem.'))
        after={name:base.sha256(ROOT/name) for name in protected}
        if after!=protected or base.sha256(OUT/'previsoes_congeladas.csv')!=prediction_digest:
            raise ValueError('Arquivo protegido/previsões congeladas alterado.')
        manifest.update(estado='concluida' if not failures else 'incompleta_com_falhas',fim_utc=utc(),
            reserva_avaliada=True,hashes_depois=after,hashes_preservados=True,
            previsoes_sha256=prediction_digest,previsoes_antes_da_pontuacao=True,
            artefatos_sha256={p.name:base.sha256(p) for p in OUT.iterdir() if p.is_file()})
    except Exception as exc:
        manifest.update(estado='falha_execucao',fim_utc=utc(),erro=str(exc))
        save_json(OUT/'manifesto.json',manifest)
        raise
    save_json(OUT/'manifesto.json',manifest)
    print(json.dumps(dict(estado=manifest['estado'],run_id=run_id,cobertura=coverage,metricas=scores),ensure_ascii=False,indent=2))
    return manifest


if __name__=='__main__':
    run()
