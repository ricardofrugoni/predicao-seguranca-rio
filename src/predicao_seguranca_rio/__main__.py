"""Recepção, coleta e emissão explícitas; nenhuma operação inicia outra automaticamente."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from .persistencia import ErroIntegridade, receber_csv, coletar_csv_fonte, emitir_previsao, consultar_emissao, observar_rotulos, pontuar_novembro


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv',nargs='?',type=Path,help='Arquivo local; será aberto somente para leitura.')
    parser.add_argument('--dados',type=Path,default=Path('data'),help='Raiz para novos snapshots e registros locais.')
    parser.add_argument('--origem-declarada',help='Descrição informada pelo operador; não comprova coleta/publicação.')
    parser.add_argument('--evidencia',type=Path,help='Registro manual JSON, preservado e validado localmente; não consulta a fonte.')
    parser.add_argument('--coletar-fonte',action='store_true',help='Executa uma coleta HTTPS explícita da URL fixada, sem emitir previsão.')
    parser.add_argument('--emitir-coleta',help='Emite t+2 usando a identidade de uma coleta concluída; não acessa a rede.')
    parser.add_argument('--consultar-emissao',help='Consulta uma identidade de emissão existente, sem recalcular.')
    parser.add_argument('--observar-rotulos',help='Classifica rótulos locais de novembro/2026 ligados à emissão informada; sem rede ou métricas.')
    parser.add_argument('--pontuar-novembro',help='Pontua referências locais confirmadas nos três conjuntos, sem rede, observação ou emissão.')
    parser.add_argument('--corte',help='Corte ISO 8601 com fuso, obrigatório para observar rótulos ou pontuar novembro.')
    args=parser.parse_args()
    if sum((bool(args.csv),args.coletar_fonte,bool(args.emitir_coleta),bool(args.consultar_emissao),bool(args.observar_rotulos),bool(args.pontuar_novembro)))!=1:
        parser.error('Escolha apenas uma operação: CSV, coleta, emissão, consulta, observação ou pontuação.')
    if bool(args.observar_rotulos or args.pontuar_novembro)!=bool(args.corte):
        parser.error('Observação e pontuação exigem --corte; outras operações não aceitam --corte.')
    if not args.csv and (args.evidencia or args.origem_declarada):
        parser.error('Somente recepção de CSV aceita evidência/origem manual.')
    try:
        if args.pontuar_novembro:
            result=pontuar_novembro(args.dados,args.pontuar_novembro,corte=args.corte)
        elif args.observar_rotulos:
            result=observar_rotulos(args.dados,args.observar_rotulos,corte=args.corte)
        elif args.emitir_coleta:
            result=emitir_previsao(args.dados,args.emitir_coleta)
        elif args.consultar_emissao:
            result=consultar_emissao(args.dados,args.consultar_emissao)
        elif args.coletar_fonte:
            result=coletar_csv_fonte(args.dados)
        else:
            result=receber_csv(args.csv,args.dados,recebido_em=datetime.now(timezone.utc),
                               origem_declarada=args.origem_declarada,evidencia=args.evidencia)
    except (OSError,ValueError,ErroIntegridade) as exc:
        print(json.dumps(dict(estado='pontuacao_bloqueada' if args.pontuar_novembro else 'recepcao_nao_confirmada',motivo=str(exc),emissao_realizada=False),ensure_ascii=False))
        return 2
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if args.emitir_coleta or args.consultar_emissao or args.observar_rotulos or args.pontuar_novembro:return 0
    if args.coletar_fonte:
        return 0 if result['estado'] in ('coleta_validada','aguardando_dados') else 2
    return 2 if result['estado']=='falha_validacao' or result['evidencia_validacao']['estado']=='rejeitada' else 0


if __name__=='__main__':
    raise SystemExit(main())
