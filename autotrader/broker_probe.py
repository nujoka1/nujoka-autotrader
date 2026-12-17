"""Bounded read-only cTrader demo diagnostic. No order capabilities."""
import argparse
import json
import os
from pathlib import Path

def select_demo(accounts, account_id):
    matches = [a for a in accounts if a.ctidTraderAccountId == account_id]
    if len(matches) != 1 or matches[0].isLive:
        raise ValueError("authorized demo account required")
    return matches[0]

def select_symbol(symbols, name):
    matches = [s for s in symbols if s.symbolName == name and s.enabled]
    if len(matches) != 1 or matches[0].symbolId <= 0:
        raise ValueError("unique enabled symbol required")
    return matches[0].symbolId

def instrument_report(symbol):
    vals = {n: int(getattr(symbol,n)) for n in
            ("symbolId","digits","pipPosition","minVolume","maxVolume","stepVolume")}
    if not (vals["symbolId"] > 0 and 0 <= vals["pipPosition"] <= vals["digits"] <= 10
            and 0 < vals["minVolume"] <= vals["maxVolume"] and vals["stepVolume"] > 0):
        raise ValueError("invalid instrument metadata")
    return vals

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--symbol",default="EURUSD")
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    try:
        account=int(os.environ["CTRADER_DEMO_ACCOUNT_ID"])
        client_id=os.environ["CTRADER_CLIENT_ID"]
        secret=os.environ["CTRADER_CLIENT_SECRET"]
        token=os.environ["CTRADER_ACCESS_TOKEN"]
        if account <= 0 or not all((client_id,secret,token)):
            raise ValueError()
    except (KeyError,ValueError):
        p.error("local demo credentials required; see docs/ctrader-probe.md")
    from ctrader_open_api import Client, Protobuf, TcpProtocol, EndPoints
    from ctrader_open_api.messages import OpenApiMessages_pb2 as M
    from twisted.internet import reactor, defer
    client=Client(EndPoints.PROTOBUF_DEMO_HOST,EndPoints.PROTOBUF_PORT,TcpProtocol)
    result={}
    started=False
    def stop():
        if reactor.running:
            reactor.stop()
    @defer.inlineCallbacks
    def request(req, expected):
        wire=yield client.send(req)
        msg=Protobuf.extract(wire)
        if not isinstance(msg,expected):
            raise ValueError("unexpected broker response")
        return msg
    @defer.inlineCallbacks
    def probe():
        yield request(M.ProtoOAApplicationAuthReq(clientId=client_id,clientSecret=secret),M.ProtoOAApplicationAuthRes)
        accounts=yield request(M.ProtoOAGetAccountListByAccessTokenReq(accessToken=token),M.ProtoOAGetAccountListByAccessTokenRes)
        select_demo(accounts.ctidTraderAccount,account)
        yield request(M.ProtoOAAccountAuthReq(ctidTraderAccountId=account,accessToken=token),M.ProtoOAAccountAuthRes)
        listing=yield request(M.ProtoOASymbolsListReq(ctidTraderAccountId=account),M.ProtoOASymbolsListRes)
        sid=select_symbol(listing.symbol,a.symbol)
        details=yield request(M.ProtoOASymbolByIdReq(ctidTraderAccountId=account,symbolId=[sid]),M.ProtoOASymbolByIdRes)
        matches=[s for s in details.symbol if s.symbolId == sid]
        if len(matches)!=1:
            raise ValueError("instrument missing")
        result.update(status="read_only_demo_probe",symbol=a.symbol,instrument=instrument_report(matches[0]))
    def failed(_):
        result.clear()
        result.update(status="failed")
        stop()
    def connected(_):
        nonlocal started
        if started:
            failed(None)
            return
        started=True
        d=probe()
        d.addCallbacks(lambda _:stop(),failed)
    client.setConnectedCallback(connected)
    client.setDisconnectedCallback(lambda *_:failed(None))
    reactor.callLater(45,failed,None)
    client.startService()
    reactor.run()
    if result.get("status")!="read_only_demo_probe":
        raise SystemExit("Read-only probe failed or timed out; check local credentials and connectivity.")
    with a.output.open("x",encoding="utf-8") as f:
        json.dump(result,f,indent=2)
    print("Read-only demo instrument report saved.")

if __name__=="__main__":
    main()
