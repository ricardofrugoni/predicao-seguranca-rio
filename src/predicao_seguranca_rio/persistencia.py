"""Recepção por arquivo, snapshots por hash e registros locais sem previsão."""
from __future__ import annotations
import csv
from contextlib import contextmanager
import ssl
import sys
import time
import tempfile
from urllib.request import Request, build_opener, ProxyHandler, HTTPSHandler, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from http.client import HTTPException
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import uuid

from .previsao import ErroValidacao, contexto_temporal, validar_csv, validar_evidencia, URL_FONTE_CSV, validar_resposta_coleta, avaliar_coleta_direta, LIMITE_COLETA_BYTES, LIMITE_COLETA_NS, BLOCO_COLETA, TIMEOUT_COLETA
from .previsao import chave_emissao, identificar_emissao, calcular_emissao
from .previsao import CHAVE_ROTULO, validar_rotulo, estado_rotulos, transicao_rotulo, deslocar_mes
from .previsao import (PROTOCOLO_PONTUACAO, CONJUNTOS_PONTUACAO, escopo_pontuacao,
    validar_entradas_pontuacao, calcular_contribuicao, construir_relatorio_pontuacao)

NOME_CSV = 'BaseMunicipioMensal.csv'


class ErroIntegridade(RuntimeError):
    """A cópia ou o armazenamento não corresponde ao hash esperado."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _caminho_portavel(nome: str) -> str:
    """Forma canônica ('/') de um caminho relativo registrado em qualquer sistema.

    Registros gravados no Windows usam '\\'. Os bytes dos registros não mudam:
    só a leitura passa a entender as duas formas. Unidade ou raiz são recusadas.
    """
    if not isinstance(nome, str):
        raise ErroIntegridade('Referência inválida.')
    if '\\' not in nome:
        return nome
    janela = PureWindowsPath(nome)
    if janela.drive or janela.root:
        raise ErroIntegridade('Referência absoluta não permitida.')
    return janela.as_posix()


def _referencias_portaveis(referencias: dict) -> dict:
    saida = {}
    for nome, valor in referencias.items():
        chave = _caminho_portavel(nome)
        if chave in saida:
            raise ErroIntegridade('Referências duplicadas após normalizar o caminho.')
        saida[chave] = valor
    return saida


def _interno(path: Path, raiz: Path) -> Path:
    if not path.resolve().is_relative_to(raiz):
        raise ErroIntegridade('Caminho de armazenamento sai da raiz escolhida.')
    return path


def _salvar_json(path: Path, data: dict) -> None:
    with path.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def _copiar(source: Path, destination: Path) -> str:
    before = source.stat()
    digest = hashlib.sha256()
    with source.open('rb') as entrada, destination.open('xb') as saida:
        for chunk in iter(lambda: entrada.read(1024*1024), b''):
            digest.update(chunk)
            saida.write(chunk)
    after = source.stat()
    value = digest.hexdigest()
    if (before.st_size, before.st_mtime_ns)!=(after.st_size, after.st_mtime_ns) or sha256(source)!=value:
        raise ErroIntegridade('O arquivo recebido mudou durante a cópia; candidato não confirmado.')
    if sha256(destination)!=value:
        raise ErroIntegridade('Cópia não corresponde ao conteúdo recebido.')
    return value


def ler_csv(path: Path) -> tuple[list[str], list[dict]]:
    try:
        with path.open(encoding='latin-1', newline='') as stream:
            reader = csv.DictReader(stream, delimiter=';', strict=True)
            return list(reader.fieldnames or []), list(reader)
    except csv.Error as exc:
        raise ErroValidacao('estrutura_invalida', f'CSV malformado: {exc}') from exc



def _ler_evidencia(path: Path) -> dict:
    def pares_sem_duplicacao(pares):
        result = {}
        for chave, value in pares:
            if chave in result:
                raise ErroValidacao('json_evidencia_duplicado', 'Chave duplicada na evidência JSON.')
            result[chave] = value
        return result
    def constante_invalida(value):
        raise ErroValidacao('json_evidencia_invalido', 'NaN/Infinity não são aceitos na evidência.')
    try:
        with path.open(encoding='utf-8-sig') as stream:
            return json.load(stream, object_pairs_hook=pares_sem_duplicacao,
                             parse_constant=constante_invalida)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ErroValidacao('json_evidencia_invalido', 'Evidência deve ser JSON UTF-8 válido.') from exc


def _registrar_evidencia(arquivo: Path | None, stage: Path, *, csv_sha256: str,
                         recebido_em: datetime, validacao_csv: dict) -> tuple[dict, str | None]:
    digest = None
    result = dict(estado='ausente', codigo='evidencia_nao_fornecida',
        disponibilidade_registrada_no_prazo=False,origem_verificada_externamente=False,
        disponibilidade_prospectiva_comprovada=False)
    if arquivo is None:
        return result, digest
    try:
        source = Path(arquivo).resolve()
        if not source.is_file():
            raise ErroValidacao('arquivo_evidencia_ausente', 'Arquivo de evidência ausente ou não regular.')
        digest = _copiar(source, stage/'evidencia.json')
        data = _ler_evidencia(stage/'evidencia.json')
        result = validar_evidencia(data,csv_sha256=csv_sha256,
                                  recebido_em=recebido_em,validacao_csv=validacao_csv)
    except ErroValidacao as exc:
        result = dict(estado='rejeitada',codigo=exc.codigo,mensagem=str(exc),
            disponibilidade_registrada_no_prazo=False,origem_verificada_externamente=False,
            disponibilidade_prospectiva_comprovada=False)
    # Falha de cópia/I/O não é um JSON inválido: propaga e não confirma o parcial.
    return result, digest


@contextmanager
def _sessao(dados: Path, instant: str, prefixo='recepcao_'):
    raiz=Path(dados).resolve()
    run_id=prefixo+uuid.uuid4().hex
    local=_interno(raiz/'local',raiz)
    snapshots=_interno(raiz/'raw/snapshots',raiz)
    local.mkdir(parents=True,exist_ok=True);snapshots.mkdir(parents=True,exist_ok=True)
    lock=_interno(local/'recepcao.lock',raiz)
    owned=False
    try:
        with lock.open('x',encoding='utf-8') as stream:
            owned=True
            json.dump(dict(run_id=run_id,pid=os.getpid(),recebido_em=instant),stream)
        for name in ('.pendentes','execucoes'):
            _interno(local/name,raiz).mkdir(exist_ok=True)
        stage=_interno(local/'.pendentes'/run_id,raiz);stage.mkdir()
        yield raiz,run_id,stage
    finally:
        if owned:lock.unlink()


def _preservar_snapshot(source,stage,raiz,run_id,esperado=None):
    entrada=stage/'entrada.csv'
    digest=_copiar(source,entrada)
    if esperado is not None and digest!=esperado:
        raise ErroIntegridade('Corpo recebido difere do candidato preservado.')
    destino=_interno(raiz/'raw/snapshots'/digest,raiz)
    snapshot=_interno(destino/NOME_CSV,raiz)
    reutilizado=destino.exists()
    if reutilizado:
        if not snapshot.is_file() or sha256(snapshot)!=digest:
            raise ErroIntegridade('Snapshot existente ausente/corrompido; não será sobrescrito.')
        entrada.unlink()
    else:
        candidato=_interno(raiz/'raw/snapshots'/('.'+run_id),raiz);candidato.mkdir()
        entrada.rename(candidato/NOME_CSV)
        candidato.rename(destino)
    return snapshot,digest,reutilizado


def _validar_snapshot(snapshot,digest,contexto):
    if sha256(snapshot)!=digest:raise ErroIntegridade('Snapshot mudou antes da validação.')
    try:
        colunas,linhas=ler_csv(snapshot)
        result=validar_csv(colunas,linhas,contexto['competencia_emissao'])
    except ErroValidacao as exc:
        result=dict(estado='falha_validacao',codigo=exc.codigo,mensagem=str(exc))
    if sha256(snapshot)!=digest:raise ErroIntegridade('Snapshot mudou durante a validação.')
    return result


def _manifesto(stage,run_id,instant,snapshot,raiz,arquivos,schema='1.1',**extra):
    return dict(schema_version=schema,run_id=run_id,estado='recepcao_confirmada',
        recebido_em=instant,snapshot_sha256=sha256(snapshot) if snapshot else None,
        snapshot_caminho=snapshot.relative_to(raiz).as_posix() if snapshot else None,
        snapshot_bytes=snapshot.stat().st_size if snapshot else None,
        codigo_sha256={name:sha256(Path(__file__).with_name(name)) for name in ('previsao.py','persistencia.py','__main__.py')},
        arquivos_sha256=arquivos,**extra)


def _confirmar(stage,raiz,run_id,manifest,snapshot=None,antes_publicar=None):
    _salvar_json(stage/'manifesto.json',manifest)
    saved=json.loads((stage/'manifesto.json').read_text(encoding='utf-8'))
    if any(sha256(stage/name)!=digest for name,digest in saved['arquivos_sha256'].items()):
        raise ErroIntegridade('Arquivos da execução não conferem com o manifesto.')
    if snapshot and sha256(snapshot)!=saved['snapshot_sha256']:
        raise ErroIntegridade('Snapshot mudou antes da confirmação.')
    if antes_publicar:antes_publicar()
    final=_interno(raiz/'local/execucoes'/run_id,raiz)
    if final.exists():raise FileExistsError('Execução existente não será sobrescrita.')
    stage.rename(final)
    return final


def receber_csv(arquivo: Path, dados: Path, *, recebido_em: datetime, origem_declarada: str | None = None, evidencia: Path | None = None) -> dict:
    """Preserva bytes e registra validação. Não autoriza nem calcula previsão.

    O instante é fornecido pelo coordenador (relógio real na CLI, fixture nos testes).
    Metadados de publicação não são inferidos do horário da cópia.
    """
    source, raiz = Path(arquivo).resolve(), Path(dados).resolve()
    if not source.is_file():
        raise FileNotFoundError(f'CSV de entrada não encontrado: {source}')
    contexto = contexto_temporal(recebido_em)
    instant = recebido_em.astimezone(timezone.utc).isoformat()
    with _sessao(raiz,instant) as (raiz,run_id,stage):
        snapshot,digest,reutilizado=_preservar_snapshot(source,stage,raiz,run_id)
        validacao=_validar_snapshot(snapshot,digest,contexto)
        evidencia_validacao, evidencia_hash = _registrar_evidencia(
            evidencia,stage,csv_sha256=digest,recebido_em=recebido_em,validacao_csv=validacao)
        evento = dict(tipo='recepcao_csv', run_id=run_id, recebido_em=instant,
            origem_declarada=origem_declarada,
            fonte_observada_em=evidencia_validacao.get('observado_em'), evidencia_coleta_id=evidencia_hash,
            evidencia_validacao=evidencia_validacao,
            evidencia_arquivo='evidencia.json' if evidencia_hash else None,
            disponibilidade_registrada_no_prazo=evidencia_validacao['disponibilidade_registrada_no_prazo'],
            origem_verificada_externamente=False,
            disponibilidade_prospectiva_comprovada=False, **contexto,
            snapshot_sha256=digest, snapshot_caminho=snapshot.relative_to(raiz).as_posix(),
            tamanho_bytes=snapshot.stat().st_size, codificacao='latin-1', separador=';',
            snapshot_reutilizado=reutilizado, validacao=validacao,
            emissao_realizada=False, emissao_autorizada=False)
        _salvar_json(stage/'eventos.json',dict(schema_version='1.1',run_id=run_id,eventos=[evento]))
        manifest=_manifesto(stage,run_id,instant,snapshot,raiz,
            {'eventos.json':sha256(stage/'eventos.json'),
             **({'evidencia.json':evidencia_hash} if evidencia_hash else {})})
        final=_confirmar(stage,raiz,run_id,manifest,snapshot)
        return dict(run_id=run_id, estado=validacao['estado'], validacao=validacao,
            snapshot_sha256=digest, snapshot_reutilizado=reutilizado,
            snapshot_caminho=str(snapshot),execucao_caminho=str(final),
            emissao_realizada=False,emissao_autorizada=False,disponibilidade_prospectiva_comprovada=False,
            disponibilidade_registrada_no_prazo=evidencia_validacao['disponibilidade_registrada_no_prazo'],
            origem_verificada_externamente=False,evidencia_validacao=evidencia_validacao)


CAMPOS_HTTP = ('date','last-modified','etag','content-type','content-length',
              'content-encoding','cache-control','age','via','location','retry-after')
CABECALHOS_GET = {'User-Agent':'predicao-seguranca-rio/0.1.0',
    'Accept':'text/csv, text/plain, application/octet-stream',
    'Accept-Encoding':'identity','Cache-Control':'no-cache'}


class _BloquearRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _abrir_https(*, timeout):
    """Único limite de rede. Nunca é chamado pelos testes com transporte injetado."""
    context=ssl.create_default_context()
    if not context.check_hostname or context.verify_mode!=ssl.CERT_REQUIRED:
        raise ErroValidacao('tls_nao_verificado','Contexto TLS não verifica certificado/hostname.')
    opener=build_opener(ProxyHandler({}),HTTPSHandler(context=context),_BloquearRedirect())
    request=Request(URL_FONTE_CSV,headers=CABECALHOS_GET,method='GET')
    try:
        response=opener.open(request,timeout=timeout)
    except HTTPError as exc:
        response=exc  # Registrar status/headers recusados sem seguir Location ou ler o corpo.
    response._tls_verificado=True
    return response


class _RelogioColeta:
    def __init__(self,relogio,monotono,prova):
        self.relogio,self.monotono,self.prova=relogio,monotono,prova
        self.anterior=relogio()
        contexto_temporal(self.anterior)
        self.anterior=self.anterior.astimezone(timezone.utc)
        self.inicio_ns=self.ultimo_ns=monotono()
        prova['inicio_utc']=self.anterior.isoformat()
        prova['duracao_ns']=0

    def marcar(self,nome):
        current=self.relogio()
        contexto_temporal(current)
        current=current.astimezone(timezone.utc)
        ns=self.monotono()
        self.prova[nome]=current.isoformat()
        self.prova['duracao_ns']=ns-self.inicio_ns
        if current<self.anterior or ns<self.ultimo_ns:
            raise ErroValidacao('relogio_regrediu','Relógio regrediu durante a coleta.')
        self.anterior,self.ultimo_ns=current,ns
        if ns-self.inicio_ns>LIMITE_COLETA_NS:
            raise ErroValidacao('orcamento_excedido','Tentativa ultrapassou o orçamento lógico de 60 s.')
        return current

    def restante(self):
        self.marcar('ultimo_controle_utc')
        seconds=(LIMITE_COLETA_NS-self.prova['duracao_ns'])/1e9
        if seconds<=0:raise ErroValidacao('orcamento_excedido','Sem tempo restante para I/O.')
        return min(TIMEOUT_COLETA,seconds)


def _baixar_candidato(stage,prova,clock,transporte):
    try:
        response=transporte(timeout=clock.restante())
    except (OSError,URLError,HTTPException) as exc:
        raise ErroValidacao('erro_transporte',f'Falha de conexão/TLS: {exc}') from exc
    try:
        prova['http_status']=getattr(response,'status',None)
        prova['url_final']=response.geturl()
        prova['tls_verificado']=getattr(response,'_tls_verificado',False) is True
        prova['cabecalhos_resposta']={name:list(response.headers.get_all(name) or []) for name in CAMPOS_HTTP}
        clock.marcar('cabecalhos_recebidos_utc')
        expected=validar_resposta_coleta(prova['url_final'],prova['http_status'],
            prova['cabecalhos_resposta'],prova['tls_verificado'])
        prova['bytes_declarados']=expected
        digest=hashlib.sha256()
        candidate=stage/'resposta.parcial'
        with candidate.open('xb') as stream:
            while True:
                clock.restante()
                try:chunk=response.read(BLOCO_COLETA)
                except (OSError,HTTPException) as exc:
                    raise ErroValidacao('leitura_interrompida',f'Transferência interrompida: {exc}') from exc
                clock.marcar('ultimo_controle_utc')
                if not isinstance(chunk,bytes) or len(chunk)>BLOCO_COLETA:
                    raise ErroValidacao('bloco_invalido','Transporte devolveu bloco inválido.')
                if not chunk:break
                prova['bytes_recebidos']+=len(chunk)
                if prova['bytes_recebidos']>LIMITE_COLETA_BYTES:
                    raise ErroValidacao('limite_bytes_excedido','Corpo excede 50 MiB.')
                stream.write(chunk);digest.update(chunk)
        if not prova['bytes_recebidos']:
            raise ErroValidacao('corpo_vazio','Resposta sem corpo.')
        if expected is not None and expected!=prova['bytes_recebidos']:
            raise ErroValidacao('tamanho_divergente','Content-Length difere dos bytes recebidos.')
        prova['corpo_sha256']=digest.hexdigest()
        if sha256(candidate)!=prova['corpo_sha256']:
            raise ErroIntegridade('Corpo salvo difere do hash do fluxo recebido.')
        prova['corpo_completo']=True
        prova['hash_conferido']=True
        clock.marcar('corpo_concluido_utc')
        return candidate
    finally:
        response.close()


def _isolar_parcial(stage,raiz,run_id,prova):
    candidate=stage/'resposta.parcial'
    if candidate.exists():
        diagnostic=_interno(raiz/'local/.pendentes'/(run_id+'_corpo'),raiz)
        diagnostic.mkdir()
        target=diagnostic/'resposta.parcial'
        candidate.rename(target)
        prova['diagnostico_parcial']=dict(caminho=target.relative_to(raiz).as_posix(),
            bytes=target.stat().st_size,sha256=sha256(target))


def coletar_csv_fonte(dados: Path, *, _transporte=None, relogio=None, monotono=None):
    """Uma coleta explícita; injeção de transporte/relógio marca ambiente sintético.

    Não recebe URL/instante de origem por CLI e não aceita prova externa de coleta.
    Nenhuma emissão ou avaliação preditiva é realizada.
    """
    simulado=any(value is not None for value in (_transporte,relogio,monotono))
    transporte=_transporte or _abrir_https
    relogio=relogio or (lambda:datetime.now(timezone.utc))
    monotono=monotono or time.monotonic_ns
    prova=dict(schema_version='1.0',tipo='coleta_https_direta',
        politica_coleta_id='coleta_direta_fonte_v1',ambiente='sintetico' if simulado else 'real',
        fonte_url=URL_FONTE_CSV,url_final=None,metodo='GET',cabecalhos_enviados=CABECALHOS_GET.copy(),
        proxy_permitido=False,redirecionamento_permitido=False,
        http_status=None,tls_verificado=False,cabecalhos_resposta={},
        corpo_completo=False,hash_conferido=False,bytes_recebidos=0,corpo_sha256=None,
        cabecalhos_recebidos_utc=None,corpo_concluido_utc=None,validado_utc=None,confirmado_utc=None,
        erro=None,emissao_realizada=False,emissao_autorizada=False)
    clock=_RelogioColeta(relogio,monotono,prova)
    inicio=clock.anterior
    contexto=contexto_temporal(inicio)
    instant=inicio.isoformat()
    with _sessao(dados,instant,'coleta_') as (raiz,run_id,stage):
        prova.update(coleta_id=run_id,run_id=run_id,**contexto)
        snapshot=None;digest=None;reutilizado=False
        validacao=dict(estado='nao_validado')
        try:
            candidate=_baixar_candidato(stage,prova,clock,transporte)
            snapshot,digest,reutilizado=_preservar_snapshot(candidate,stage,raiz,run_id,esperado=prova['corpo_sha256'])
            candidate.unlink()  # Cópia temporária própria; snapshot preservado.
            validacao=_validar_snapshot(snapshot,digest,contexto)
            clock.marcar('validado_utc')
            clock.marcar('confirmado_utc')
        except ErroValidacao as exc:
            prova['erro']=dict(codigo=exc.codigo,mensagem=str(exc))
        _isolar_parcial(stage,raiz,run_id,prova)
        prova['validacao_csv']=validacao
        for tentativa_commit in range(2):
            result=avaliar_coleta_direta(prova,validacao,contexto)
            prova['resultado']=result
            _salvar_json(stage/'coleta.json',prova)
            event=dict(tipo='coleta_https_direta',run_id=run_id,ambiente=prova['ambiente'],
                recebido_em=instant,fonte_observada_em=prova['corpo_concluido_utc'],
                evidencia_coleta_id=sha256(stage/'coleta.json'),evidencia_arquivo='coleta.json',
                snapshot_sha256=digest,snapshot_reutilizado=reutilizado,validacao=validacao,
                **contexto,**result)
            _salvar_json(stage/'eventos.json',dict(schema_version='1.2',run_id=run_id,eventos=[event]))
            manifest=_manifesto(stage,run_id,instant,snapshot,raiz,
                {'eventos.json':sha256(stage/'eventos.json'),'coleta.json':sha256(stage/'coleta.json')},
                schema='1.2',coleta_id=run_id,ambiente=prova['ambiente'],python=sys.version)
            def conferir_commit():
                now=clock.marcar('controle_publicacao_utc')
                if contexto_temporal(now)['competencia_emissao']!=contexto['competencia_emissao']:
                    raise ErroValidacao('janela_expirada_na_confirmacao','Confirmação fora da competência inicial.')
            try:
                final=_confirmar(stage,raiz,run_id,manifest,snapshot,
                    antes_publicar=conferir_commit if not prova['erro'] else None)
                break
            except ErroValidacao as exc:
                # Somente candidatos desta sessão, ainda não publicados, são reescritos.
                prova['erro']=dict(codigo=exc.codigo,mensagem=str(exc))
                prova['confirmado_utc']=prova.get('controle_publicacao_utc',prova['confirmado_utc'])
                for name in ('coleta.json','eventos.json','manifesto.json'):
                    _interno(stage/name,raiz).unlink()
                if tentativa_commit:raise
        return dict(run_id=run_id,coleta_id=run_id,ambiente=prova['ambiente'],
            execucao_caminho=str(final),snapshot_caminho=str(snapshot) if snapshot else None,
            snapshot_sha256=digest,snapshot_reutilizado=reutilizado,
            fonte_observada_em=prova['corpo_concluido_utc'],validacao=validacao,**result)


def _json_registro(path):
    try:
        value=_ler_evidencia(path)
        if not isinstance(value,dict):raise ValueError('Registro não é objeto.')
        return value
    except (OSError,ValueError,TypeError) as exc:
        raise ErroIntegridade(f'Registro ausente ou inválido: {path}') from exc


def _referencias_conferidas(raiz,referencias):
    if not isinstance(referencias,dict):raise ErroIntegridade('Referências inválidas.')
    for name,digest in referencias.items():
        relativo=_caminho_portavel(name)
        if Path(relativo).is_absolute():raise ErroIntegridade('Referência absoluta não permitida.')
        path=_interno(raiz/relativo,raiz)
        if not path.is_file() or sha256(path)!=digest:
            raise ErroIntegridade(f'Referência ausente ou corrompida: {name}')


def _ler_execucao(folder,raiz):
    folder=_interno(folder,raiz)
    manifest=_json_registro(_interno(folder/'manifesto.json',raiz))
    schema=manifest.get('schema_version')
    if schema not in ('1.1','1.2','1.3','1.4','1.5') or manifest.get('run_id')!=folder.name:
        raise ErroIntegridade('Versão/identidade de execução não suportada.')
    files=manifest.get('arquivos_sha256')
    if not isinstance(files,dict) or 'eventos.json' not in files:
        raise ErroIntegridade('Manifesto sem eventos verificáveis.')
    for name in files:
        if Path(name).name!=name:raise ErroIntegridade('Nome de artefato inválido.')
    _referencias_conferidas(raiz,{(folder/name).relative_to(raiz).as_posix():value for name,value in files.items()})
    events=_json_registro(folder/'eventos.json')
    if (events.get('schema_version')!=schema or events.get('run_id')!=folder.name
            or not isinstance(events.get('eventos'),list) or not events['eventos']):
        raise ErroIntegridade('Eventos incompatíveis com o manifesto.')
    if manifest.get('snapshot_caminho'):
        _referencias_conferidas(raiz,{manifest['snapshot_caminho']:manifest.get('snapshot_sha256')})
    _referencias_conferidas(raiz,manifest.get('referencias_sha256',{}))
    if schema in ('1.3','1.4','1.5'):
        if (folder/'invalidacao.json').exists():
            raise ErroIntegridade('Publicação invalidada; chave permanece ocupada para inspeção.')
        confirmation=_json_registro(_interno(folder/'confirmacao.json',raiz))
        if (confirmation.get('schema_version')!='1.0' or confirmation.get('run_id')!=folder.name
                or confirmation.get('manifesto_sha256')!=sha256(folder/'manifesto.json')
                or confirmation.get('estado') not in ('confirmada','invalidada')):
            raise ErroIntegridade('Confirmação ausente ou incompatível.')
        try:
            when=datetime.fromisoformat(confirmation['verificado_utc'])
            current=contexto_temporal(when)
            for event in events['eventos']:
                if event['tipo']=='emissao_t2':
                    inicio=datetime.fromisoformat(event['inicio_utc'])
                    antes=datetime.fromisoformat(event['emissao_confirmada_em'])
                    if not inicio<=antes<=when:raise ValueError('Ordem temporal inválida.')
                    if (confirmation['estado']=='confirmada'
                            and current['competencia_emissao']!=event['competencia_emissao']):
                        raise ValueError('Confirmação fora do prazo.')
        except (KeyError,TypeError,ValueError) as exc:
            raise ErroIntegridade('Confirmação temporal inválida.') from exc
        manifest['_confirmacao']=confirmation
    if schema=='1.4':
        if (manifest['_confirmacao']['estado']!='confirmada'
                or events['eventos'][0].get('tipo')!='lote_rotulos'
                or any(e.get('tipo')!='observacao_rotulo' for e in events['eventos'][1:])):
            raise ErroIntegridade('Lote de rótulos não confirmado ou tipo desconhecido.')
        header=events['eventos'][0]
        if (_utc_registro(header.get('inicio_utc'))>when
                or _utc_registro(header.get('corte'))>_utc_registro(header.get('inicio_utc'))):
            raise ErroIntegridade('Corte ou confirmação do lote incoerente.')
    if schema=='1.5':
        header=events['eventos'][0]
        if (manifest['_confirmacao']['estado']!='confirmada'
                or manifest.get('protocolo')!=PROTOCOLO_PONTUACAO
                or header.get('tipo')!='tentativa_pontuacao'
                or header.get('protocolo')!=PROTOCOLO_PONTUACAO
                or header.get('ambiente')!=manifest.get('ambiente')
                or _utc_registro(header.get('inicio_utc'))>when
                or _utc_registro(header.get('corte_utc'))>_utc_registro(header.get('inicio_utc'))):
            raise ErroIntegridade('Pontuação não confirmada ou temporalidade incompatível.')
        for event in events['eventos']:
            if (event.get('tipo') not in ('tentativa_pontuacao','contribuicao_pontuacao',
                    'reutilizacao_contribuicao','relatorio_pontuacao','reutilizacao_relatorio')
                    or event.get('ambiente')!=manifest['ambiente'] or event.get('run_id')!=folder.name):
                raise ErroIntegridade('Evento de pontuação desconhecido ou incompatível.')
    # Bytes já conferidos acima; a partir daqui os vínculos usam a forma canônica.
    if manifest.get('snapshot_caminho'):
        manifest['snapshot_caminho']=_caminho_portavel(manifest['snapshot_caminho'])
    if isinstance(manifest.get('referencias_sha256'),dict):
        manifest['referencias_sha256']=_referencias_portaveis(manifest['referencias_sha256'])
    return manifest,events['eventos']


def _coleta_integra(raiz,coleta_id,agora,ambiente):
    if not isinstance(coleta_id,str) or not coleta_id.startswith('coleta_') or not coleta_id[7:].isalnum():
        raise ErroValidacao('coleta_id_invalida','Informe a identidade de uma coleta concluída.')
    folder=_interno(raiz/'local/execucoes'/coleta_id,raiz)
    manifest,events=_ler_execucao(folder,raiz)
    proof=_json_registro(_interno(folder/'coleta.json',raiz))
    snapshot=_interno(raiz/(manifest.get('snapshot_caminho') or 'ausente'),raiz)
    if (manifest['schema_version']!='1.2' or len(events)!=1
            or proof.get('schema_version')!='1.0' or proof.get('tipo')!='coleta_https_direta'
            or proof.get('metodo')!='GET' or proof.get('fonte_url')!=URL_FONTE_CSV
            or proof.get('coleta_id')!=coleta_id or proof.get('run_id')!=coleta_id
            or proof.get('ambiente')!=ambiente or manifest.get('ambiente')!=ambiente
            or events[0].get('tipo')!='coleta_https_direta'
            or events[0].get('evidencia_coleta_id')!=sha256(folder/'coleta.json')
            or manifest['arquivos_sha256'].get('coleta.json')!=sha256(folder/'coleta.json')):
        raise ErroValidacao('coleta_nao_elegivel','Tipo, ambiente ou vínculo da coleta não é elegível.')
    if (not snapshot.is_file() or proof.get('corpo_sha256')!=manifest.get('snapshot_sha256')
            or sha256(snapshot)!=proof['corpo_sha256']
            or snapshot.stat().st_size!=proof.get('bytes_recebidos')
            or snapshot.stat().st_size!=manifest.get('snapshot_bytes')):
        raise ErroIntegridade('Snapshot não corresponde ao corpo da coleta.')
    validar_resposta_coleta(proof.get('url_final'),proof.get('http_status'),
                            proof.get('cabecalhos_resposta',{}),proof.get('tls_verificado'))
    declared=proof.get('bytes_declarados')
    if declared is not None and declared!=snapshot.stat().st_size:
        raise ErroIntegridade('Tamanho da coleta divergente.')
    if (proof.get('corpo_completo') is not True or proof.get('hash_conferido') is not True
            or proof.get('erro') or snapshot.stat().st_size>LIMITE_COLETA_BYTES):
        raise ErroValidacao('transporte_nao_integro','Corpo ou transporte não íntegro.')
    try:
        times=[datetime.fromisoformat(proof[name]) for name in
               ('inicio_utc','cabecalhos_recebidos_utc','corpo_concluido_utc','validado_utc','confirmado_utc')]
        for instant in times:contexto_temporal(instant)
        if (times!=sorted(times) or any(instant>agora for instant in times)
                or not 0<=proof['duracao_ns']<=LIMITE_COLETA_NS):
            raise ValueError('Tempos incoerentes.')
    except (KeyError,ValueError,TypeError) as exc:
        raise ErroValidacao('relogio_coleta_invalido','Tempos de coleta inválidos.') from exc
    refs={(folder/name).relative_to(raiz).as_posix():sha256(folder/name)
          for name in ('manifesto.json','eventos.json','coleta.json')}
    refs[snapshot.relative_to(raiz).as_posix()]=proof['corpo_sha256']
    return snapshot,proof,refs


def _validar_coleta_emissao(raiz,coleta_id,agora,ambiente):
    snapshot,proof,refs=_coleta_integra(raiz,coleta_id,agora,ambiente)
    contexto=contexto_temporal(agora)
    validation=_validar_snapshot(snapshot,proof['corpo_sha256'],contexto)
    assessed=avaliar_coleta_direta(proof,validation,contexto)
    if (not assessed['criterios_disponibilidade_atendidos']
            or proof.get('validacao_csv')!=validation
            or not proof.get('resultado',{}).get('criterios_disponibilidade_atendidos')
            or any(datetime.fromisoformat(proof[field])>agora for field in
                   ('inicio_utc','cabecalhos_recebidos_utc','corpo_concluido_utc','validado_utc','confirmado_utc'))):
        raise ErroValidacao('coleta_fora_do_protocolo','Conteúdo, disponibilidade ou relógio não elegíveis.')
    return snapshot,proof,refs


def _catalogo_emissoes(raiz,ambiente):
    found={};revisoes=[]
    directory=_interno(raiz/'local/execucoes',raiz)
    if not directory.exists():return found,revisoes
    for folder in sorted(directory.iterdir()):
        if not folder.is_dir():raise ErroIntegridade('Artefato inesperado no catálogo.')
        manifest,events=_ler_execucao(folder,raiz)
        if manifest['schema_version']!='1.3':continue
        for event in events:
            if not isinstance(event,dict) or event.get('tipo') not in ('emissao_t2','tentativa_emissao','entrada_divergente_da_emissao'):
                raise ErroIntegridade('Tipo de evento não suportado.')
            if event.get('ambiente')!=ambiente:
                raise ErroIntegridade('Catálogo mistura ambientes de emissão.')
            if event['tipo']=='entrada_divergente_da_emissao':
                revisoes.append(event)
            if event['tipo']!='emissao_t2':continue
            try:identity=identificar_emissao(event['chave'])
            except (ValueError,KeyError,TypeError) as exc:raise ErroIntegridade('Chave de emissão inválida.') from exc
            if identity!=event.get('emissao_id') or identity in found:
                raise ErroIntegridade('Identidade divergente ou emissão duplicada.')
            if manifest['_confirmacao']['estado']!='confirmada':
                raise ErroIntegridade('Emissão invalidada; chave não pode ser reutilizada.')
            inicio=datetime.fromisoformat(event['inicio_utc'])
            snapshot,proof,refs=_validar_coleta_emissao(raiz,event['coleta_run_id'],inicio,ambiente)
            if (any(manifest.get('referencias_sha256',{}).get(k)!=v for k,v in refs.items())
                    or event.get('snapshot_entrada_sha256')!=proof['corpo_sha256']
                    or event.get('evidencia_coleta_id')!=sha256(raiz/'local/execucoes'/event['coleta_run_id']/'coleta.json')
                    or event.get('chave')!=chave_emissao(proof['competencia_emissao'])):
                raise ErroIntegridade('Emissão não está ligada à coleta original.')
            found[identity]=(event,folder)
    states={identity:dict(pares=set(),ultimo=event['snapshot_entrada_sha256'],ordem=0,
                         observado=event['fonte_observada_em'])
            for identity,(event,_) in found.items()}
    for event in sorted(revisoes,key=lambda e:e.get('ordem_revisao',0)):
        state=states.get(event.get('emissao_id'))
        if state is None or event.get('ordem_revisao')!=state['ordem']+1:
            raise ErroIntegridade('Sequência de revisões inválida.')
        pair=(event['emissao_id'],event['coleta_run_id'])
        if pair in state['pares']:raise ErroIntegridade('Revisão duplicada.')
        state['pares'].add(pair)
        state.update(ultimo=event['snapshot_novo_sha256'],ordem=event['ordem_revisao'],
                     observado=event['fonte_observada_em'])
    return found,states


def _ambiente_emissao(dados,relogio,raiz_sintetica):
    raiz=Path(dados).resolve()
    if relogio is None:
        if raiz_sintetica is not None:raise ErroValidacao('simulacao_invalida','Simulação exige relógio injetado.')
        return raiz,'real',lambda:datetime.now(timezone.utc)
    if (raiz_sintetica is None or Path(raiz_sintetica).resolve()!=raiz
            or not raiz.is_relative_to(Path(tempfile.gettempdir()).resolve())
            or raiz==Path(tempfile.gettempdir()).resolve()):
        raise ErroValidacao('simulacao_nao_isolada','Simulação exige raiz temporária explícita e isolada.')
    return raiz,'sintetico',relogio


def _instante_emissao(relogio,anterior=None,competencia=None):
    now=relogio()
    contexto=contexto_temporal(now)
    now=now.astimezone(timezone.utc)
    if anterior is not None and now<anterior:
        raise ErroValidacao('relogio_regrediu','Relógio regrediu na emissão.')
    if competencia and contexto['competencia_emissao']!=competencia:
        raise ErroValidacao('prazo_emissao_expirado','Confirmação fora da competência planejada.')
    return now


def _publicar_registro_emissao(stage,raiz,run_id,inicio,eventos,refs,snapshot,relogio,competencia=None,
                              schema='1.3',protocolo='emissao_idempotente_t2_v1'):
    """Confirmação posterior exclusiva distingue diretório publicado de emissão confirmada."""
    _salvar_json(stage/'eventos.json',dict(schema_version=schema,run_id=run_id,eventos=eventos))
    manifest=_manifesto(stage,run_id,inicio.isoformat(),snapshot,raiz,
        {'eventos.json':sha256(stage/'eventos.json')},schema=schema,referencias_sha256=refs,
        ambiente=eventos[0]['ambiente'],protocolo=protocolo)
    manifest['estado']='registro_publicado'
    def guard():
        _referencias_conferidas(raiz,refs)
        _instante_emissao(relogio,inicio,competencia)
    final=_confirmar(stage,raiz,run_id,manifest,snapshot,antes_publicar=guard)
    now=_instante_emissao(relogio,inicio)
    state='confirmada' if not competencia or contexto_temporal(now)['competencia_emissao']==competencia else 'invalidada'
    _salvar_json(final/'confirmacao.json',dict(schema_version='1.0',run_id=run_id,
        manifesto_sha256=sha256(final/'manifesto.json'),verificado_utc=now.isoformat(),estado=state))
    if state!='confirmada':raise ErroIntegridade('Publicação tardia preservada e invalidada; não houve emissão válida.')
    try:
        _instante_emissao(relogio,now,competencia)
    except ErroValidacao as exc:
        _salvar_json(final/'invalidacao.json',dict(schema_version='1.0',run_id=run_id,
            confirmacao_sha256=sha256(final/'confirmacao.json'),motivo=str(exc),emissao_realizada=False))
        raise
    _ler_execucao(final,raiz)
    return final


def consultar_emissao(dados,emissao_id):
    """Consulta somente leitura; não calcula nem renova observação da fonte."""
    raiz=Path(dados).resolve()
    # Ambientes são armazenados separados; consulta não promove simulação a resultado real.
    for ambiente in ('real','sintetico'):
        directory=_interno(raiz/'local/execucoes',raiz)
        if not directory.exists():break
        first=next((f for f in directory.iterdir() if (f/'confirmacao.json').is_file()),None)
        if first:
            manifest,_=_ler_execucao(first,raiz)
            if manifest.get('ambiente')!=ambiente:continue
        found,_=_catalogo_emissoes(raiz,ambiente)
        if emissao_id in found:
            event,folder=found[emissao_id]
            return dict(estado='emissao_existente',emissao_id=emissao_id,ambiente=ambiente,
                emissao_caminho=str(folder),previsao_bruta=event['previsao_bruta'],
                emissao_realizada_nesta_tentativa=False,emissao_realizada=False)
        break
    raise ErroValidacao('emissao_ausente','Não existe emissão íntegra com esta identidade.')


def emitir_previsao(dados,coleta_id,*,relogio=None,raiz_sintetica=None):
    """Emissão explícita, sem rede; testes exigem raiz temporária e relógio injetado."""
    raiz,ambiente,relogio=_ambiente_emissao(dados,relogio,raiz_sintetica)
    fonte_relogio=relogio
    ultimo=None
    def relogio():
        nonlocal ultimo
        ultimo=_instante_emissao(fonte_relogio,ultimo)
        return ultimo
    inicio=_instante_emissao(relogio)
    with _sessao(raiz,inicio.isoformat(),'emissao_') as (raiz,run_id,stage):
        try:
            found,revisions=_catalogo_emissoes(raiz,ambiente)
            # Ler contexto identifica uma repetição histórica antes de exigir janela nova.
            if not isinstance(coleta_id,str) or not coleta_id.startswith('coleta_') or not coleta_id[7:].isalnum():
                raise ErroValidacao('coleta_id_invalida','Identidade de coleta inválida.')
            source=_interno(raiz/'local/execucoes'/coleta_id/'coleta.json',raiz)
            proof=_json_registro(source)
            chave=chave_emissao(proof['competencia_emissao']);identity=identificar_emissao(chave)
            base=dict(run_id=run_id,ambiente=ambiente,emissao_id=identity,chave=chave,
                competencia_emissao=proof['competencia_emissao'],inicio_utc=inicio.isoformat(),
                coleta_run_id=coleta_id,emissao_autorizada=False,
                emissao_realizada=False,emissao_realizada_nesta_tentativa=False)
            if identity in found:
                original,folder=found[identity]
                events=[dict(base,tipo='tentativa_emissao',estado='duplicada_sem_nova_emissao',emissao_caminho=str(folder))]
                refs={(folder/name).relative_to(raiz).as_posix():sha256(folder/name)
                    for name in ('eventos.json','manifesto.json','confirmacao.json')}
                # Uma entrada nova inválida não destrói a emissão íntegra já encontrada.
                try:
                    if datetime.fromisoformat(proof['confirmado_utc'])>inicio:
                        raise ErroValidacao('coleta_futura','A coleta não pode ser futura à tentativa.')
                    selected,selected_proof,selected_refs=_validar_coleta_emissao(raiz,coleta_id,
                        datetime.fromisoformat(proof['confirmado_utc']),ambiente)
                    state=revisions[identity]
                    if (selected_proof['corpo_sha256']!=state['ultimo']
                            and (identity,coleta_id) not in state['pares']
                            and datetime.fromisoformat(selected_proof['corpo_concluido_utc'])>=datetime.fromisoformat(state['observado'])):
                        refs.update(selected_refs)
                        events.append(dict(base,tipo='entrada_divergente_da_emissao',
                            ordem_revisao=state['ordem']+1,snapshot_anterior_sha256=state['ultimo'],
                            snapshot_original_sha256=original['snapshot_entrada_sha256'],
                            snapshot_novo_sha256=selected_proof['corpo_sha256'],
                            fonte_observada_em=selected_proof['corpo_concluido_utc']))
                except (ErroValidacao,ErroIntegridade,KeyError,ValueError) as exc:
                    events[0]['entrada_nova_nao_elegivel']=str(exc)
                final=_publicar_registro_emissao(stage,raiz,run_id,inicio,events,refs,None,relogio)
                return dict(base,estado='duplicada_sem_nova_emissao',execucao_caminho=str(final),
                    emissao_caminho=str(folder),previsao_bruta=original['previsao_bruta'])
            contexto=contexto_temporal(inicio)
            if chave!=chave_emissao(contexto['competencia_emissao']):
                raise ErroValidacao('fora_da_janela','Sem emissão anterior; não realizar backfill.')
            snapshot,proof,refs=_validar_coleta_emissao(raiz,coleta_id,inicio,ambiente)
            cols,rows=ler_csv(snapshot)
            output=calcular_emissao(cols,rows,contexto['competencia_emissao'])
            now=_instante_emissao(relogio,inicio,contexto['competencia_emissao'])
            event=dict(base,tipo='emissao_t2',estado='emitida' if ambiente=='real' else 'emissao_sintetica',
                metodo_id='ultimo_valor',bloco='prospectivo',protocolo='emissao_idempotente_t2_v1',
                fuso_negocio=contexto['fuso_negocio'],emissao_confirmada_em=now.isoformat(),
                fonte_observada_em=proof['corpo_concluido_utc'],
                evidencia_coleta_id=sha256(raiz/'local/execucoes'/coleta_id/'coleta.json'),
                snapshot_entrada_sha256=proof['corpo_sha256'],snapshot_caminho=snapshot.relative_to(raiz).as_posix(),
                snapshot_bytes=snapshot.stat().st_size,**chave,**output)
            event.update(emissao_autorizada=ambiente=='real',emissao_realizada=ambiente=='real',
                         emissao_realizada_nesta_tentativa=ambiente=='real')
            final=_publicar_registro_emissao(stage,raiz,run_id,inicio,[event],refs,snapshot,relogio,
                competencia=contexto['competencia_emissao'])
            return dict(event,execucao_caminho=str(final),emissao_caminho=str(final))
        except (ErroValidacao,ErroIntegridade,OSError,KeyError,TypeError,ValueError) as exc:
            if stage.exists():
                try:_salvar_json(stage/'falha.json',dict(run_id=run_id,erro=str(exc),
                    codigo=getattr(exc,'codigo','emissao_nao_confirmada'),emissao_realizada=False))
                except OSError:pass
            if isinstance(exc,(KeyError,TypeError)):
                raise ErroIntegridade('Registro incompleto ou campos incompatíveis.') from exc
            raise


_CAMPOS_CANDIDATO_ROTULO=('coleta_id','inicio_coleta_utc','observado_em_fonte','codigo','fase','valor')


def _utc_registro(value):
    try:
        instant=datetime.fromisoformat(value)
        contexto_temporal(instant)
        return instant.astimezone(timezone.utc)
    except (ValueError,TypeError) as exc:
        raise ErroIntegridade('Instante de registro ausente ou sem fuso.') from exc


def _catalogo_rotulos(raiz,emissao_id,ambiente):
    batches=[]
    for folder in (raiz/'local/execucoes').iterdir():
        manifest,events=_ler_execucao(folder,raiz)
        if manifest['schema_version']!='1.4':continue
        header=events[0]
        if header.get('protocolo')!='rotulos_novembro_2026_v1' or header.get('ambiente')!=ambiente:
            raise ErroIntegridade('Protocolo/ambiente de rótulos incompatível.')
        if header.get('emissao_id')!=emissao_id:continue
        batches.append((header,events[1:],folder))
    state=estado_rotulos();processed={};last_refs={}
    for order,(header,events,folder) in enumerate(sorted(batches,key=lambda b:b[0].get('ordem_lote',0)),1):
        if header.get('ordem_lote')!=order:raise ErroIntegridade('Sequência de lotes contraditória.')
        for event in events:
            if (event.get('ambiente')!=ambiente or event.get('emissao_id')!=emissao_id
                    or event.get('chave_rotulo')!=CHAVE_ROTULO):
                raise ErroIntegridade('Observação ligada à emissão/chave errada.')
            try:
                saved=event['decisao']
                candidate={name:saved[name] for name in _CAMPOS_CANDIDATO_ROTULO}
                if candidate['coleta_id'] in processed:raise ErroIntegridade('Coleta já processada para esta chave.')
                expected,new_state=transicao_rotulo(state,candidate,CHAVE_ROTULO)
                if expected!=saved:raise ErroIntegridade('Referência principal ou cadeia contraditória.')
                if candidate['coleta_id'] not in header['coletas_incluidas']:
                    raise ErroIntegridade('Observação fora do lote declarado.')
            except (KeyError,ValueError,TypeError) as exc:
                raise ErroIntegridade('Observação incompleta.') from exc
            state=new_state;processed[candidate['coleta_id']]=saved
        if header.get('estado_final')!=state:raise ErroIntegridade('Estado final difere do histórico de observações.')
        last_refs={(folder/name).relative_to(raiz).as_posix():sha256(folder/name)
                   for name in ('eventos.json','manifesto.json','confirmacao.json')}
    return state,processed,len(batches),last_refs


def _candidato_rotulo(raiz,coleta_id,emissao,agora,ambiente):
    folder=raiz/'local/execucoes'/coleta_id
    manifest,_=_ler_execucao(folder,raiz)
    proof=_json_registro(folder/'coleta.json')
    start=_utc_registro(proof.get('inicio_utc'))
    observado=_utc_registro(proof['corpo_concluido_utc']) if proof.get('corpo_concluido_utc') else None
    candidate=dict(coleta_id=coleta_id,inicio_coleta_utc=start.isoformat(),
        observado_em_fonte=observado.isoformat() if observado else None,codigo='transporte_nao_elegivel',fase=None,valor=None)
    refs={(folder/name).relative_to(raiz).as_posix():sha256(folder/name)
          for name in ('coleta.json','eventos.json','manifesto.json')}
    if proof.get('ambiente')!=ambiente:
        candidate['codigo']='ambiente_incompativel';return candidate,refs
    if proof.get('erro') or not proof.get('corpo_completo'):
        return candidate,refs
    try:
        snapshot,proof,refs=_coleta_integra(raiz,coleta_id,agora,ambiente)
        if observado<_utc_registro(emissao['emissao_confirmada_em']):
            raise ErroValidacao('anterior_a_emissao','Observação da fonte anterior à emissão.')
        if contexto_temporal(observado)['competencia_emissao']<=CHAVE_ROTULO['mes_alvo']:
            raise ErroValidacao('mes_nao_encerrado','Novembro ainda não terminou no fuso de negócio.')
        columns,rows=ler_csv(snapshot)
        candidate.update(validar_rotulo(columns,rows,CHAVE_ROTULO))
        if sha256(snapshot)!=proof['corpo_sha256']:
            raise ErroIntegridade('Snapshot mudou durante validação do rótulo.')
    except ErroValidacao as exc:
        candidate.update(codigo=exc.codigo,fase=None,valor=None)
    return candidate,refs


def observar_rotulos(dados,emissao_id,*,corte,relogio=None,raiz_sintetica=None):
    """Processa todas as coletas locais até o corte; não coleta, emite ou pontua."""
    raiz,ambiente,clock_source=_ambiente_emissao(dados,relogio,raiz_sintetica)
    ultimo=None
    def clock():
        nonlocal ultimo
        ultimo=_instante_emissao(clock_source,ultimo)
        return ultimo
    inicio=clock()
    if isinstance(corte,str):corte=_utc_registro(corte)
    contexto_temporal(corte)
    corte=corte.astimezone(timezone.utc)
    if corte>inicio:raise ErroValidacao('corte_futuro','Corte não pode ser futuro ao processamento.')
    with _sessao(raiz,inicio.isoformat(),'rotulos_') as (raiz,run_id,stage):
        try:
            emissions,_=_catalogo_emissoes(raiz,ambiente)
            if emissao_id not in emissions:raise ErroValidacao('emissao_ausente','Emissão confirmada não encontrada.')
            emission,emission_folder=emissions[emissao_id]
            key={name:emission[name] for name in ('municipio','indicador','mes_alvo')}
            if key!=CHAVE_ROTULO:raise ErroValidacao('rotulo_fora_escopo','Somente novembro/2026 da capital.')
            state,processed,order,refs=_catalogo_rotulos(raiz,emissao_id,ambiente)
            refs.update({(emission_folder/name).relative_to(raiz).as_posix():sha256(emission_folder/name)
                         for name in ('eventos.json','manifesto.json','confirmacao.json')})
            selected=[];deferred=[];included={}
            # Nenhum argumento permite selecionar somente a coleta com melhor resultado.
            for folder in sorted((raiz/'local/execucoes').iterdir()):
                manifest,_=_ler_execucao(folder,raiz)
                if manifest['schema_version']!='1.2':continue
                proof=_json_registro(folder/'coleta.json')
                ready=_utc_registro(proof.get('confirmado_utc') or proof.get('inicio_utc'))
                if ready>corte:
                    deferred.append(folder.name);continue
                candidate,new_refs=_candidato_rotulo(raiz,folder.name,emission,inicio,ambiente)
                refs.update(new_refs)
                included[folder.name]=dict(evidencia_sha256=sha256(folder/'coleta.json'),
                    manifesto_sha256=sha256(folder/'manifesto.json'),snapshot_sha256=manifest.get('snapshot_sha256'))
                if folder.name not in processed:selected.append(candidate)
            selected.sort(key=lambda c:(c['observado_em_fonte'] or c['inicio_coleta_utc'],c['coleta_id']))
            events=[]
            for candidate in selected:
                decision,state=transicao_rotulo(state,candidate,key)
                events.append(dict(tipo='observacao_rotulo',run_id=run_id,ambiente=ambiente,
                    emissao_id=emissao_id,chave_rotulo=key,registrado_em=inicio.isoformat(),
                    decisao=decision,observacao_realizada=ambiente=='real'))
            header=dict(tipo='lote_rotulos',run_id=run_id,ambiente=ambiente,emissao_id=emissao_id,
                protocolo='rotulos_novembro_2026_v1',chave_rotulo=key,inicio_utc=inicio.isoformat(),
                corte=corte.isoformat(),ordem_lote=order+1,coletas_incluidas=included,
                coletas_apos_corte=deferred,criterio_ordem='observado_em_fonte_utc/coleta_id',
                estado_final=state,fuso_negocio='America/Sao_Paulo',metricas_calculadas=False,
                acompanhamento_continuo_comprovado=False,
                limite_acompanhamento='Somente as coletas locais incluídas; intervalos sem coleta não provam atraso da fonte.',
                emissao_realizada=False,observacao_realizada=bool(selected) and ambiente=='real')
            final=_publicar_registro_emissao(stage,raiz,run_id,inicio,[header]+events,refs,None,clock,
                schema='1.4',protocolo='rotulos_novembro_2026_v1')
            return dict(run_id=run_id,ambiente=ambiente,execucao_caminho=str(final),
                estado='principal_congelada' if state['principal'] else 'provisorio_disponivel' if state['provisoria'] else 'aguardando_rotulo',
                provisoria=state['provisoria'],principal=state['principal'],novas_classificacoes=len(events),
                observacao_realizada=header['observacao_realizada'],emissao_realizada=False,metricas_calculadas=False)
        except (ErroValidacao,ErroIntegridade,OSError,KeyError,TypeError,ValueError) as exc:
            if stage.exists():
                try:_salvar_json(stage/'falha.json',dict(run_id=run_id,erro=str(exc),observacao_realizada=False))
                except OSError:pass
            if isinstance(exc,(KeyError,TypeError)):raise ErroIntegridade('Registro de rótulo incompleto.') from exc
            raise


def _vinculos_execucao(raiz,folder):
    return {(folder/name).relative_to(raiz).as_posix():sha256(folder/name)
            for name in ('eventos.json','manifesto.json','confirmacao.json')}


def _rotulos_no_corte(raiz,emissao,ambiente,corte,agora,emissao_confirmada):
    """Valida a cadeia inteira; retorna somente o conhecimento confirmado no corte.

    Corrupção detectada hoje bloqueia o processamento, sem reescrever um relatório
    histórico. Registros íntegros posteriores não entram no conteúdo histórico.
    """
    _catalogo_rotulos(raiz,emissao['emissao_id'],ambiente)
    batches=[]
    for folder in (raiz/'local/execucoes').iterdir():
        manifest,events=_ler_execucao(folder,raiz)
        if manifest['schema_version']=='1.4' and events[0]['emissao_id']==emissao['emissao_id']:
            batches.append((manifest,events,folder))
    state=estado_rotulos();integral=estado_rotulos();revisada=None;ocorrencias=[];refs={};anterior=None
    for manifest,events,folder in sorted(batches,key=lambda b:b[1][0]['ordem_lote']):
        header=events[0];confirmed=_utc_registro(manifest['_confirmacao']['verificado_utc'])
        inicio=_utc_registro(header['inicio_utc']);batch_cut=_utc_registro(header['corte'])
        if (manifest.get('ambiente')!=ambiente or manifest.get('protocolo')!='rotulos_novembro_2026_v1'
                or confirmed>agora or (anterior is not None and inicio<anterior)
                or inicio<emissao_confirmada):
            raise ErroIntegridade('Sequência de confirmação dos lotes incoerente.')
        anterior=confirmed
        for event in events[1:]:
            saved=event['decisao']
            if not inicio<=_utc_registro(event.get('registrado_em'))<=confirmed:
                raise ErroIntegridade('Registro de observação fora do lote.')
            candidate,links=_candidato_rotulo(raiz,saved['coleta_id'],emissao,inicio,ambiente)
            expected,integral=transicao_rotulo(integral,candidate,CHAVE_ROTULO)
            if saved!=expected:
                raise ErroIntegridade('Decisão não corresponde à evidência original do rótulo.')
            proof=_json_registro(raiz/'local/execucoes'/saved['coleta_id']/'coleta.json')
            ready=_utc_registro(proof.get('confirmado_utc') or proof['inicio_utc'])
            if ready>batch_cut:
                raise ErroIntegridade('Coleta não estava disponível no corte do lote.')
            if (candidate['codigo']=='rotulo_elegivel'
                    and _utc_registro(candidate['observado_em_fonte'])<emissao_confirmada):
                raise ErroIntegridade('Rótulo observado antes da confirmação terminal da emissão.')
            if any(manifest['referencias_sha256'].get(k)!=v for k,v in links.items()):
                raise ErroIntegridade('Lote sem vínculos completos à evidência do rótulo.')
            if confirmed<=corte:
                observado=candidate['observado_em_fonte']
                if observado and _utc_registro(observado)>corte:
                    raise ErroIntegridade('Observação futura em lote confirmado no corte.')
                decision,state=transicao_rotulo(state,candidate,CHAVE_ROTULO)
                if decision!=saved:raise ErroIntegridade('Cadeia histórica diverge no corte.')
                if saved['classificacao']=='revisao_posterior' and saved['fase']==3:
                    revisada=state['ultimo']
                if saved.get('ocorrencia_id'):ocorrencias.append(saved['ocorrencia_id'])
                refs.update(links)
        if confirmed<=corte:refs.update(_vinculos_execucao(raiz,folder))
    return state,revisada,ocorrencias,refs


def _preparar_pontuacao(raiz,emissao,folder,ambiente,corte,agora):
    escopo=escopo_pontuacao(emissao)
    validar_entradas_pontuacao(emissao)
    manifest,_=_ler_execucao(folder,raiz)
    confirmada=_utc_registro(manifest['_confirmacao']['verificado_utc'])
    if confirmada>agora:raise ErroIntegridade('Emissão confirmada no futuro.')
    elegivel=confirmada<=corte
    state,revisada,ocorrencias,refs=_rotulos_no_corte(raiz,emissao,ambiente,corte,agora,confirmada)
    if elegivel:refs.update(_vinculos_execucao(raiz,folder))
    elif state['principal'] or state['provisoria']:
        raise ErroIntegridade('Rótulo disponível antes da confirmação da emissão.')
    selected=dict(provisoria=state['provisoria'],principal=state['principal'],revisada=revisada)
    contributions={};reports={}
    for conjunto,observation in selected.items():
        contribution=calcular_contribuicao(emissao,conjunto,observation) if elegivel and observation else None
        if contribution:contributions[contribution['pontuacao_id']]=contribution
        reports[conjunto]=construir_relatorio_pontuacao(escopo,emissao['emissao_id'],conjunto,corte,
            contribution,ocorrencias,elegivel)
    return contributions,reports,refs


def _catalogo_pontuacoes(raiz,emissao,emission_folder,ambiente,agora):
    batches=[]
    for folder in (raiz/'local/execucoes').iterdir():
        manifest,events=_ler_execucao(folder,raiz)
        if manifest['schema_version']=='1.5':
            if manifest['ambiente']!=ambiente:raise ErroIntegridade('Pontuação mistura ambientes.')
            if events[0].get('emissao_id')!=emissao['emissao_id']:
                raise ErroIntegridade('Escopo de pontuação desconhecido.')
            batches.append((manifest,events,folder))
    contributions={};reports={};cuts={};cache={}
    ordered=[];remaining={b[2].name:b for b in batches}
    while remaining:
        ready=[]
        for batch in remaining.values():
            dependencies={Path(k).parts[2] for k in batch[0]['referencias_sha256']
                if len(Path(k).parts)>=4 and Path(k).parts[:2]==('local','execucoes')}
            if not dependencies.intersection(remaining):ready.append(batch)
        if not ready:raise ErroIntegridade('Ciclo de referências entre pontuações.')
        batch=min(ready,key=lambda b:(_utc_registro(b[0]['_confirmacao']['verificado_utc']),b[2].name))
        ordered.append(batch);del remaining[batch[2].name]
    for manifest,events,folder in ordered:
        header=events[0];cut=_utc_registro(header['corte_utc'])
        when=_utc_registro(manifest['_confirmacao']['verificado_utc'])
        if when>agora:raise ErroIntegridade('Pontuação confirmada no futuro.')
        if cut not in cache:
            cache[cut]=_preparar_pontuacao(raiz,emissao,emission_folder,ambiente,cut,agora)
        expected_contributions,expected_reports,links=cache[cut]
        if (header.get('escopo')!=escopo_pontuacao(emissao)
                or any(manifest['referencias_sha256'].get(k)!=v for k,v in links.items())):
            raise ErroIntegridade('Pontuação sem escopo/vínculos completos.')
        seen_contributions=set();seen_reports=set()
        # Publicação é indivisível: três relatórios e todas as parcelas selecionadas.
        for event in events[1:]:
            content=event.get('conteudo');tipo=event['tipo']
            if tipo in ('contribuicao_pontuacao','reutilizacao_contribuicao'):
                identity=content['pontuacao_id'];expected=expected_contributions.get(identity)
                catalog=contributions;seen=seen_contributions;is_new=tipo=='contribuicao_pontuacao'
            elif tipo in ('relatorio_pontuacao','reutilizacao_relatorio'):
                identity=content['relatorio_id'];expected=expected_reports.get(content['conjunto'])
                catalog=reports;seen=seen_reports;is_new=tipo=='relatorio_pontuacao'
                key=(content['conjunto'],content['corte_utc'])
                if key in cuts and cuts[key]!=identity:
                    raise ErroIntegridade('Mesmo corte com relatórios contraditórios.')
                cuts[key]=identity
            else:raise ErroIntegridade('Evento inesperado na pontuação.')
            if identity in seen or content!=expected:
                raise ErroIntegridade('Contribuição/relatório conflitante ou incompatível com o corte.')
            seen.add(identity)
            if is_new:
                if identity in catalog:raise ErroIntegridade('Identidade oficial duplicada; exige inspeção.')
                catalog[identity]=(content,folder)
            else:
                if identity not in catalog or catalog[identity][0]!=content:
                    raise ErroIntegridade('Reutilização sem registro original íntegro.')
                original=catalog[identity][1]
                original_manifest,_=_ler_execucao(original,raiz)
                if _utc_registro(original_manifest['_confirmacao']['verificado_utc'])>_utc_registro(header['inicio_utc']):
                    raise ErroIntegridade('Reutilização anterior à confirmação original.')
                if any(manifest['referencias_sha256'].get(k)!=v for k,v in _vinculos_execucao(raiz,original).items()):
                    raise ErroIntegridade('Reutilização sem vínculo ao registro confirmado.')
        if seen_contributions!=set(expected_contributions) or seen_reports!={r['relatorio_id'] for r in expected_reports.values()}:
            raise ErroIntegridade('Execução de pontuação incompleta.')
    return contributions,reports


def pontuar_novembro(dados,emissao_id,*,corte,relogio=None,raiz_sintetica=None):
    """Pontua os três conjuntos locais separadamente; não coleta, observa ou emite."""
    raiz,ambiente,source=_ambiente_emissao(dados,relogio,raiz_sintetica)
    ultimo=None
    def clock():
        nonlocal ultimo
        ultimo=_instante_emissao(source,ultimo)
        return ultimo
    inicio=clock()
    corte=_utc_registro(corte) if isinstance(corte,str) else corte
    contexto_temporal(corte);corte=corte.astimezone(timezone.utc)
    if corte>inicio:raise ErroValidacao('corte_futuro','Corte não pode ser futuro ao processamento.')
    with _sessao(raiz,inicio.isoformat(),'pontuacao_') as (raiz,run_id,stage):
        try:
            emissions,_=_catalogo_emissoes(raiz,ambiente)
            if emissao_id not in emissions:raise ErroValidacao('emissao_ausente','Emissão confirmada não encontrada.')
            emission,folder=emissions[emissao_id]
            contributions,reports,refs=_preparar_pontuacao(raiz,emission,folder,ambiente,corte,inicio)
            previous_contributions,previous_reports=_catalogo_pontuacoes(raiz,emission,folder,ambiente,inicio)
            base=dict(run_id=run_id,ambiente=ambiente,protocolo=PROTOCOLO_PONTUACAO,
                emissao_id=emissao_id,escopo=escopo_pontuacao(emission),inicio_utc=inicio.isoformat(),
                corte_utc=corte.isoformat(timespec='microseconds'),emissao_realizada=False,
                observacao_realizada=False,metricas_reais_calculadas=ambiente=='real' and bool(contributions))
            events=[dict(base,tipo='tentativa_pontuacao')]
            for catalog,contents,new_type,reuse_type,id_field in (
                (previous_contributions,contributions.values(),'contribuicao_pontuacao','reutilizacao_contribuicao','pontuacao_id'),
                (previous_reports,reports.values(),'relatorio_pontuacao','reutilizacao_relatorio','relatorio_id')):
                for content in contents:
                    identity=content[id_field];existing=catalog.get(identity)
                    if existing:
                        if existing[0]!=content:raise ErroIntegridade('Identidade com conteúdo conflitante.')
                        refs.update(_vinculos_execucao(raiz,existing[1]))
                    events.append(dict(base,tipo=reuse_type if existing else new_type,conteudo=content))
            final=_publicar_registro_emissao(stage,raiz,run_id,inicio,events,refs,None,clock,
                schema='1.5',protocolo=PROTOCOLO_PONTUACAO)
            return dict(run_id=run_id,ambiente=ambiente,estado='pontuacao_confirmada',execucao_caminho=str(final),
                relatorios=reports,novas_contribuicoes=sum(e['tipo']=='contribuicao_pontuacao' for e in events),
                novos_relatorios=sum(e['tipo']=='relatorio_pontuacao' for e in events),
                emissao_realizada=False,observacao_realizada=False,
                metricas_reais_calculadas=ambiente=='real' and bool(contributions))
        except (OSError,ValueError,ErroIntegridade,KeyError,TypeError,OverflowError) as exc:
            # Falha não gera placar parcial. O diagnóstico só existe se a gravação concluir.
            if stage.exists():
                try:
                    _salvar_json(stage/'falha.json',dict(schema_version='1.5',run_id=run_id,ambiente=ambiente,
                        protocolo=PROTOCOLO_PONTUACAO,emissao_id=emissao_id,corte_utc=corte.isoformat(timespec='microseconds'),
                        estado='bloqueada',motivo=str(exc),n_alvos_planejados=1,n_bloqueado=1,n_pontuado=0,
                        metricas=None,emissao_realizada=False,observacao_realizada=False))
                except OSError:pass
            if isinstance(exc,(KeyError,TypeError,OverflowError)):
                raise ErroIntegridade('Registro de pontuação incompleto ou numericamente inválido.') from exc
            raise
