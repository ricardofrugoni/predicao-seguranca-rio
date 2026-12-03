"""Exporta os resultados congelados da previsão t+2 para um JSON versionado.

Lê os artefatos locais (sdd/ e data/local/, ignorados pelo Git) e grava
resultados/avaliacao_t2_v1.json, que alimenta o painel público. Não recalcula
previsões nem métricas: apenas copia valores já registrados e confere totais.
Somente biblioteca padrão.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESENVOLVIMENTO = ROOT/'sdd/baselines_desenvolvimento_v1'
RESERVA = ROOT/'sdd/avaliacao_final_reserva_v1'
EXECUCOES = ROOT/'data/local/execucoes'
SAIDA = ROOT/'resultados/avaliacao_t2_v1.json'
METODOS = ('ultimo_valor', 'sazonal_ingenuo')


def _ler(path: Path) -> list[dict]:
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream, delimiter=';'))


def _numero(texto: str) -> float | None:
    return None if texto in ('', None) else float(texto)


def _origens(path: Path, bloco: str) -> list[dict]:
    """Une as previsões dos dois métodos por mês-alvo."""
    por_alvo: dict[str, dict] = {}
    for linha in _ler(path):
        if linha['metodo'] not in METODOS:
            continue
        item = por_alvo.setdefault(linha['mes_alvo'], dict(
            bloco=bloco, origem=linha['origem_t'], mes_alvo=linha['mes_alvo'],
            observado=int(linha['observado'])))
        if item['origem'] != linha['origem_t'] or item['observado'] != int(linha['observado']):
            raise ValueError(f'Origem ou observado divergente em {linha["mes_alvo"]}.')
        item[linha['metodo']] = _numero(linha['previsao'])
    linhas = [por_alvo[k] for k in sorted(por_alvo)]
    if any(set(METODOS) - set(l) for l in linhas):
        raise ValueError(f'Previsão ausente em {path.name}.')
    return linhas


def _metricas(path: Path) -> list[dict]:
    campos = ('mae', 'rmse', 'vies', 'mase', 'ganho_mae_vs_sazonal')
    return [dict(periodo=l['periodo'], metodo=l['metodo'], n_origens=int(l['n_origens']),
                 **{c: _numero(l[c]) for c in campos})
            for l in _ler(path) if l['metodo'] in METODOS]


def _conferir_mae(origens: list[dict], metricas: list[dict], periodo: str) -> None:
    for metodo in METODOS:
        mae = sum(abs(o[metodo]-o['observado']) for o in origens)/len(origens)
        registrado = next(m['mae'] for m in metricas if m['periodo'] == periodo and m['metodo'] == metodo)
        if not math.isclose(mae, registrado, rel_tol=0, abs_tol=1e-9):
            raise ValueError(f'MAE de {metodo} em {periodo} não confere: {mae} != {registrado}.')


def _emissoes_reais() -> list[dict]:
    emissoes = []
    for pasta in sorted(EXECUCOES.glob('emissao_*')):
        confirmacao = json.loads((pasta/'confirmacao.json').read_text(encoding='utf-8'))
        eventos = json.loads((pasta/'eventos.json').read_text(encoding='utf-8'))['eventos']
        evento = next(e for e in eventos if e.get('estado') == 'emitida')
        if confirmacao.get('estado') != 'confirmada' or evento.get('ambiente') != 'real':
            continue
        emissoes.append(dict(
            emissao_id=evento['emissao_id'], metodo=evento['metodo_id'],
            configuracao=evento['configuracao_id'], indicador=evento['indicador'],
            municipio=evento['municipio'], origem=evento['origem_t'], mes_alvo=evento['mes_alvo'],
            horizonte=evento['horizonte'], previsao=float(evento['contagem_origem']),
            emitida_em=evento['emissao_confirmada_em'],
            snapshot_sha256=evento['snapshot_entrada_sha256']))
    return emissoes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--saida', type=Path, default=SAIDA)
    args = parser.parse_args()
    dev = _origens(DESENVOLVIMENTO/'previsoes_desenvolvimento.csv', 'desenvolvimento')
    res = _origens(RESERVA/'previsoes_pontuadas.csv', 'avaliacao_final')
    metricas = _metricas(DESENVOLVIMENTO/'metricas_desenvolvimento.csv') + _metricas(RESERVA/'metricas_reserva.csv')
    _conferir_mae(dev, metricas, 'desenvolvimento')
    _conferir_mae(res, metricas, 'reserva_2024_2025')
    resultado = dict(
        schema_version='1.0',
        descricao='Resultados congelados da previsão t+2 de roubo de rua na capital; copiados sem recálculo.',
        configuracao='ultimo_valor_h2_congelado_v1', indicador='roubo_rua', municipio='3304557', horizonte=2,
        origens=dev+res, metricas=metricas, emissoes_reais=_emissoes_reais())
    args.saida.parent.mkdir(parents=True, exist_ok=True)
    args.saida.write_text(json.dumps(resultado, ensure_ascii=False, indent=1)+'\n', encoding='utf-8')
    print(f'{len(dev)} origens de desenvolvimento, {len(res)} da avaliação final e '
          f'{len(resultado["emissoes_reais"])} emissão(ões) real(is) exportadas para {args.saida}.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
