"""Tempo real: um ouvinte LISTEN por processo (worker) distribui as notificações aos WebSockets locais.

Fluxo: models.notificacao.criar() -> pg_notify (entregue no commit) -> ouvinte deste processo -> fila do usuário
-> WebSocket do navegador. Funciona com vários workers do gunicorn, pois cada um escuta o mesmo canal.
"""
import json
import logging
import queue
import threading
import time

import psycopg
from flask_sock import Sock
from psycopg import sql

from app.models.notificacao import CANAL

sock = Sock()
log = logging.getLogger(__name__)


class Hub:
    def __init__(self):
        self._lock = threading.Lock()
        self._filas = {}  # usuario_id -> set(Queue)
        self._thread = None

    def iniciar(self, dsn):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._escutar, args=(dsn,), daemon=True, name="tegad-listen")
            self._thread.start()

    def _escutar(self, dsn):
        while True:
            try:
                with psycopg.connect(dsn, autocommit=True) as conn:
                    conn.execute(sql.SQL("LISTEN {}").format(sql.Identifier(CANAL)))
                    for aviso in conn.notifies():
                        self._entregar(aviso.payload)
            except Exception:  # noqa: BLE001 — reconecta sozinho se o banco cair
                log.exception("Ouvinte de notificações caiu; reconectando em 5 s")
                time.sleep(5)

    def _entregar(self, payload):
        try:
            dados = json.loads(payload)
        except ValueError:
            return
        with self._lock:
            filas = list(self._filas.get(dados.get("usuario_id"), ()))
        for fila in filas:
            fila.put(dados)

    def inscrever(self, usuario_id):
        fila = queue.Queue()
        with self._lock:
            self._filas.setdefault(usuario_id, set()).add(fila)
        return fila

    def cancelar(self, usuario_id, fila):
        with self._lock:
            conjunto = self._filas.get(usuario_id)
            if conjunto:
                conjunto.discard(fila)
                if not conjunto:
                    self._filas.pop(usuario_id, None)

    def conectados(self, usuario_id):
        with self._lock:
            return len(self._filas.get(usuario_id, ()))


hub = Hub()
