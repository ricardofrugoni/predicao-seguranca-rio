"""Dados exclusivamente fictícios, sem acesso ao CSV do ISP ou ao SDD."""
import csv
from pathlib import Path


def linhas_csv(fim='2026-11'):
    ano,mes=2014,1
    rows=[]
    while f'{ano:04d}-{mes:02d}'<=fim:
        rows.append(dict(fmun_cod='3304557',ano=str(ano),mes=str(mes),roubo_rua=str(100+len(rows)),fase='3'))
        mes+=1
        if mes==13:ano,mes=ano+1,1
    return rows


def escrever_csv(path:Path,rows=None):
    with path.open('w',encoding='latin-1',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=['fmun_cod','ano','mes','roubo_rua','fase'],delimiter=';')
        writer.writeheader()
        writer.writerows(linhas_csv() if rows is None else rows)



def evidencia_manual(hash_original, **alteracoes):
    data=dict(schema_version='1.0',tipo='observacao_manual',
        fonte_url='https://www.ispdados.rj.gov.br/Arquivos/BaseMunicipioMensal.csv',
        observado_em='2026-12-10T14:59:00+00:00',csv_sha256=hash_original,
        registrado_por='OPERADOR FICTICIO',descricao='EVIDENCIA INTEGRALMENTE FICTICIA PARA TESTES')
    data.update(alteracoes)
    return data


def escrever_evidencia(path,csv_path,**alteracoes):
    import hashlib,json
    data=evidencia_manual(hashlib.sha256(csv_path.read_bytes()).hexdigest(),**alteracoes)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    return data
