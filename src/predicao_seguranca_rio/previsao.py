"""Regras puras de validação da entrada mensal, sem disco, rede ou relógio global."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
import hashlib
import json
import math
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit

MUNICIPIO = '3304557'
INDICADOR = 'roubo_rua'
INICIO_HISTORICO = '2014-01'
MINIMO_MESES = 36
FUSO_NEGOCIO = 'America/Sao_Paulo'
CAMPOS = {'fmun_cod', 'ano', 'mes', 'fase', INDICADOR}


class ErroValidacao(ValueError):
    def __init__(self, codigo: str, mensagem: str):
        super().__init__(mensagem)
        self.codigo = codigo


def deslocar_mes(mes: str, passos: int) -> str:
    if not re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])', mes) or mes[:4]=='0000':
        raise ErroValidacao('mes_invalido', f'Competência inválida: {mes}')
    ano, numero = map(int, mes.split('-'))
    indice = ano*12 + numero-1 + passos
    if not 12 <= indice < 10000*12:
        raise ErroValidacao('mes_invalido', 'Deslocamento fora do calendário suportado.')
    return f'{indice//12:04d}-{indice%12+1:02d}'


def meses_entre(inicio: str, fim: str) -> list[str]:
    deslocar_mes(inicio, 0)
    deslocar_mes(fim, 0)
    result = []
    while inicio <= fim:
        result.append(inicio)
        if inicio == fim:
            break
        inicio = deslocar_mes(inicio, 1)
    return result


def contexto_temporal(instante: datetime) -> dict:
    if instante.tzinfo is None or instante.utcoffset() is None:
        raise ErroValidacao('instante_sem_fuso', 'O instante de recepção precisa de fuso explícito.')
    competencia = instante.astimezone(ZoneInfo(FUSO_NEGOCIO)).strftime('%Y-%m')
    return dict(competencia_emissao=competencia, origem_esperada=deslocar_mes(competencia, -1),
                mes_alvo_planejado=deslocar_mes(competencia, 1), fuso_negocio=FUSO_NEGOCIO)


def _inteiro(texto: str, campo: str, linha: int) -> int:
    try:
        value = Decimal(texto.strip())
    except (InvalidOperation, AttributeError):
        raise ErroValidacao('contagem_invalida', f'{campo} inválido na linha {linha}.') from None
    if not value.is_finite() or value < 0 or value != value.to_integral_value():
        raise ErroValidacao('contagem_invalida', f'{campo} deve ser inteiro finito não negativo, linha {linha}.')
    # Números que não cabem em float não podem alimentar a receita congelada.
    if value > Decimal('1.7976931348623157e308'):
        raise ErroValidacao('contagem_invalida', f'{campo} excede representação da receita, linha {linha}.')
    return int(value)


def _indexar_capital(colunas,linhas):
    """Estrutura e chaves comuns; não decide elegibilidade de emissão ou rótulo."""
    if len(colunas)!=len(set(colunas)) or not CAMPOS.issubset(colunas):
        raise ErroValidacao('cabecalho_invalido', 'Campos obrigatórios ausentes ou cabeçalho duplicado.')
    vistos, capital = set(), {}
    for numero, row in enumerate(linhas, 2):
        if None in row or any(value is None for value in row.values()):
            raise ErroValidacao('estrutura_invalida', f'Quantidade de campos inválida, linha {numero}.')
        municipio = row['fmun_cod'].strip()
        if not re.fullmatch(r'[0-9]{7}', municipio):
            raise ErroValidacao('chave_invalida', f'Código municipal inválido, linha {numero}.')
        year, month = row['ano'].strip(), row['mes'].strip()
        if not re.fullmatch(r'[0-9]{4}', year) or not re.fullmatch(r'[0-9]{1,2}', month):
            raise ErroValidacao('mes_invalido', f'Ano/mês inválido, linha {numero}.')
        mes = f'{int(year):04d}-{int(month):02d}'
        deslocar_mes(mes, 0)
        chave = (municipio, mes)
        if chave in vistos:
            raise ErroValidacao('chave_duplicada', f'Chave duplicada: {municipio}/{mes}.')
        vistos.add(chave)
        if municipio==MUNICIPIO:
            capital[mes] = (numero, row)
    return capital


def validar_csv(colunas: list[str], linhas: list[dict], competencia_emissao: str) -> dict:
    """Valida estrutura/chaves globais e valores apenas no prefixo da capital."""
    origem = deslocar_mes(competencia_emissao, -1)
    if origem < INICIO_HISTORICO:
        raise ErroValidacao('historico_insuficiente', 'Competência anterior ao início do histórico.')
    capital=_indexar_capital(colunas,linhas)
    if not capital:
        raise ErroValidacao('municipio_ausente', 'Capital ausente do CSV.')
    ultimo = max(capital)
    # Não recuar a origem para contornar o mês mais recente ou usar snapshot futuro.
    if ultimo > origem:
        raise ErroValidacao('mes_posterior_origem', f'CSV contém {ultimo}, posterior à origem esperada {origem}.')
    if ultimo < INICIO_HISTORICO:
        raise ErroValidacao('historico_insuficiente', 'Sem histórico no período requerido.')
    meses = meses_entre(INICIO_HISTORICO, ultimo)
    if len(meses)<MINIMO_MESES:
        raise ErroValidacao('historico_insuficiente', 'Histórico inferior a 36 meses.')
    if any(mes not in capital for mes in meses):
        raise ErroValidacao('lacuna_historico', 'Histórico mensal incompleto; sem imputação.')
    fases = {}
    for mes in meses:
        numero, row = capital[mes]
        _inteiro(row[INDICADOR], INDICADOR, numero)
        if row['fase'].strip() not in ('2', '3'):
            raise ErroValidacao('fase_invalida', f'Fase de entrada inválida em {mes}, linha {numero}.')
        fases[mes] = int(row['fase'])
    return dict(estado='validado' if ultimo==origem else 'aguardando_dados',
                codigo='csv_validado' if ultimo==origem else 'origem_ainda_nao_disponivel',
                municipio=MUNICIPIO, indicador=INDICADOR, competencia_emissao=competencia_emissao,
                origem_esperada=origem, ultimo_mes_disponivel=ultimo,
                historico_inicio=INICIO_HISTORICO, historico_fim=ultimo,
                n_meses_historico=len(meses), fase_ultimo_mes=fases[ultimo],
                n_linhas_csv=len(linhas), escopo_contagens='roubo_rua da capital no prefixo requerido')


CHAVE_ROTULO=dict(municipio=MUNICIPIO,indicador=INDICADOR,mes_alvo='2026-11')


def validar_rotulo(colunas,linhas,chave):
    if chave!=CHAVE_ROTULO:raise ErroValidacao('rotulo_fora_escopo','Somente novembro/2026 da capital está especificado.')
    capital=_indexar_capital(colunas,linhas)
    if chave['mes_alvo'] not in capital:return dict(codigo='alvo_ausente',fase=None,valor=None)
    numero,row=capital[chave['mes_alvo']]
    value=_inteiro(row[INDICADOR],INDICADOR,numero)
    if row['fase'].strip() not in ('2','3'):
        raise ErroValidacao('fase_invalida','Fase do alvo deve ser 2 ou 3.')
    return dict(codigo='rotulo_elegivel',fase=int(row['fase']),valor=value)


def _identidade_rotulo(prefixo,objeto):
    data=json.dumps(objeto,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('utf-8')
    return prefixo+hashlib.sha256(data).hexdigest()


PROTOCOLO_PONTUACAO = 'pontuacao_novembro_2026_v1'
CONJUNTOS_PONTUACAO = ('provisoria','principal','revisada')


def escopo_pontuacao(emissao):
    if ({k:emissao[k] for k in CHAVE_ROTULO}!=CHAVE_ROTULO
            or emissao['horizonte']!=2 or emissao['bloco']!='prospectivo'
            or emissao['configuracao_id']!=CONFIGURACAO_EMISSAO):
        raise ErroValidacao('pontuacao_fora_escopo','Somente o escopo congelado de novembro/2026.')
    return {k:emissao[k] for k in ('municipio','indicador','mes_alvo','horizonte','configuracao_id')}


def identificar_pontuacao(emissao_id,conjunto,observacao_id):
    if conjunto not in CONJUNTOS_PONTUACAO:
        raise ErroValidacao('conjunto_invalido','Conjunto de pontuação desconhecido.')
    return _identidade_rotulo('pontuacao_',dict(emissao_id=emissao_id,conjunto=conjunto,
        observacao_id=observacao_id,protocolo_pontuacao=PROTOCOLO_PONTUACAO))


def _numero_pontuacao(value):
    try:
        if type(value) not in (int,float) or value<0 or not math.isfinite(value):
            raise ValueError('Entrada numérica inválida.')
    except OverflowError as exc:
        raise ErroValidacao('numero_pontuacao_invalido','Entrada fora da representação finita.') from exc
    return value


def validar_entradas_pontuacao(emissao):
    for campo in ('previsao_bruta','referencia_sazonal_bruta'):
        _numero_pontuacao(emissao[campo])
    q=emissao['escala_mase_na_emissao']
    if q is None:
        if emissao['motivo_escala']!='escala_zero':
            raise ErroValidacao('escala_invalida','Escala ausente sem motivo escala_zero.')
    elif _numero_pontuacao(q)<=0 or emissao['motivo_escala'] is not None:
        raise ErroValidacao('escala_invalida','Escala deve ser positiva, finita e sem motivo de ausência.')


def calcular_contribuicao(emissao,conjunto,observacao):
    """Usa somente P/B/Q congelados; não consulta ou reestima série histórica."""
    validar_entradas_pontuacao(emissao)
    y=observacao['valor'];_numero_pontuacao(y)
    if type(y) is not int or type(observacao['fase']) is not int or observacao['fase']!=(2 if conjunto=='provisoria' else 3):
        raise ErroValidacao('referencia_invalida','Fase/contagem incompatível com o conjunto.')
    q=emissao['escala_mase_na_emissao']
    parcelas={}
    try:
        for nome,campo in (('ultimo_valor','previsao_bruta'),('sazonal','referencia_sazonal_bruta')):
            erro=emissao[campo]-y
            parcelas[nome]=dict(erro=erro,erro_absoluto=abs(erro),erro_quadratico=erro**2,
                erro_absoluto_escalado=abs(erro)/q if q is not None else None)
            if not all(v is None or math.isfinite(v) for v in parcelas[nome].values()):
                raise OverflowError('Parcela não finita.')
    except (OverflowError,ZeroDivisionError) as exc:
        raise ErroValidacao('falha_numerica','Contribuição não finita; pontuação bloqueada.') from exc
    return dict(pontuacao_id=identificar_pontuacao(emissao['emissao_id'],conjunto,observacao['observacao_id']),
        emissao_id=emissao['emissao_id'],conjunto=conjunto,observacao_id=observacao['observacao_id'],
        protocolo_pontuacao=PROTOCOLO_PONTUACAO,escopo=escopo_pontuacao(emissao),
        fase=observacao['fase'],valor_referencia=y,previsao_bruta=emissao['previsao_bruta'],
        referencia_sazonal_bruta=emissao['referencia_sazonal_bruta'],escala_mase_na_emissao=q,
        motivo_escala=emissao['motivo_escala'],parcelas=parcelas)


def construir_relatorio_pontuacao(escopo,emissao_id,conjunto,corte,contribuicao,ocorrencias,emissao_elegivel):
    """Escopo de um alvo; cada conjunto recebe no máximo uma contribuição."""
    motivo=(None if contribuicao else 'emissao_nao_disponivel_no_corte' if not emissao_elegivel
        else {'provisoria':'referencia_provisoria_ausente','principal':'referencia_principal_ausente',
              'revisada':'sem_revisao_posterior'}[conjunto])
    selecao=dict(emissao_id=emissao_id,pontuacao_id=contribuicao['pontuacao_id'] if contribuicao else None,
        estado='pontuado' if contribuicao else 'pendente',motivo=motivo)
    canonical=dict(escopo=escopo,conjunto=conjunto,corte_utc=corte.astimezone(timezone.utc).isoformat(timespec='microseconds'),
        protocolo_pontuacao=PROTOCOLO_PONTUACAO,selecoes=[selecao],ocorrencias_ids=sorted(set(ocorrencias)))
    n=int(contribuicao is not None)
    nm=int(bool(n and contribuicao['escala_mase_na_emissao'] is not None))
    metricas={}
    for nome in ('ultimo_valor','sazonal'):
        p=contribuicao['parcelas'][nome] if n else None
        metricas[nome]=dict(mae=p['erro_absoluto'] if n else None,
            rmse=math.sqrt(p['erro_quadratico']) if n else None,vies=p['erro'] if n else None,
            mase=p['erro_absoluto_escalado'] if nm else None,
            motivo=None if n else motivo,motivo_mase=None if nm else 'escala_zero' if n else motivo)
    ganho=None
    motivo_ganho=motivo
    if n:
        denominador=metricas['sazonal']['mae']
        if denominador==0:motivo_ganho='referencia_mae_zero'
        else:
            ganho=1-metricas['ultimo_valor']['mae']/denominador
            if not math.isfinite(ganho):raise ErroValidacao('falha_numerica','Ganho não finito.')
    return dict(canonical,relatorio_id=_identidade_rotulo('relatorio_',canonical),
        observacao_id=contribuicao['observacao_id'] if n else None,estado=selecao['estado'],motivo=motivo,
        denominadores=dict(n_alvos_planejados=1,n_emissoes_validas=int(emissao_elegivel),
            cobertura_emissao=int(emissao_elegivel),n_referencias_elegiveis=n,cobertura_referencia=n,
            n_pontuado=n,n_pendente=1-n,n_bloqueado=0,n_sem_revisao_posterior=int(motivo=='sem_revisao_posterior'),
            n_mase=nm,n_escala_ausente=n-nm,n_comparacao_sazonal=n),
        metricas=metricas,ganho_relativo_mae=ganho,motivo_ganho=motivo_ganho,
        limite_interpretacao='Um alvo por conjunto; não demonstra estabilidade, significância ou utilidade operacional.')


def estado_rotulos():
    return dict(provisoria=None,principal=None,ultimo=None,sequencia=0,ultimo_processado=None)


def transicao_rotulo(estado,candidato,chave):
    """Transição sem IO, previsão ou métrica; retorno contém evento e novo estado."""
    if chave!=CHAVE_ROTULO:raise ErroValidacao('rotulo_fora_escopo','Chave não suportada.')
    estado=dict(estado)
    event=dict(candidato,chave_rotulo=chave.copy(),sequencia=estado['sequencia']+1,
        observacao_id=None,observacao_anterior_id=estado['ultimo']['observacao_id'] if estado['ultimo'] else None)
    event['processamento_id']=_identidade_rotulo('processamento_',dict(chave_rotulo=chave,coleta_id=candidato['coleta_id']))
    ordem=[candidato['observado_em_fonte'] or candidato['inicio_coleta_utc'],candidato['coleta_id']]
    # Timestamps são normalizados em UTC pelo coordenador antes desta função.
    tardia=estado['ultimo_processado'] is not None and ordem<estado['ultimo_processado']
    codigo=candidato['codigo']
    if tardia:
        event['classificacao']='observacao_historica_tardia'
    elif codigo!='rotulo_elegivel':
        event['classificacao']='aguardando_rotulo' if codigo=='alvo_ausente' else 'ocorrencia'
    elif estado['principal'] and candidato['fase']==2:
        event.update(classificacao='ocorrencia',codigo='fase_regressiva')
    elif (estado['ultimo'] and candidato['fase']==estado['ultimo']['fase']
            and candidato['valor']==estado['ultimo']['valor']):
        event.update(classificacao='reobservacao',observacao_id=estado['ultimo']['observacao_id'])
    else:
        identity=_identidade_rotulo('rotulo_',dict(chave_rotulo=chave,coleta_id=candidato['coleta_id'],
            fase=candidato['fase'],valor=candidato['valor']))
        event['observacao_id']=identity
        entry=dict(observacao_id=identity,fase=candidato['fase'],valor=candidato['valor'],
            coleta_id=candidato['coleta_id'],observado_em_fonte=candidato['observado_em_fonte'])
        if candidato['fase']==3 and estado['principal'] is None:
            estado['principal']=entry;event['classificacao']='referencia_principal'
        elif candidato['fase']==2 and estado['provisoria'] is None:
            estado['provisoria']=entry;event['classificacao']='referencia_provisoria'
        else:
            event['classificacao']='revisao_posterior' if estado['principal'] else 'revisao_provisoria'
            event['valor_anterior']=estado['ultimo']['valor']
            event['delta_anterior']=candidato['valor']-estado['ultimo']['valor']
            event['valor_principal']=estado['principal']['valor'] if estado['principal'] else None
            event['delta_principal']=candidato['valor']-estado['principal']['valor'] if estado['principal'] else None
        estado['ultimo']=entry
    if event['classificacao'] in ('ocorrencia','aguardando_rotulo','observacao_historica_tardia'):
        event['ocorrencia_id']=_identidade_rotulo('ocorrencia_',dict(chave_rotulo=chave,
            coleta_id=candidato['coleta_id'],tipo=event['classificacao']+':'+event['codigo']))
    estado['sequencia']=event['sequencia']
    estado['ultimo_processado']=max(estado['ultimo_processado'] or ordem,ordem)
    event['provisoria_id']=estado['provisoria']['observacao_id'] if estado['provisoria'] else None
    event['principal_id']=estado['principal']['observacao_id'] if estado['principal'] else None
    return event,estado


URL_FONTE_CSV = 'https://www.ispdados.rj.gov.br/Arquivos/BaseMunicipioMensal.csv'
CAMPOS_EVIDENCIA = {'schema_version', 'tipo', 'fonte_url', 'observado_em',
                    'csv_sha256', 'registrado_por', 'descricao'}


def validar_evidencia(evidencia: dict, *, csv_sha256: str, recebido_em: datetime,
                      validacao_csv: dict) -> dict:
    """Consistência de registro manual; não autentica uma coleta HTTP real."""
    contexto = contexto_temporal(recebido_em)
    if not isinstance(evidencia, dict) or set(evidencia)!=CAMPOS_EVIDENCIA:
        raise ErroValidacao('esquema_evidencia_invalido', 'Campos da evidência ausentes ou desconhecidos.')
    if evidencia['schema_version']!='1.0' or evidencia['tipo']!='observacao_manual':
        raise ErroValidacao('tipo_evidencia_invalido', 'Somente evidência manual no esquema 1.0 é suportada.')
    for campo in ('registrado_por', 'descricao'):
        if not isinstance(evidencia[campo],str) or not evidencia[campo].strip():
            raise ErroValidacao('identificacao_evidencia_invalida', f'{campo} é obrigatório.')
    url = evidencia['fonte_url']
    if not isinstance(url,str) or any(ord(c)<=32 or ord(c)==127 for c in url):
        raise ErroValidacao('fonte_evidencia_invalida', 'URL da fonte inválida.')
    try:
        parsed = urlsplit(url)
    except ValueError:
        raise ErroValidacao('fonte_evidencia_invalida', 'URL da fonte inválida.') from None
    if (parsed.scheme!='https' or parsed.netloc.lower()!='www.ispdados.rj.gov.br'
            or parsed.path!='/Arquivos/BaseMunicipioMensal.csv' or parsed.query or parsed.fragment):
        raise ErroValidacao('fonte_evidencia_invalida', 'URL não corresponde à fonte CSV fixada no contrato.')
    hash_declarado = evidencia['csv_sha256']
    if (not isinstance(hash_declarado,str) or not re.fullmatch(r'[0-9a-f]{64}',hash_declarado)
            or hash_declarado!=csv_sha256):
        raise ErroValidacao('hash_evidencia_divergente', 'Evidência não corresponde aos bytes do CSV recebido.')
    try:
        observado = datetime.fromisoformat(evidencia['observado_em'])
    except (ValueError, TypeError):
        raise ErroValidacao('instante_evidencia_invalido', 'observado_em deve ser um instante ISO 8601 com fuso.') from None
    if observado.tzinfo is None or observado.utcoffset() is None:
        raise ErroValidacao('instante_evidencia_sem_fuso', 'observado_em precisa de fuso explícito.')
    observado = observado.astimezone(timezone.utc)
    if observado > recebido_em.astimezone(timezone.utc):
        raise ErroValidacao('observacao_futura', 'Observação declarada posterior à recepção real.')
    competencia_observada = observado.astimezone(ZoneInfo(FUSO_NEGOCIO)).strftime('%Y-%m')
    csv_elegivel = (validacao_csv.get('estado')=='validado'
        and validacao_csv.get('competencia_emissao')==contexto['competencia_emissao']
        and validacao_csv.get('origem_esperada')==contexto['origem_esperada']
        and validacao_csv.get('ultimo_mes_disponivel')==contexto['origem_esperada'])
    janela = competencia_observada==contexto['competencia_emissao']
    codigo = ('csv_nao_elegivel' if not csv_elegivel else
              'observacao_fora_da_janela' if not janela else 'registro_manual_consistente_no_prazo')
    return dict(estado='validada_localmente',codigo=codigo,tipo='observacao_manual',
                fonte_url=URL_FONTE_CSV,observado_em=observado.isoformat(),
                registrado_por=evidencia['registrado_por'],
                competencia_observada=competencia_observada,
                observacao_na_janela=janela,csv_elegivel=csv_elegivel,
                disponibilidade_registrada_no_prazo=janela and csv_elegivel,
                origem_verificada_externamente=False,disponibilidade_prospectiva_comprovada=False)


LIMITE_COLETA_BYTES = 50*1024*1024
LIMITE_COLETA_NS = 60*1_000_000_000
BLOCO_COLETA = 64*1024
TIMEOUT_COLETA = 15.0

CONFIGURACAO_EMISSAO = 'ultimo_valor_h2_congelado_v1'


def chave_emissao(competencia):
    return dict(municipio=MUNICIPIO, indicador=INDICADOR,
        origem_t=deslocar_mes(competencia,-1), mes_alvo=deslocar_mes(competencia,1),
        horizonte=2, configuracao_id=CONFIGURACAO_EMISSAO)


def identificar_emissao(chave):
    if not isinstance(chave,dict) or set(chave)!=set(chave_emissao('2026-10')):
        raise ErroValidacao('chave_invalida','Chave de emissão incompleta ou desconhecida.')
    competencia=deslocar_mes(chave['origem_t'],1)
    if type(chave['horizonte']) is not int or chave!=chave_emissao(competencia):
        raise ErroValidacao('chave_invalida','Chave difere da receita ou do calendário congelado.')
    data=json.dumps(chave,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('utf-8')
    return 'emissao_'+hashlib.sha256(data).hexdigest()


def calcular_emissao(colunas,linhas,competencia):
    """Receita congelada; somente dados recebidos, sem disco, rede ou treino."""
    validacao=validar_csv(colunas,linhas,competencia)
    if validacao['estado']!='validado':
        raise ErroValidacao('origem_indisponivel','A origem esperada ainda não está disponível.')
    serie={f"{int(row['ano']):04d}-{int(row['mes']):02d}":_inteiro(row[INDICADOR],INDICADOR,0)
        for row in linhas if row['fmun_cod'].strip()==MUNICIPIO
        and INICIO_HISTORICO<=f"{int(row['ano']):04d}-{int(row['mes']):02d}"<=validacao['origem_esperada']}
    valores=[serie[mes] for mes in meses_entre(INICIO_HISTORICO,validacao['origem_esperada'])]
    diferencas=[abs(valores[j]-valores[j-12]) for j in range(12,len(valores))]
    escala=sum(diferencas)/len(diferencas)
    referencia=float(serie[deslocar_mes(validacao['origem_esperada'],-10)])
    valor=float(valores[-1])
    if not all(math.isfinite(v) for v in (escala,referencia,valor)):
        raise ErroValidacao('saida_nao_finita','Receita ou escala produziu valor não finito.')
    return dict(contagem_origem=valores[-1],previsao_bruta=valor,
        referencia_sazonal_bruta=referencia,escala_mase_na_emissao=escala if escala else None,
        motivo_escala=None if escala else 'escala_zero',fase_entrada=validacao['fase_ultimo_mes'],
        validacao=validacao)


def validar_resposta_coleta(url, status, headers, tls_verificado):
    """Política fixa de transporte; headers são listas de valores preservados."""
    if url!=URL_FONTE_CSV:
        raise ErroValidacao('url_resposta_divergente','Endereço da resposta difere da fonte fixada.')
    if tls_verificado is not True:
        raise ErroValidacao('tls_nao_verificado','Certificado e hostname não foram verificados.')
    if status!=200:
        raise ErroValidacao('status_http_recusado',f'Status HTTP recusado: {status}.')
    def single(name):
        values=headers.get(name,[])
        if len(values)>1:
            raise ErroValidacao('cabecalho_ambiguo',f'Cabeçalho repetido: {name}.')
        return values[0].strip() if values else None
    encoding=single('content-encoding')
    if encoding and encoding.lower()!='identity':
        raise ErroValidacao('codificacao_nao_suportada','Corpo comprimido não é aceito.')
    content_type=single('content-type')
    if content_type and content_type.split(';',1)[0].strip().lower() not in ('text/csv','text/plain','application/octet-stream'):
        raise ErroValidacao('tipo_conteudo_recusado','Resposta não tem tipo de conteúdo permitido.')
    length=single('content-length')
    if length is None:return None
    if not re.fullmatch(r'[0-9]+',length):
        raise ErroValidacao('tamanho_declarado_invalido','Content-Length inválido ou ambíguo.')
    size=int(length)
    if size>LIMITE_COLETA_BYTES:
        raise ErroValidacao('limite_bytes_excedido','Corpo anunciado excede o limite da coleta.')
    return size


def avaliar_coleta_direta(prova, validacao_csv, contexto):
    """Qualifica fatos internos da coleta; não aceita documento manual como transporte."""
    rede=(prova.get('http_status')==200 and prova.get('url_final')==URL_FONTE_CSV
          and prova.get('tls_verificado') is True and prova.get('corpo_completo') is True
          and prova.get('hash_conferido') is True and not prova.get('erro'))
    csv_ok=(validacao_csv.get('estado')=='validado'
        and validacao_csv.get('competencia_emissao')==contexto['competencia_emissao']
        and validacao_csv.get('origem_esperada')==contexto['origem_esperada']
        and validacao_csv.get('ultimo_mes_disponivel')==contexto['origem_esperada'])
    instantes=[]
    try:
        for name in ('inicio_utc','cabecalhos_recebidos_utc','corpo_concluido_utc','validado_utc','confirmado_utc'):
            value=datetime.fromisoformat(prova.get(name) or '')
            if value.tzinfo is None or value.utcoffset() is None:raise ValueError('Sem fuso.')
            instantes.append(value.astimezone(timezone.utc))
        tempo=(instantes==sorted(instantes)
            and all(v.astimezone(ZoneInfo(FUSO_NEGOCIO)).strftime('%Y-%m')==contexto['competencia_emissao'] for v in instantes)
            and 0<=prova['duracao_ns']<=LIMITE_COLETA_NS)
    except (ValueError,TypeError,KeyError):tempo=False
    criterios=rede and csv_ok and tempo
    real=criterios and prova.get('ambiente')=='real'
    codigo=(prova['erro']['codigo'] if prova.get('erro') else
        'csv_nao_elegivel' if not csv_ok else 'janela_ou_relogio_invalido' if not tempo else
        'criterios_atendidos')
    return dict(estado='coleta_validada' if criterios else
                    'aguardando_dados' if rede and validacao_csv.get('estado')=='aguardando_dados' and tempo else
                    'falha_validacao' if rede and validacao_csv.get('estado')=='falha_validacao' else 'falha_coleta',
        codigo=codigo,criterios_disponibilidade_atendidos=criterios,
        origem_verificada_externamente=bool(rede and prova.get('ambiente')=='real'),
        disponibilidade_prospectiva_comprovada=bool(real),
        emissao_autorizada=False,emissao_realizada=False)
