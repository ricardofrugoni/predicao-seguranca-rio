"""Benchmark local de duas receitas congeladas, sem avaliação da reserva."""
from __future__ import annotations
import argparse
import csv
import ctypes
from ctypes import wintypes
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone

if __package__:
    from . import avaliar_baselines as base
    from . import avaliar_regressao as reg
else:
    import avaliar_baselines as base
    import avaliar_regressao as reg

ROOT = base.ROOT
ORIGINS = ('2017-11', '2020-10', '2023-08')
METHODS = ('ultimo_valor', reg.MODEL_ID)
SOURCE = ROOT / 'data/raw/BaseMunicipioMensal.csv'
OUT = ROOT / 'sdd/benchmark_suficiencia_v1'
POLICY = ROOT / 'sdd/limites_suficiencia_v1_20261017/limites_suficiencia.json'


def percentile(values, fraction):
    if not values or not 0 < fraction <= 1:
        raise ValueError('Percentil sem amostra ou fração inválida.')
    return sorted(values)[math.ceil(fraction * len(values)) - 1]


def peak_working_set():
    """Pico do processo completo desde seu início; bytes, API nativa Windows."""
    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in (
                'PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
                'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
                'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    api = ctypes.WinDLL('psapi', use_last_error=True).GetProcessMemoryInfo
    api.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    api.restype = wintypes.BOOL
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not api(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return counters.PeakWorkingSetSize


def load_prefix(path, origin):
    # Recusa meses fora do plano antes de ler qualquer contagem.
    if origin not in ORIGINS:
        raise ValueError('Origem fora do benchmark de desenvolvimento.')
    series = {}
    with path.open(encoding='latin-1', newline='') as stream:
        reader = csv.DictReader(stream, delimiter=';')
        if not {'ano', 'mes', 'fmun_cod', 'roubo_rua', 'fase'}.issubset(reader.fieldnames or []):
            raise ValueError('Campos obrigatórios ausentes.')
        for row in reader:
            if row['fmun_cod'] != base.MUNICIPALITY:
                continue
            month = f"{int(row['ano']):04d}-{int(row['mes']):02d}"
            if not base.HISTORY_START <= month <= origin:
                continue
            base.shift_month(month, 0)
            value = float(row['roubo_rua'])
            if month in series or not math.isfinite(value) or value < 0 or not value.is_integer():
                raise ValueError('Chave duplicada ou contagem inválida.')
            if int(row['fase']) not in (2, 3):
                raise ValueError('Fase inválida.')
            series[month] = int(value)
    months = base.month_range(base.HISTORY_START, origin)
    if set(series) != set(months) or len(months) < base.MIN_HISTORY:
        raise ValueError('Cobertura do prefixo inválida.')
    return [series[m] for m in months]


def infer(method, latest, fit=None):
    if method == 'ultimo_valor':
        # Mesma expressão da receita congelada; sem calcular outros três baselines.
        result = float(latest)
        if not math.isfinite(result) or result < 0:
            raise ValueError('Previsão inválida.')
        return result
    if method != reg.MODEL_ID:
        raise ValueError('Método fora do plano.')
    return reg.predict(fit, latest)


def write_json(path, data):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def worker(method, origin, artifact):
    # Imports/início do interpretador também entram no relógio externo do pai.
    start = time.perf_counter_ns()
    history = load_prefix(SOURCE, origin)
    read_end = time.perf_counter_ns()
    fit_start = time.perf_counter_ns()
    fit = reg.fit_h2(history) if method == reg.MODEL_ID else None
    fit_end = time.perf_counter_ns()
    forecast = infer(method, history[-1], fit)
    prediction_end = time.perf_counter_ns()
    result = dict(metodo=method, origem_t=origin, mes_alvo=base.shift_month(origin, 2),
                  previsao=forecast, n_meses=len(history),
                  intercepto=fit.intercept if fit else None, peso=fit.slope if fit else None,
                  n_pares=fit.pairs if fit else 0, timestamp_emissao_real=None,
                  disponibilidade='retrospectiva_revisada_nao_operacional',
                  leitura_ns=read_end-start, ajuste_ns=fit_end-fit_start,
                  inferencia_ns=prediction_end-fit_end)
    write_json(artifact, result)
    result['pico_memoria_bytes'] = peak_working_set()
    # Segunda consulta após preparar o payload: inclui alocações da instrumentação.
    payload = json.dumps(result)
    result['pico_memoria_bytes'] = max(result['pico_memoria_bytes'], peak_working_set())
    print(json.dumps(result), flush=True)


def protected_hashes():
    files = list((ROOT/'data/raw').rglob('*'))
    for folder in ('sdd/baselines_desenvolvimento_v1', 'sdd/regressao_desenvolvimento_v1',
                   'sdd/primeiro_modelo_20261017', 'sdd/protocolo_roubo_rua_20261017',
                   'sdd/limites_suficiencia_v1_20261017'):
        files.extend((ROOT/folder).rglob('*'))
    files += [ROOT/p for p in ('pyproject.toml', 'uv.lock', 'scripts/avaliar_baselines.py',
                               'scripts/avaliar_regressao.py')]
    return {str(p.relative_to(ROOT)): base.sha256(p) for p in sorted(set(files)) if p.is_file()}


def environment():
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                        r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
        cpu = winreg.QueryValueEx(key, 'ProcessorNameString')[0].strip()
    class Memory(ctypes.Structure):
        _fields_ = [('length', wintypes.DWORD), ('load', wintypes.DWORD)] + [
            (n, ctypes.c_ulonglong) for n in ('physical', 'available', 'page', 'avail_page',
                                             'virtual', 'avail_virtual', 'extended')]
    mem = Memory()
    mem.length = ctypes.sizeof(mem)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(Memory)]
    kernel.GlobalMemoryStatusEx.restype = wintypes.BOOL
    if not kernel.GlobalMemoryStatusEx(ctypes.byref(mem)):
        raise ctypes.WinError(ctypes.get_last_error())
    return dict(os=platform.platform(), cpu=cpu, cpus_logicas=os.cpu_count(),
                ram_bytes=mem.physical, memoria_carga_percentual=mem.load,
                python=sys.version, arquitetura=platform.machine(),
                dependencias={d.metadata['Name']: d.version for d in importlib.metadata.distributions()},
                condicoes='Sessão local interativa; caches de disco não esvaziados; energia e carga concorrente não controladas. Processos medidos sequencialmente, sem GPU.',
                relogio=vars(time.get_clock_info('perf_counter')))


def run():
    OUT.mkdir()  # Sem sobrescrever resultados de qualquer tentativa anterior.
    (OUT/'emissoes').mkdir()
    before = protected_hashes()
    policy = json.loads(POLICY.read_text(encoding='utf-8'))
    config = policy['benchmark_futuro']
    with (ROOT/'sdd/protocolo_roubo_rua_20261017/calendario_validacao.csv').open(encoding='utf-8-sig') as f:
        calendar = [r for r in csv.DictReader(f, delimiter=';') if r['bloco']=='desenvolvimento']
    if tuple(calendar[i]['ultimo_mes_observado_t'] for i in (0,35,69)) != ORIGINS:
        raise ValueError('Calendário divergente.')
    plan = dict(inicio_utc=datetime.now(timezone.utc).isoformat(), ambiente=environment(),
                origens=ORIGINS, metodos=METHODS, hashes_antes=before,
                politica_sha256=base.sha256(POLICY), script_sha256=base.sha256(Path(__file__)),
                ordem='repetição, origem cronológica, método (último valor, regressão)',
                memoria='GetProcessMemoryInfo/PeakWorkingSetSize via ctypes, processo inteiro; consulta após escrita e preparação do payload, antes do encerramento. Inclui imports/instrumentação; não inclui coordenador. Sem tracemalloc.',
                emissao='perf_counter_ns no pai, imediatamente antes de subprocess.run até seu retorno; inclui startup, imports, leitura/validação prefixo, ajuste receita fixa, previsão, fechamento do JSON, telemetria e encerramento; escrita com cache normal do SO, sem fsync.',
                inferencia='modelo previamente congelado; chamada infer com validação de saída; dois relógios por amostra, sem subtrair overhead.',
                reestimacao='90 reestimações da mesma receita linear nas três origens; sem novos candidatos, hiperparâmetros ou métricas preditivas.',
                limites={'inferencia_ns':1000000000, 'emissao_ns':60000000000, 'memoria_bytes':536870912})
    write_json(OUT/'plano_ambiente.json', plan)  # Congela antes da primeira medição.
    with (ROOT/'sdd/regressao_desenvolvimento_v1/previsoes_coeficientes.csv').open(encoding='utf-8-sig') as f:
        frozen = {r['origem_t']:r for r in csv.DictReader(f, delimiter=';') if r['origem_t'] in ORIGINS}
    raw_inference = []
    for origin in ORIGINS:
        history = load_prefix(SOURCE, origin)
        row = frozen[origin]
        fit = reg.Fit(float(row['intercepto']), float(row['peso']), int(row['n_pares_ajuste']), float(row['mse_ajuste']))
        for method in METHODS:
            for i in range(config['inferencia']['aquecimentos_por_origem'] + config['inferencia']['repeticoes_medidas_por_origem']):
                start = time.perf_counter_ns()
                value = infer(method, history[-1], fit)
                elapsed = time.perf_counter_ns()-start
                expected = float(history[-1]) if method=='ultimo_valor' else float(row['previsao'])
                if not math.isclose(value, expected, rel_tol=1e-12):
                    raise ValueError('Inferência divergiu da receita congelada.')
                raw_inference.append(dict(metodo=method, origem_t=origin, repeticao=i+1,
                    aquecimento=i<config['inferencia']['aquecimentos_por_origem'], duracao_ns=elapsed))
    write_json(OUT/'inferencia_bruta.json', raw_inference)
    emissions = []
    with (OUT/'emissoes_brutas.jsonl').open('x', encoding='utf-8') as log:
        for repeat in range(1, config['emissao_local']['processos_novos_por_origem']+1):
            for origin in ORIGINS:
                for method in METHODS:
                    artifact = OUT/'emissoes'/f'{method}_{origin}_{repeat:02d}.json'
                    command = [sys.executable, '-B', str(Path(__file__).resolve()), '--worker',
                               method, origin, str(artifact)]
                    start = time.perf_counter_ns()
                    item = dict(metodo=method, origem_t=origin, repeticao=repeat, estado='falha')
                    try:
                        proc = subprocess.run(command, capture_output=True, text=True, timeout=120)
                        elapsed = time.perf_counter_ns()-start
                        item.update(duracao_ns=elapsed, retorno=proc.returncode)
                        if proc.returncode:
                            raise ValueError(proc.stderr)
                        data = json.loads(proc.stdout)
                        expected = (load_prefix(SOURCE, origin)[-1] if method=='ultimo_valor'
                                    else float(frozen[origin]['previsao']))
                        if not math.isclose(data['previsao'], expected, rel_tol=1e-12):
                            raise ValueError('Previsão divergente da receita congelada.')
                        if data['mes_alvo'] > base.TARGET_END:
                            raise ValueError('Alvo fora do desenvolvimento.')
                        if method == reg.MODEL_ID:
                            for field in ('intercepto', 'peso'):
                                if not math.isclose(data[field], float(frozen[origin][field]), rel_tol=1e-12):
                                    raise ValueError('Coeficientes divergentes.')
                        item.update(estado='ok', telemetria=data)
                    except Exception as exc:
                        item.update(estado='falha', motivo=str(exc), duracao_ns=time.perf_counter_ns()-start)
                    emissions.append(item)
                    log.write(json.dumps(item, ensure_ascii=False)+'\n')
                    log.flush()
            if repeat % 5 == 0:
                print(f'{repeat*6}/180 emissões registradas', flush=True)
    summary = []
    for origin in ORIGINS:
        for method in METHODS:
            inf = [r['duracao_ns'] for r in raw_inference if r['metodo']==method and r['origem_t']==origin and not r['aquecimento']]
            runs = [r for r in emissions if r['metodo']==method and r['origem_t']==origin]
            good = [r for r in runs if r['estado']=='ok']
            durations = [r['duracao_ns'] for r in good]
            peak = max((r['telemetria']['pico_memoria_bytes'] for r in good), default=None)
            record = dict(metodo=method, origem_t=origin, n_inferencia=len(inf), n_emissoes=len(runs),
                          falhas=len(runs)-len(good), pico_memoria_bytes=peak)
            for kind, values in (('inferencia', inf), ('emissao', durations),
                                 ('ajuste', [r['telemetria']['ajuste_ns'] for r in good])):
                record.update({f'{kind}_p50_ns':percentile(values,.5) if values else None,
                               f'{kind}_p95_ns':percentile(values,.95) if values else None,
                               f'{kind}_max_ns':max(values) if values else None})
            record['S3'] = len(inf)==200 and record['inferencia_p95_ns']<=1000000000
            record['S4'] = len(good)==30 and record['emissao_p95_ns']<=60000000000
            record['S5'] = len(good)==30 and peak<=536870912
            summary.append(record)
    after = protected_hashes()
    write_json(OUT/'resumo.json', dict(resultados=summary,
        hashes_preservados=before==after, hashes_depois=after,
        reserva_avaliada=False, novos_candidatos=False,
        fim_utc=datetime.now(timezone.utc).isoformat()))
    if before != after:
        raise ValueError('Arquivo protegido alterado.')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', nargs=3, metavar=('METODO','ORIGEM','ARTEFATO'))
    args = parser.parse_args()
    if args.worker:
        method, origin, output = args.worker
        if method not in METHODS or origin not in ORIGINS:
            raise ValueError('Fora do plano.')
        artifact = Path(output).resolve()
        if artifact.parent != (OUT/'emissoes').resolve():
            raise ValueError('Artefato fora da pasta do benchmark.')
        worker(method, origin, artifact)
    else:
        run()
