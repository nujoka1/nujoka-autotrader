"""Strict canonical checkpoint decoder for offline monitoring."""
import json
import re
from decimal import Decimal
from .monitoring_contract import MonitoringConfig, MonitoringState
from .stand_down_baselines import EquityBaseline

def _pairs(items):
    result={}
    for key,value in items:
        if key in result:
            raise ValueError("duplicate key")
        result[key]=value
    return result

def _constant(value):
    raise ValueError("nonfinite JSON constant")

def _decimal(value):
    if type(value) is not str or len(value)>40 or not re.fullmatch(r"0|-?[1-9][0-9]{0,23}e-?[0-9]{1,2}",value):
        raise ValueError("invalid canonical amount")
    return Decimal(value)

def decode_state(payload, config):
    if type(config) is not MonitoringConfig or type(payload) is not bytes or not 1<=len(payload)<=8192:
        raise ValueError("invalid checkpoint context")
    try:
        data=json.loads(payload.decode("utf-8"),object_pairs_hook=_pairs,parse_constant=_constant)
        if type(data) is not dict or set(data)!={"protocol","halted","trading_authorized","state"}:
            raise ValueError("invalid checkpoint envelope")
        if data["protocol"]!="monitoring_state_v1" or data["halted"] is not True or data["trading_authorized"] is not False:
            raise ValueError("invalid checkpoint flags")
        fields=data["state"]
        if type(fields) is not dict or type(fields.get("baseline")) is not dict:
            raise ValueError("invalid checkpoint fields")
        baseline=dict(fields["baseline"])
        for name in ("day_start_equity","peak_equity"):
            baseline[name]=_decimal(baseline[name])
        state=MonitoringState(**{**fields,"baseline":EquityBaseline(**baseline)})
        if state.config_sha256!=config.sha256 or state.baseline.account_id!=config.equity.account_id:
            raise ValueError("checkpoint configuration mismatch")
        if state.baseline.peak_equity<config.equity.peak_equity:
            raise ValueError("checkpoint peak regression")
        if state.canonical()!=payload:
            raise ValueError("noncanonical checkpoint")
        return state
    except (TypeError,KeyError,RecursionError,UnicodeError) as exc:
        raise ValueError("invalid checkpoint encoding") from exc
