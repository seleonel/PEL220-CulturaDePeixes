"""Gêmeo digital do tanque T001: Orion NGSI-v2 -> regras Mongo -> comandos Orion.

API FastAPI: um único processo/instância; sensores chegam via subscription
e são confirmados por GET no Orion. Polling mantém temporizadores e
tolera perda de callback; Godot acessa somente a API do Twin.
"""
import json
import hmac
import logging
import math
import os
import threading
import uuid
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from pymongo.errors import DuplicateKeyError
from urllib.request import Request as UrlRequest, urlopen

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool
from pymongo import MongoClient

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("digital-twin")

ORION = os.getenv("ORION_URL", "http://orion:1026").rstrip("/")
SERVICE = os.getenv("FIWARE_SERVICE", "piscicultura")
SERVICE_PATH = os.getenv("FIWARE_SERVICEPATH", "/tanque01")
STATION_ID = os.getenv("STATION_ID", "urn:ngsi-ld:WaterStation:WS001")
STATION_TYPE = os.getenv("STATION_TYPE", "WaterStation")
MONGO_URL = os.getenv("MONGO_URL", "mongodb://mongo-db:27017")
MONGO_DATABASE = os.getenv("MONGO_DATABASE", "digital_twin")
CALLBACK_URL = os.getenv("CALLBACK_URL", "http://digital-twin:8010/notify")
PORT = int(os.getenv("PORT", "8010"))
POLL_SECONDS = float(os.getenv("POLL_SECONDS", "10"))
MAX_GAP_SECONDS = float(os.getenv("MAX_GAP_SECONDS", "60"))
RETRY_SECONDS = float(os.getenv("RETRY_SECONDS", "60"))
SENSOR_MAX_AGE_SECONDS = float(os.getenv("SENSOR_MAX_AGE_SECONDS", "90"))
ACTUATOR_MAX_AGE_SECONDS = float(os.getenv("ACTUATOR_MAX_AGE_SECONDS", "90"))
FEED_OPEN_SECONDS = float(os.getenv("FEED_OPEN_SECONDS", "5"))
FEED_CLOSE_RETRY_SECONDS = float(os.getenv("FEED_CLOSE_RETRY_SECONDS", "5"))
# Segurança: não acionar automaticamente com medidas sem horário de origem.
# Só desative depois de validar por outro meio a atualização da WaterStation.
REQUIRE_SENSOR_TIMESTAMP = os.getenv("REQUIRE_SENSOR_TIMESTAMP", "true").lower() in ("1", "true", "yes")
# Obrigatório para alterar atuadores remotamente; nunca exponha esta porta sem autenticação.
CONTROL_TOKEN = os.getenv("CONTROL_TOKEN", "")
MAX_MANUAL_SECONDS = int(os.getenv("MAX_MANUAL_SECONDS", "86400"))

# Limiares iniciais editáveis posteriormente em digital_twin.rules.
# 'duration_seconds': tempo contínuo (a leitura fora de faixa deve permanecer
# assim nas verificações consecutivas). A condição dura >= 300s.
DEFAULT_RULES = [
    {"_id": "temperature_low", "kind": "threshold", "metric": "waterTemperature", "operator": "lt", "value": 26, "release_value": 27, "duration_seconds": 300, "actuator": "water_pump", "enabled": True},
    {"_id": "temperature_high", "kind": "threshold", "metric": "waterTemperature", "operator": "gt", "value": 30, "release_value": 28, "duration_seconds": 300, "actuator": "water_pump", "enabled": True},
    {"_id": "oxygen_low", "kind": "threshold", "metric": "oxygenLevel", "operator": "lt", "value": 5.0, "release_value": 6.5, "duration_seconds": 300, "actuator": "aerator", "enabled": True},
    {"_id": "salinity_high", "kind": "threshold", "metric": "salinityLevel", "operator": "gt", "value": 5, "release_value": 4, "duration_seconds": 300, "actuator": "water_pump", "enabled": True},
    {"_id": "ph_low", "kind": "threshold", "metric": "phLevel", "operator": "lt", "value": 6.5, "release_value": 7.0, "duration_seconds": 0, "actuator": "water_pump", "enabled": True},
    {"_id": "ph_high", "kind": "threshold", "metric": "phLevel", "operator": "gt", "value": 8.5, "release_value": 8.0, "duration_seconds": 0, "actuator": "water_pump", "enabled": True},
    {"_id": "feed_daily", "kind": "periodic", "period_seconds": 86400, "actuator": "feeder", "enabled": True},
]
ACTUATORS = {
    "water_pump": {"id": "urn:ngsi-ld:WaterPump:P001", "type": "WaterPump", "command": "on"},
    "aerator": {"id": "urn:ngsi-ld:Aerator:A001", "type": "Aerator", "command": "on"},
    "feeder": {"id": "urn:ngsi-ld:Feeder:F001", "type": "Feeder", "command": "open"},
}
# Comandos provisionados no IoT Agent (o código não cadastra comandos automaticamente).
MANUAL_COMMANDS = {
    "water_pump": {"on", "off"},
    "aerator": {"on", "off"},
    "feeder": {"open", "close", "closed"},
}
ACTUATOR_ALIASES = {"waterPump": "water_pump", "water-pump": "water_pump", "pump": "water_pump"}
ATTRIBUTES = ["waterTemperature", "oxygenLevel", "salinityLevel", "phLevel"]



# Godot usa as entidades do catálogo para apresentação; Orion usa apenas
# os atributos da WaterStation. A API preserva sensor/attribute para roundtrip.
METRIC_BY_ATTRIBUTE = {
    "temperature": "waterTemperature", "waterTemperature": "waterTemperature",
    "dissolvedOxygen": "oxygenLevel", "oxygenLevel": "oxygenLevel",
    "salinity": "salinityLevel", "salinityLevel": "salinityLevel",
    "ph": "phLevel", "pH": "phLevel", "phLevel": "phLevel",
}
DISPLAY_ATTRIBUTE = {
    "waterTemperature": "temperature", "oxygenLevel": "dissolvedOxygen",
    "salinityLevel": "salinity", "phLevel": "pH",
}
ENTITY_TO_ACTUATOR = {value["id"]: name for name, value in ACTUATORS.items()}
RULE_KEYS = {"id", "_id", "name", "description", "enabled", "priority", "kind", "metric",
             "operator", "value", "release_value", "duration_seconds", "actuator", "command",
             "refActuator", "action", "condition", "period_seconds", "condition_sensor",
             "condition_attribute"}


def rule_priority(rule):
    # Maior número = maior prioridade; desempate estável por ID.
    return (-rule.get("priority", 1), str(rule["_id"]))


def valid_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} precisa ser número finito")
    return float(value)


def rule_to_api(rule):
    r = dict(rule)
    r["id"] = r.pop("_id")
    r.setdefault("name", r["id"])
    r.setdefault("description", "")
    r.setdefault("priority", 1)
    r.setdefault("command", ACTUATORS[r["actuator"]]["command"])
    r["refActuator"] = ACTUATORS[r["actuator"]]["id"]
    r["action"] = ("on" if r["command"] == "open" else
                   "off" if r["command"] == "close" else r["command"])
    if r["kind"] == "threshold":
        r["condition"] = {
            "sensor": r.get("condition_sensor", STATION_ID),
            "attribute": r.get("condition_attribute", DISPLAY_ATTRIBUTE[r["metric"]]),
            "operator": "above" if r["operator"] == "gt" else "below",
            "trigger": r["value"], "release": r.get("release_value", r["value"]),
        }
    return r


def validate_rule(payload, rule_id=None):
    if not isinstance(payload, dict):
        raise ValueError("Regra deve ser um objeto")
    unknown = set(payload) - RULE_KEYS
    if unknown:
        raise ValueError("Campos desconhecidos: " + ", ".join(sorted(unknown)))
    ident = rule_id or payload.get("id") or payload.get("_id") or ("rule_" + uuid.uuid4().hex)
    if rule_id and (payload.get("id", rule_id) != rule_id or payload.get("_id", rule_id) != rule_id):
        raise ValueError("ID da regra não pode ser alterado")
    if not isinstance(ident, str) or not 1 <= len(ident) <= 120 or ident in ("status", ".", "..") or "/" in ident or "?" in ident or "#" in ident:
        raise ValueError("ID inválido")
    name = payload.get("name", ident)
    description = payload.get("description", "")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        raise ValueError("name deve ter 1 a 120 caracteres")
    if not isinstance(description, str) or len(description) > 1000:
        raise ValueError("description deve conter no máximo 1000 caracteres")
    enabled = payload.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ValueError("enabled deve ser booleano")
    priority = payload.get("priority", 1)
    if isinstance(priority, bool) or not isinstance(priority, int) or not 1 <= priority <= 10:
        raise ValueError("priority deve ser inteiro entre 1 e 10 (10 é maior)")
    kind = payload.get("kind", "threshold")
    if kind not in ("threshold", "periodic"):
        raise ValueError("kind deve ser threshold ou periodic")
    actuator = payload.get("actuator", payload.get("refActuator"))
    actuator = ENTITY_TO_ACTUATOR.get(actuator, ACTUATOR_ALIASES.get(actuator, actuator))
    if actuator not in ACTUATORS:
        raise ValueError("Atuador não suportado")
    action = payload.get("command", payload.get("action", ACTUATORS[actuator]["command"]))
    if actuator == "feeder" and action in ("on", "off"):
        action = "open" if action == "on" else "close"
    if actuator == "feeder" and action == "closed":
        action = "close"
    if action not in MANUAL_COMMANDS[actuator]:
        raise ValueError("Comando inválido para o atuador")
    result = {"_id": ident, "kind": kind, "name": name.strip(), "description": description,
              "enabled": enabled, "priority": priority, "actuator": actuator, "command": action}
    if kind == "periodic":
        if actuator != "feeder" or ident != "feed_daily":
            raise ValueError("Somente feed_daily pode ser periódico no agendador atual")
        period = payload.get("period_seconds", 86400)
        if isinstance(period, bool) or not isinstance(period, int) or not 60 <= period <= 31536000:
            raise ValueError("period_seconds deve ser inteiro entre 60 e 31536000")
        result["period_seconds"] = period
        return result
    condition = payload.get("condition")
    if condition is not None and not isinstance(condition, dict):
        raise ValueError("condition deve ser objeto")
    condition = condition or {}
    extras = set(condition) - {"sensor", "attribute", "operator", "trigger", "release"}
    if extras:
        raise ValueError("Campos de condition desconhecidos: " + ", ".join(sorted(extras)))
    metric = payload.get("metric") or METRIC_BY_ATTRIBUTE.get(condition.get("attribute"))
    if metric not in ATTRIBUTES:
        raise ValueError("Métrica inválida: use um atributo da WaterStation")
    op = payload.get("operator", condition.get("operator"))
    op = {"above": "gt", "below": "lt"}.get(op, op)
    if op not in ("gt", "lt"):
        raise ValueError("operator deve ser gt/lt ou above/below")
    value = valid_number(payload.get("value", condition.get("trigger")), "value/trigger")
    release = valid_number(payload.get("release_value", condition.get("release", value)), "release")
    if (op == "gt" and release > value) or (op == "lt" and release < value):
        raise ValueError("Histerese inválida: release deve ficar do lado de retorno do gatilho")
    duration = payload.get("duration_seconds", 0)
    if isinstance(duration, bool) or not isinstance(duration, int) or not 0 <= duration <= 86400:
        raise ValueError("duration_seconds deve ser inteiro entre 0 e 86400")
    result.update(metric=metric, operator=op, value=value, release_value=release,
                  duration_seconds=duration)
    if condition:
        sensor = condition.get("sensor", STATION_ID)
        attribute = condition.get("attribute", DISPLAY_ATTRIBUTE[metric])
        if not isinstance(sensor, str) or len(sensor) > 200 or not sensor:
            raise ValueError("condition.sensor inválido")
        if METRIC_BY_ATTRIBUTE.get(attribute) != metric:
            raise ValueError("condition.attribute incompatível com a métrica")
        result.update(condition_sensor=sensor, condition_attribute=attribute)
    else:
        for key in ("condition_sensor", "condition_attribute"):
            if key in payload:
                result[key] = payload[key]
    return result


class RuleNotFound(Exception):
    pass

def utcnow():
    return datetime.now(timezone.utc)


def parse_number(entity, key):
    field = entity.get(key)
    if isinstance(field, dict):
        field = field.get("value")
    # bool não é medida numérica válida; NaN/Inf também não.
    try:
        n = float(field) if field is not None and not isinstance(field, bool) else None
        return n if n is not None and math.isfinite(n) else None
    except (ValueError, TypeError, OverflowError):
        return None


def parse_datetime(value):
    if isinstance(value, dict):
        value = value.get("value")
    if not isinstance(value, str):
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result.astimezone(timezone.utc) if result.tzinfo else None
    except ValueError:
        return None


def timestamp_for(entity, metric):
    """Aceita timestamp no atributo ou timestamp global (IOTA_TIMESTAMP=true)."""
    attr = entity.get(metric)
    if isinstance(attr, dict):
        metadata = attr.get("metadata") or {}
        for key in ("TimeInstant", "timestamp", "dateModified"):
            candidate = parse_datetime(metadata.get(key))
            if candidate:
                return candidate
    for key in ("TimeInstant", "dateModified"):
        candidate = parse_datetime(entity.get(key))
        if candidate:
            return candidate
    return None


def violated(rule, reading):
    if reading is None:
        return False
    op, limit = rule["operator"], float(rule["value"])
    if op == "lt":
        return reading < limit
    if op == "gt":
        return reading > limit
    raise ValueError(f"Operador inválido: {op}")


class Orion:
    def request(self, method, path, payload=None):
        headers = {"fiware-service": SERVICE, "fiware-servicepath": SERVICE_PATH, "Accept": "application/json"}
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")
        req = UrlRequest(ORION + path, headers=headers, data=data, method=method)
        try:
            with urlopen(req, timeout=5) as resp:
                body = resp.read()
                return resp.status, (json.loads(body) if body else None)
        except HTTPError as exc:
            # 422 from Orion/IoT Agent must not be reported as execution success.
            detail = exc.read(1024).decode("utf-8", "replace")
            raise RuntimeError(f"Orion {method} {path}: HTTP {exc.code}: {detail}") from exc

    def station(self):
        _, entity = self.request("GET", f"/v2/entities/{quote(STATION_ID, safe='')}?type={quote(STATION_TYPE)}")
        return entity

    def actuator(self, actuator):
        cfg = ACTUATORS[actuator]
        status, entity = self.request(
            "GET", f"/v2/entities/{quote(cfg['id'], safe='')}?type={quote(cfg['type'])}")
        if status != 200 or not isinstance(entity, dict):
            raise RuntimeError(f"Orion GET {cfg['id']}: resposta inesperada {status}")
        return entity

    def command(self, actuator, command=None):
        cfg = ACTUATORS[actuator]
        command = command or cfg["command"]
        if command not in MANUAL_COMMANDS[actuator]:
            raise ValueError("Comando inválido")
        # A API/GUI usa 'close', mas o cadastro real do IoT Agent publica 'closed'.
        orion_command = "closed" if actuator == "feeder" and command in ("close", "closed") else command
        body = {orion_command: {"type": "command", "value": ""}}
        status, _ = self.request("PATCH", f"/v2/entities/{quote(cfg['id'], safe='')}/attrs?type={quote(cfg['type'])}", body)
        if status != 204:
            raise RuntimeError(f"PATCH {cfg['id']} respondeu HTTP {status}, esperado 204")
        log.info("Comando %s enviado ao Orion para %s (HTTP 204 = aceito, não confirma execução física)", orion_command, cfg["id"])
        return status

    def ensure_subscription(self):
        desc = "digital-twin:waterstation:" + STATION_ID
        definition = {
            "description": desc,
            "subject": {"entities": [{"id": STATION_ID, "type": STATION_TYPE}], "condition": {"attrs": ATTRIBUTES}},
            "notification": {"http": {"url": CALLBACK_URL}, "attrs": ATTRIBUTES},
            "throttling": 0,
        }
        # Reutiliza a inscrição existente, inclusive após reiniciar o contêiner.
        offset = 0
        while True:
            _, subscriptions = self.request("GET", f"/v2/subscriptions?limit=100&offset={offset}")
            for sub in subscriptions or []:
                if sub.get("description") == desc:
                    self.request("PATCH", "/v2/subscriptions/" + quote(sub["id"], safe=""), definition)
                    return sub["id"]
            if not subscriptions or len(subscriptions) < 100:
                break
            offset += 100
        status, _ = self.request("POST", "/v2/subscriptions", definition)
        if status != 201:
            raise RuntimeError(f"POST inscrição HTTP {status}")
        return "nova"


class Twin:
    def __init__(self, db, orion):
        self.db, self.orion = db, orion
        self.rules_lock = threading.RLock()
        # Uma única instância/processo: serializa leitura de override + escrita +
        # chamada de rede por atuador. NÃO protege outras réplicas ou writers externos.
        self.actuator_locks = {name: threading.RLock() for name in ACTUATORS}

    def initialize(self, now=None):
        now = now or utcnow()
        # _id do Mongo já possui índice único: um documento por atuador.
        self.db.actuator_overrides.create_index("expiresAt")
        for rule in DEFAULT_RULES:
            if not self.db.rule_tombstones.find_one({"_id": rule["_id"]}):
                self.db.rules.update_one({"_id": rule["_id"]}, {"$setOnInsert": {**rule, "priority": 1}}, upsert=True)
        self.db.settings.update_one({"_id": "feeding"}, {"$setOnInsert": {"next_due_at": now + timedelta(seconds=86400)}}, upsert=True)
        log.info("Regras padrão disponíveis no MongoDB (sem sobrescrever edições existentes).")

    def _reset_auto_latch(self, actuator):
        # A ação manual pode alterar o estado físico: invalidar suposições antigas.
        self.db.actuator_state.update_one({"_id": actuator}, {"$set": {
            "latched": False, "last_attempt_at": None, "last_requested_command": None,
            "confirmed": False, "outcome": "needs_reconciliation"},
            "$unset": {"pulse_until": "", "pulse_rule_id": "", "served_rule_id": ""}}, upsert=True)

    def _active_override_locked(self, actuator, now):
        """Deve ser chamada somente com o lock do atuador adquirido."""
        doc = self.db.actuator_overrides.find_one({"_id": actuator})
        if not doc:
            return None
        if doc["expiresAt"] > now:
            return doc
        # Expiração é comparada em cada decisão, não pelo atraso de um índice TTL.
        self.db.actuator_overrides.delete_one({"_id": actuator, "expiresAt": {"$lte": now}})
        self._reset_auto_latch(actuator)
        if doc.get("command"):
            self.db.actuator_state.update_one({"_id": actuator}, {"$set": {
                "last_manual_command": doc["command"]}}, upsert=True)
        log.info("Override de %s expirou; regras automáticas habilitadas", actuator)
        return None

    def expire_overrides(self, now=None):
        """Examina todos os atuadores, inclusive após reinício do contêiner."""
        now = now or utcnow()
        for actuator, lock in self.actuator_locks.items():
            with lock:
                self._active_override_locked(actuator, now)

    def next_expiry_seconds(self, now=None):
        """Scheduler acorda quando expira o primeiro override, não só no polling."""
        now = now or utcnow()
        delays = []
        for actuator in ACTUATORS:
            doc = self.db.actuator_overrides.find_one({"_id": actuator})
            if doc:
                delays.append(max(0, (doc["expiresAt"] - now).total_seconds()))
        return min(delays) if delays else None

    def manual(self, actuator, command, duration_seconds, request_id=None, now=None):
        if actuator == "feeder" and command == "closed":
            command = "close"
        if actuator not in ACTUATORS or command not in MANUAL_COMMANDS.get(actuator, ()):
            raise ValueError("Atuador ou comando não suportado")
        if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, int) or not 1 <= duration_seconds <= MAX_MANUAL_SECONDS:
            raise ValueError(f"durationSeconds deve ser inteiro entre 1 e {MAX_MANUAL_SECONDS}")
        if request_id is not None and (not isinstance(request_id, str) or not 1 <= len(request_id) <= 100):
            raise ValueError("requestId deve ser texto com 1 a 100 caracteres")

        with self.actuator_locks[actuator]:
            # O prazo conta a partir da aquisição do lock, e não do tempo
            # que a requisição passou aguardando outro PATCH.
            now = now or utcnow()
            existing = self._active_override_locked(actuator, now)
            if request_id and existing and existing.get("requestId") == request_id:
                if existing["command"] != command:
                    raise ValueError("requestId reutilizado com comando diferente")
                return {"actuator": actuator, "command": command, "requestId": request_id,
                        "expiresAt": existing["expiresAt"].isoformat(), "duplicate": True,
                        "outcome": existing.get("outcome", "unknown")}

            command_id = str(uuid.uuid4())
            expires = now + timedelta(seconds=duration_seconds)
            doc = {"mode": "manual", "command": command, "expiresAt": expires,
                   "createdAt": now, "commandId": command_id, "outcome": "pending"}
            if request_id:
                doc["requestId"] = request_id
            # Persistir ANTES do PATCH. Mesmo se a rede falhar, bloqueia o automático.
            update = {"$set": doc}
            if not request_id:
                update["$unset"] = {"requestId": ""}
            self.db.actuator_overrides.update_one({"_id": actuator}, update, upsert=True)
            self._reset_auto_latch(actuator)
            try:
                code = self.orion.command(actuator, command)
                outcome = "accepted_by_orion"
                detail = None
            except Exception as exc:
                outcome, code, detail = "error", None, str(exc)
                log.error("Falha no comando manual %s/%s: %s", actuator, command, exc)
            # Impede overwrite acidental de um comando mais recente.
            self.db.actuator_overrides.update_one({"_id": actuator, "commandId": command_id},
                {"$set": {"outcome": outcome}})
            event = {"at": now, "actuator": actuator, "command": command, "commandId": command_id,
                     "mode": "manual", "outcome": outcome}
            if code is not None:
                event["http_status"] = code
            if detail:
                event["detail"] = detail
            self.db.events.insert_one(event)
            result = {"actuator": actuator, "command": command, "commandId": command_id,
                      "expiresAt": expires.isoformat(), "outcome": outcome}
            if detail:
                result["error"] = detail
            wake.set()  # atualiza deadline do scheduler quando um override é criado.
            return result

    def auto(self, actuator, now=None):
        """Remove o override e reconcilia com Orion dentro da mesma decisão.

        Ordem de locks igual ao scheduler: rules -> actuator. Se Orion cair,
        conserva Auto (nunca restaura override) e sinaliza que ficou pendente.
        """
        if actuator not in ACTUATORS:
            raise ValueError("Atuador inválido")
        with self.rules_lock:
            with self.actuator_locks[actuator]:
                now = now or utcnow()
                previous = self._active_override_locked(actuator, now)
                self.db.actuator_overrides.delete_one({"_id": actuator})
                self._reset_auto_latch(actuator)
                if previous and previous.get("command"):
                    # O estado observado pode preceder o último comando manual.
                    self.db.actuator_state.update_one({"_id": actuator}, {"$set": {
                        "last_manual_command": previous["command"]}}, upsert=True)
                self.db.events.insert_one({"at": now, "actuator": actuator,
                                           "mode": "auto", "outcome": "resumed"})
            try:
                # A reconciliação segura todos os locks NA ORDEM CORRETA:
                # rules_lock -> actuator_locks, sem manter um actuator lock
                # durante a aquisição de outro (dois /auto nunca se bloqueiam).
                station = self.orion.station()
                self.process(station, now=utcnow())
                self.process_feeder(now=utcnow())
                st = self.db.actuator_state.find_one({"_id": actuator}) or {}
                outcome = "reconciled" if st.get("outcome") != "error" else "command_error"
                result = {"actuator": actuator, "mode": "auto",
                          "reevaluation": outcome, "desiredCommand": st.get("desired_command"),
                          "outcome": st.get("outcome"), "confirmed": st.get("confirmed", False)}
            except Exception as exc:
                log.exception("Auto de %s: falha na reavaliação", actuator)
                self.db.actuator_state.update_one({"_id": actuator},
                    {"$set": {"outcome": "reconciliation_error", "confirmed": False,
                              "detail": str(exc)}}, upsert=True)
                result = {"actuator": actuator, "mode": "auto",
                          "reevaluation": "pending_error", "error": str(exc), "confirmed": False}
        wake.set()  # Nova tentativa no scheduler, mesmo se a chamada síncrona falhar.
        return result

    def status(self, now=None):
        now = now or utcnow()
        result = {}
        for actuator, lock in self.actuator_locks.items():
            with lock:
                item = self._active_override_locked(actuator, now)
                result[actuator] = ({"mode": "manual", "command": item["command"],
                                     "expiresAt": item["expiresAt"].isoformat(),
                                     "outcome": item.get("outcome")}
                                    if item else {"mode": "auto"})
        return result

    def actuator_diagnostics(self):
        return {name: self.db.actuator_state.find_one({"_id": name}) or {}
                for name in ACTUATORS}

    def list_rules(self):
        with self.rules_lock:
            return [rule_to_api(r) for r in sorted(self.db.rules.find(), key=rule_priority)]

    def get_rule(self, ident):
        with self.rules_lock:
            r = self.db.rules.find_one({"_id": ident})
            if not r:
                raise RuleNotFound(ident)
            return rule_to_api(r)

    def _clear_rule_state(self, ident, actuators):
        self.db.rule_state.delete_one({"_id": ident})
        for actuator in actuators:
            if actuator in ACTUATORS:
                with self.actuator_locks[actuator]:
                    self._reset_auto_latch(actuator)
        wake.set()

    def save_rule(self, data, ident=None):
        rule = validate_rule(data, ident)
        with self.rules_lock:
            old = self.db.rules.find_one({"_id": rule["_id"]})
            if ident and not old:
                raise RuleNotFound(ident)
            if not ident and old:
                raise DuplicateKeyError("Regra já existe")
            if ident:
                self.db.rules.replace_one({"_id": ident}, rule)
            else:
                self.db.rules.insert_one(rule)
            self.db.rule_tombstones.delete_one({"_id": rule["_id"]})
            if rule["kind"] == "periodic" and (not old or old.get("period_seconds") != rule["period_seconds"]):
                self.db.settings.update_one({"_id": "feeding"}, {"$set": {
                    "next_due_at": utcnow() + timedelta(seconds=rule["period_seconds"])}}, upsert=True)
            self._clear_rule_state(rule["_id"], {rule["actuator"]} | ({old["actuator"]} if old else set()))
            return rule_to_api(rule)

    def set_rule_enabled(self, ident, enabled):
        if not isinstance(enabled, bool):
            raise ValueError("enabled deve ser booleano")
        with self.rules_lock:
            rule = self.db.rules.find_one({"_id": ident})
            if not rule:
                raise RuleNotFound(ident)
            self.db.rules.update_one({"_id": ident}, {"$set": {"enabled": enabled}})
            self._clear_rule_state(ident, {rule["actuator"]})
            rule["enabled"] = enabled
            return rule_to_api(rule)

    def delete_rule(self, ident):
        with self.rules_lock:
            rule = self.db.rules.find_one({"_id": ident})
            if not rule:
                raise RuleNotFound(ident)
            # Marcador impede reintroduzir regra padrão no próximo bootstrap.
            self.db.rule_tombstones.update_one({"_id": ident}, {"$set": {"deletedAt": utcnow()}}, upsert=True)
            self.db.rules.delete_one({"_id": ident})
            self._clear_rule_state(ident, {rule["actuator"]})

    def rule_status(self):
        with self.rules_lock:
            rows = []
            for r in sorted(self.db.rules.find(), key=rule_priority):
                st = self.db.rule_state.find_one({"_id": r["_id"]}) or {}
                actuator_st = self.db.actuator_state.find_one({"_id": r["actuator"]}) or {}
                rows.append({"id": r["_id"], "enabled": r.get("enabled", False),
                             "priority": r.get("priority", 1), "active": st.get("active", False),
                             "ready": st.get("ready", False), "lastValue": st.get("last_value"),
                             "lastCheckedAt": st.get("last_checked_at"),
                             # Vencedora significa DECISÃO, não comando aceito ou executado.
                             # Falha no Orion continua visível via /status, sem ocultar a regra.
                             "winning": (st.get("ready", False) and
                                         actuator_st.get("last_rule_id") == r["_id"] and
                                         actuator_st.get("latched", False) and
                                         not ((override := self.db.actuator_overrides.find_one({"_id": r["actuator"]}))
                                              and override["expiresAt"] > utcnow()))})
            return rows

    @staticmethod
    def desired_state(actuator, command):
        if actuator == "feeder":
            return "OPEN" if command == "open" else "CLOSED"
        return "ON" if command == "on" else "OFF"

    @staticmethod
    def observed_state(entity, actuator):
        if not isinstance(entity, dict):
            return None
        value = entity.get("state")
        if isinstance(value, dict):
            value = value.get("value")
        if value is None:
            return None
        value = str(value).strip().upper()
        aliases = {"OPENED": "OPEN", "CLOSE": "CLOSED", "TRUE": "ON", "FALSE": "OFF",
                   "1": "ON", "0": "OFF"}
        value = aliases.get(value, value)
        if actuator == "feeder":
            return "OPEN" if value == "ON" else "CLOSED" if value == "OFF" else value
        return "ON" if value == "OPEN" else "OFF" if value == "CLOSED" else value

    def _reconcile_locked(self, actuator, command, winner_id, now, reasons=None):
        """Serializado por lock de atuador; nunca confunde HTTP 204 com execução.

        A leitura observada do Orion decide se o estado REAL coincide com o
        desejado. Comando não confirmado é repetido após RETRY_SECONDS; uma
        mudança de direção (principalmente OFF) ignora o cooldown de ON.
        """
        if self._active_override_locked(actuator, now):
            return {"outcome": "manual_override", "confirmed": False}
        if actuator == "feeder" and command == "closed":
            command = "close"
        desired = self.desired_state(actuator, command)
        state = self.db.actuator_state.find_one({"_id": actuator}) or {}
        reading, observed_at, observation_error = None, None, None
        try:
            entity = self.orion.actuator(actuator)
            reading = self.observed_state(entity, actuator)
            observed_at = timestamp_for(entity, "state")
        except Exception as exc:
            observation_error = str(exc)
            log.warning("Leitura do estado %s indisponível: %s", actuator, exc)
        fresh = observed_at is not None and (-5 <= (now - observed_at).total_seconds() <= ACTUATOR_MAX_AGE_SECONDS)
        last_manual = state.get("last_manual_command")
        previous_attempt = state.get("last_attempt_at")
        prev_command = state.get("last_requested_command")
        pending = previous_attempt is not None and not state.get("confirmed", False)
        # Uma leitura anterior ao PATCH não confirma a execução do PATCH.
        # Se a decisão trocou de sentido, o comando anterior ainda pode estar
        # em trânsito mesmo que o GET indique momentaneamente o novo desejo.
        fresh_after_attempt = (not pending or
                               (observed_at is not None and observed_at > previous_attempt))
        force_safe = (last_manual is not None and last_manual != command) or (
            pending and prev_command is not None and prev_command != command) or (
            command in ("off", "close") and (
                state.get("force_opposite_of_manual") or
                (state.get("last_requested_command") in ("on", "open") and
                 not state.get("confirmed", False))))
        matched = fresh and fresh_after_attempt and reading == desired and not force_safe
        # FEED_DISPENSED/FEEDING are telemetry events, not a proof that the
        # gate currently has the desired OPEN/CLOSED position.
        patch = {"desired_command": command, "desired_state": desired,
                 "last_rule_id": winner_id, "latched": winner_id is not None,
                 "observed_state": reading, "observed_at": observed_at,
                 "observed_fresh": fresh, "confirmed": matched,
                 "last_checked_at": now}
        if matched:
            # Telemetria fresca prova o estado observado, não a causalidade do PATCH.
            was_confirmed = state.get("confirmed", False)
            patch["outcome"] = "observed_desired_state"
            patch["detail"] = None
            patch["force_opposite_of_manual"] = False
            patch["last_manual_command"] = None
            self.db.actuator_state.update_one({"_id": actuator}, {"$set": patch}, upsert=True)
            if not was_confirmed or state.get("desired_command") != command:
                self.db.events.insert_one({"at": now, "actuator": actuator, "command": command,
                                           "mode": "auto", "outcome": "observed_desired_state",
                                           "observedAt": observed_at, "rules": reasons or []})
            return {"outcome": "observed_desired_state", "confirmed": True}
        same_request = prev_command == command
        if state.get("confirmed") and state.get("desired_command") == command and not force_safe:
            # O estado confirmado anteriormente não garante que o comando
            # continuará executado: neste ciclo a observação é outra.
            log.warning("Estado de %s divergiu do desejo %s; nova tentativa", actuator, desired)
        retry_seconds = (FEED_CLOSE_RETRY_SECONDS if actuator == "feeder" and
                         command == "close" else RETRY_SECONDS)
        waiting = (same_request and previous_attempt is not None and
                   0 <= (now - previous_attempt).total_seconds() < retry_seconds)
        if waiting:
            patch["outcome"] = "awaiting_telemetry" if state.get("outcome") != "error" else "error"
            patch["detail"] = observation_error or state.get("detail")
            self.db.actuator_state.update_one({"_id": actuator}, {"$set": patch}, upsert=True)
            return {"outcome": patch["outcome"], "confirmed": False}
        # Registrar a tentativa ANTES de enviar, para evitar repetição concorrente.
        command_id = str(uuid.uuid4())
        patch.update({"last_attempt_at": now, "last_requested_command": command,
                      "command_id": command_id, "outcome": "sending",
                      "detail": observation_error})
        self.db.actuator_state.update_one({"_id": actuator}, {"$set": patch}, upsert=True)
        try:
            code = self.orion.command(actuator, command)
            outcome, detail = "accepted_by_orion", None
        except Exception as exc:
            code, outcome, detail = None, "error", str(exc)
            log.error("Falha Orion %s/%s: %s", actuator, command, exc)
        self.db.actuator_state.update_one({"_id": actuator}, {"$set": {
            "outcome": outcome, "detail": detail,
            "last_manual_command": None if outcome == "accepted_by_orion" else last_manual,
            "force_opposite_of_manual": False if outcome == "accepted_by_orion" else
            bool(state.get("force_opposite_of_manual", False))}}, upsert=True)
        event = {"at": now, "actuator": actuator, "command": command,
                 "rules": reasons or [], "commandId": command_id, "mode": "auto",
                 "outcome": outcome, "observedState": reading, "confirmed": False}
        if code is not None:
            event["http_status"] = code
        if detail:
            event["detail"] = detail
        self.db.events.insert_one(event)
        return {"outcome": outcome, "confirmed": False}

    def process(self, entity, now=None):
        now = now or utcnow()
        if not isinstance(entity, dict) or entity.get("id") != STATION_ID or entity.get("type", STATION_TYPE) != STATION_TYPE:
            raise ValueError("Entidade Orion inválida ou estação inesperada")
        with self.rules_lock:
            rules = sorted(self.db.rules.find({"enabled": True, "kind": "threshold"}), key=rule_priority)
            ready = {name: [] for name in ACTUATORS}
            for rule in rules:
                name, actuator = rule["_id"], rule["actuator"]
                if actuator not in ACTUATORS:
                    log.warning("Atuador não suportado em regra %s: %s", name, actuator)
                    continue
                try:
                    reading = parse_number(entity, rule["metric"])
                    observed = timestamp_for(entity, rule["metric"])
                    if ((REQUIRE_SENSOR_TIMESTAMP and observed is None) or
                        (observed and not -5 <= (now - observed).total_seconds() <= SENSOR_MAX_AGE_SECONDS)):
                        reading = None
                    state = self.db.rule_state.find_one({"_id": name}) or {}
                    prev = state.get("last_checked_at")
                    if prev is not None and (now - prev).total_seconds() > MAX_GAP_SECONDS:
                        state = {}
                    active, since = state.get("active", False), state.get("violation_since")
                    if reading is None:
                        active, since = False, None
                    elif not active:
                        active = violated(rule, reading)
                        if active:
                            since = now
                    else:
                        release = rule.get("release_value", rule["value"])
                        # Histerese vale desde o primeiro cruzamento do gatilho,
                        # inclusive durante o período mínimo de permanência.
                        if ((rule["operator"] == "gt" and reading <= release) or
                            (rule["operator"] == "lt" and reading >= release)):
                            active, since = False, None
                    duration = rule.get("duration_seconds", 0)
                    is_ready = active and since is not None and (now - since).total_seconds() >= duration
                    self.db.rule_state.update_one({"_id": name}, {"$set": {
                        "active": active, "ready": is_ready, "violation_since": since,
                        "last_checked_at": now, "last_value": reading}}, upsert=True)
                    if is_ready:
                        ready[actuator].append(rule)
                except (ValueError, TypeError, KeyError) as exc:
                    log.warning("Regra %s inválida: %s", name, exc)
            # Toda iteração reconcilia o estado real, mesmo se não existir regra:
            # Auto depois de manual ON -> OFF, sem depender de 'latched'.
            for actuator in ("water_pump", "aerator"):
                with self.actuator_locks[actuator]:
                    winner = ready[actuator][0] if ready[actuator] else None
                    command = (winner.get("command", "on") if winner else "off")
                    self._reconcile_locked(actuator, command, winner["_id"] if winner else None,
                                           now, [winner["_id"]] if winner else [])

    def process_feeder(self, now=None):
        """Pulso de alimentação limitado, com fechamento seguro e prioridade."""
        now = now or utcnow()
        with self.rules_lock:
            with self.actuator_locks["feeder"]:
                if self._active_override_locked("feeder", now):
                    return
                setting = self.db.settings.find_one({"_id": "feeding"}) or {}
                state = self.db.actuator_state.find_one({"_id": "feeder"}) or {}
                candidates = []
                for rule in self.db.rules.find({"enabled": True}):
                    if rule.get("actuator") != "feeder":
                        continue
                    if rule.get("kind") == "periodic":
                        if rule["_id"] == "feed_daily" and now >= setting.get("next_due_at", now + timedelta(days=1)):
                            candidates.append(rule)
                    else:
                        st = self.db.rule_state.find_one({"_id": rule["_id"]}) or {}
                        last = st.get("last_checked_at")
                        if st.get("ready") and last is not None and 0 <= (now-last).total_seconds() <= SENSOR_MAX_AGE_SECONDS:
                            candidates.append(rule)
                candidates.sort(key=rule_priority)
                winner = candidates[0] if candidates else None
                pulse_until = state.get("pulse_until")
                if pulse_until is not None:
                    if now < pulse_until:
                        # Um pulso nunca é prorrogado por uma regra sustentada.
                        self.db.actuator_state.update_one({"_id": "feeder"}, {"$set": {
                            "desired_command": "open", "last_rule_id": state.get("pulse_rule_id")}}, upsert=True)
                        return
                    result = self._reconcile_locked("feeder", "close", None, now)
                    # Só encerrar o pulso após observar CLOSED fresco; HTTP 204
                    # significa pedido aceito, e ainda pode haver comporta aberta.
                    if result.get("confirmed"):
                        self.db.actuator_state.update_one({"_id": "feeder"},
                            {"$unset": {"pulse_until": "", "pulse_rule_id": ""}}, upsert=True)
                    return
                if not winner:
                    self.db.actuator_state.update_one({"_id": "feeder"},
                        {"$set": {"served_rule_id": None}}, upsert=True)
                    self._reconcile_locked("feeder", "close", None, now)
                    return
                command = winner.get("command", "open")
                if state.get("last_manual_command") == "open" and command == "open":
                    self._reconcile_locked("feeder", "close", None, now)
                    return
                if command in ("close", "closed"):
                    self._reconcile_locked("feeder", "close", winner["_id"], now, [winner["_id"]])
                    return
                if winner["kind"] == "threshold" and state.get("served_rule_id") == winner["_id"]:
                    self._reconcile_locked("feeder", "close", None, now)
                    return
                result = self._reconcile_locked("feeder", "open", winner["_id"], now, [winner["_id"]])
                if result["outcome"] in ("accepted_by_orion", "observed_desired_state"):
                    self.db.actuator_state.update_one({"_id": "feeder"}, {"$set": {
                        "pulse_until": now + timedelta(seconds=FEED_OPEN_SECONDS),
                        "pulse_rule_id": winner["_id"],
                        "force_opposite_of_manual": True,
                        "served_rule_id": winner["_id"] if winner["kind"] == "threshold" else None}}, upsert=True)
                    if winner["kind"] == "periodic":
                        self.db.settings.update_one({"_id": "feeding"}, {"$set": {
                            "next_due_at": now + timedelta(seconds=winner["period_seconds"]),
                            "last_sent_at": now}}, upsert=True)


wake = threading.Event()


def context_snapshot(twin):
    """Projeção somente leitura do Orion conforme contrato usado pelo Godot.

    O Godot consulta o Twin, nunca o Orion; somente Orion.command emite
    PATCH de comandos. Estado de atuadores reflete o observado no Orion,
    não uma confirmação física de execução.
    """
    station = twin.orion.station()
    if not isinstance(station, dict):
        raise ValueError("WaterStation retornou dados inválidos")
    station_flat = {"id": STATION_ID}
    for metric in ATTRIBUTES:
        field = station.get(metric)
        if field is not None:
            station_flat[metric] = field.get("value") if isinstance(field, dict) else field
    latest = [timestamp_for(station, metric) for metric in ATTRIBUTES]
    latest = [instant for instant in latest if instant is not None]
    if latest:
        # Mais antigo dos timestamps das métricas, conforme contrato do patch.
        station_flat["_ts"] = min(instant.timestamp() for instant in latest)
    elif station.get("TimeInstant") is not None:
        instant = parse_datetime(station.get("TimeInstant"))
        if instant is not None:
            station_flat["_ts"] = instant.timestamp()

    actuators = {}
    for actuator, cfg in ACTUATORS.items():
        try:
            status, entity = twin.orion.request(
                "GET", "/v2/entities/" + quote(cfg["id"], safe="")
                + "?type=" + quote(cfg["type"], safe=""))
            if status == 200 and isinstance(entity, dict):
                state = entity.get("state")
                if isinstance(state, dict):
                    state = state.get("value")
                value = {"id": cfg["id"]}
                if state is not None:
                    value["state"] = state
                observed = timestamp_for(entity, "state")
                if observed:
                    value["_ts"] = observed.timestamp()
                actuators[actuator] = value
        except Exception:
            # Falha isolada de um atuador não torna a leitura da estação inválida.
            log.warning("Não foi possível consultar status observado de %s", actuator)
    return {"station": station_flat, "actuators": actuators}


def scheduler_loop(twin, stop):
    """Loop único: polling, recuperação de subscription, temporizadores e feeder."""
    subscription_done = False
    while not stop.is_set():
        # Limpa ANTES do ciclo para não perder um /manual ou /auto concorrente.
        wake.clear()
        if not subscription_done:
            try:
                sub_id = twin.orion.ensure_subscription()
                subscription_done = True
                log.info("Subscrição Orion pronta: %s", sub_id)
            except Exception as exc:
                log.warning("Subscrição indisponível (polling continua): %s", exc)
        try:
            # Não executa regras com cache se o Orion estiver indisponível.
            twin.expire_overrides()
            entity = twin.orion.station()
            twin.process(entity)
        except Exception as exc:
            log.warning("Ciclo ignorado (Orion/Mongo indisponível ou regra inválida): %s", exc)
        try:
            twin.process_feeder()
        except Exception as exc:
            log.warning("Ciclo do alimentador não concluído: %s", exc)
        try:
            delay = twin.next_expiry_seconds()
            feeder = twin.db.actuator_state.find_one({"_id": "feeder"}) or {}
            if feeder.get("pulse_until") is not None:
                until_close = (feeder["pulse_until"] - utcnow()).total_seconds()
                if until_close <= 0:
                    until_close = max(1, min(POLL_SECONDS, FEED_CLOSE_RETRY_SECONDS))
                delay = min(delay, until_close) if delay is not None else until_close
        except Exception:
            log.exception("Falha ao consultar próxima expiração")
            delay = None
        if not stop.is_set():
            wake.wait(timeout=min(POLL_SECONDS, delay) if delay is not None else POLL_SECONDS)


def validate_configuration():
    if POLL_SECONDS <= 0 or MAX_GAP_SECONDS <= POLL_SECONDS or RETRY_SECONDS <= 0 or SENSOR_MAX_AGE_SECONDS <= 0 or ACTUATOR_MAX_AGE_SECONDS <= 0 or FEED_OPEN_SECONDS <= 0 or FEED_CLOSE_RETRY_SECONDS <= 0:
        raise ValueError("Configure POLL_SECONDS>0, MAX_GAP_SECONDS>POLL_SECONDS e RETRY_SECONDS>0")
    if MAX_MANUAL_SECONDS < 1:
        raise ValueError("MAX_MANUAL_SECONDS deve ser positivo")
    if not CONTROL_TOKEN:
        log.warning("CONTROL_TOKEN ausente: endpoints protegidos retornarão 503")


@asynccontextmanager
async def lifespan(application: FastAPI):
    validate_configuration()
    # Apenas UM processo/worker: os RLocks protegem comandos por atuador
    # dentro do processo, não entre réplicas ou escritores externos.
    mongo = MongoClient(MONGO_URL, tz_aware=True, serverSelectionTimeoutMS=5000)
    try:
        mongo.admin.command("ping")
        twin = Twin(mongo[MONGO_DATABASE], Orion())
        twin.initialize()
        application.state.twin = twin
        stop = threading.Event()
        thread = threading.Thread(target=scheduler_loop, args=(twin, stop), name="digital-twin-scheduler", daemon=True)
        thread.start()
        application.state.scheduler_thread = thread
        log.info("FastAPI pronta; callback Orion em :%s/notify", PORT)
        try:
            yield
        finally:
            stop.set()
            wake.set()
            thread.join(timeout=15)
            if thread.is_alive():
                log.warning("Scheduler não finalizou antes do timeout")
    finally:
        mongo.close()
        if hasattr(application.state, "twin"):
            del application.state.twin


app = FastAPI(title="Digital Twin - Tanque T001", version="2.1", lifespan=lifespan)


class APIError(Exception):
    def __init__(self, status_code, detail):
        self.status_code = status_code
        self.detail = detail


@app.exception_handler(APIError)
async def api_error_handler(request: Request, exc: APIError):
    return JSONResponse(status_code=exc.status_code, content={"error": exc.detail})


@app.exception_handler(RuleNotFound)
async def missing_rule_handler(request: Request, exc: RuleNotFound):
    return JSONResponse(status_code=404, content={"error": "Regra não encontrada"})


@app.exception_handler(DuplicateKeyError)
async def duplicate_rule_handler(request: Request, exc: DuplicateKeyError):
    return JSONResponse(status_code=409, content={"error": "Já existe uma regra com esse ID"})


@app.exception_handler(ValueError)
async def value_error_handler(request: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"error": str(exc)})


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception):
    log.error("Falha no endpoint %s: %s", request.url.path, exc, exc_info=(type(exc), exc, exc.__traceback__))
    return JSONResponse(status_code=503, content={"error": "Persistência ou serviço indisponível"})


@app.middleware("http")
async def no_store(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


def require_control(x_control_token: str | None = Header(default=None, alias="X-Control-Token")):
    if not CONTROL_TOKEN:
        raise APIError(503, "CONTROL_TOKEN não configurado")
    if not hmac.compare_digest(x_control_token or "", CONTROL_TOKEN):
        raise APIError(401, "Token de controle inválido")


def get_twin(request: Request) -> Twin:
    twin = getattr(request.app.state, "twin", None)
    if twin is None:
        raise APIError(503, "Digital Twin não inicializado")
    return twin


async def read_object(request: Request) -> dict:
    """Compatibilidade com o handler anterior: JSON objeto entre 1 e 65536 bytes."""
    size = 0
    chunks = []
    async for chunk in request.stream():
        size += len(chunk)
        if size > 65536:
            raise ValueError("JSON inválido: Payload deve ter entre 1 e 65536 bytes")
        chunks.append(chunk)
    if size == 0:
        raise ValueError("JSON inválido: Payload deve ter entre 1 e 65536 bytes")
    try:
        payload = json.loads(b"".join(chunks).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ValueError("JSON inválido: " + str(exc)) from exc
    if not isinstance(payload, dict):
        raise ValueError("JSON inválido: JSON deve ser um objeto")
    return payload


def normalized_actuator(data):
    actuator = data.get("actuator")
    # Evitar TypeError para payloads malformados (lista/dict não hashable).
    if not isinstance(actuator, str):
        raise ValueError("actuator deve ser aerator, water_pump ou feeder")
    actuator = ACTUATOR_ALIASES.get(actuator, actuator)
    if actuator not in ACTUATORS:
        raise ValueError("actuator deve ser aerator, water_pump ou feeder")
    return actuator


@app.get("/health", response_class=PlainTextResponse)
def health():
    return "OK"


@app.post("/notify", status_code=204)
async def notify(request: Request):
    # Callback apenas dispara reconsulta ao Orion; dados não autenticados do
    # callback jamais são utilizados para decisões ou comandos.
    data = await read_object(request)
    if not isinstance(data.get("data"), list):
        raise ValueError("Notificação sem data")
    wake.set()
    return Response(status_code=204)


@app.get("/context", dependencies=[Depends(require_control)])
def context(request: Request):
    try:
        return context_snapshot(get_twin(request))
    except Exception as exc:
        log.error("Falha ao consultar o contexto da WaterStation: %s", exc)
        raise APIError(503, "Telemetria indisponível no Orion") from exc


@app.get("/status", dependencies=[Depends(require_control)])
def status(request: Request):
    twin = get_twin(request)
    return {"actuators": twin.status(),
            "diagnostics": {name: {key: value for key, value in st.items() if key != "_id"}
                            for name, st in twin.actuator_diagnostics().items()}}


@app.get("/rules", dependencies=[Depends(require_control)])
def list_rules(request: Request):
    return {"rules": get_twin(request).list_rules()}


@app.get("/rules/status", dependencies=[Depends(require_control)])
def rule_status(request: Request):
    return {"rules": get_twin(request).rule_status()}


@app.get("/rules/{ident}", dependencies=[Depends(require_control)])
def get_rule(request: Request, ident: str):
    return get_twin(request).get_rule(ident)


@app.post("/rules", status_code=201, dependencies=[Depends(require_control)])
async def create_rule(request: Request):
    data = await read_object(request)
    return await run_in_threadpool(get_twin(request).save_rule, data)


@app.put("/rules/{ident}", dependencies=[Depends(require_control)])
async def replace_rule(request: Request, ident: str):
    data = await read_object(request)
    return await run_in_threadpool(get_twin(request).save_rule, data, ident)


@app.patch("/rules/{ident}/enabled", dependencies=[Depends(require_control)])
async def enable_rule(request: Request, ident: str):
    data = await read_object(request)
    return await run_in_threadpool(get_twin(request).set_rule_enabled, ident, data.get("enabled"))


@app.delete("/rules/{ident}", dependencies=[Depends(require_control)])
def delete_rule(request: Request, ident: str):
    get_twin(request).delete_rule(ident)
    return {"deleted": ident}


@app.get("/events", dependencies=[Depends(require_control)])
def get_events(request: Request):
    events = list(get_twin(request).db.events.find().sort("at", -1).limit(100))
    return {"events": [{k: str(v) if k == "_id" else v for k, v in event.items()} for event in events]}


@app.post("/manual", dependencies=[Depends(require_control)])
async def manual(request: Request):
    data = await read_object(request)
    actuator = normalized_actuator(data)
    result = await run_in_threadpool(get_twin(request).manual, actuator, data.get("command"),
                                     data.get("durationSeconds", 300), data.get("requestId"))
    return JSONResponse(status_code=502 if result["outcome"] == "error" else 200, content=result)


@app.post("/auto", dependencies=[Depends(require_control)])
async def auto(request: Request):
    data = await read_object(request)
    result = await run_in_threadpool(get_twin(request).auto, normalized_actuator(data))
    return JSONResponse(status_code=503 if result["reevaluation"] == "pending_error" else
                        502 if result["reevaluation"] == "command_error" else 200,
                        content=result)


if __name__ == "__main__":
    # Compatível com `python digital_twin.py`, sem iniciar scheduler ao importar.
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=PORT, workers=1)
