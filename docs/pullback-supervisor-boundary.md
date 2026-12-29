# Synthetic pullback / supervisor entry boundary

This narrow integration connects the existing loss/news-gated momentum-pullback
case to the existing independent deny-only supervisor at the actual hypothetical
fill hook, after the original stressed sizing gate. No original modules or
protected tests are modified. The supervisor's healthy response is evidence
of a fresh process challenge, **not** an admission decision. The integration
never calls the parent's durable reservation hook, opens exposure or re-arms
after rejection. It binds a separate deny-only policy digest in its report.

Tests use existing generated fixtures, a real launched child, a killed child,
malformed and exceptional probe responses, early sizing rejection, and terminal
rejection. No market data, broker hooks or candidate selection. The supplied
fixture timestamps do not become live risk timestamps; the child challenge
uses its own real clock.

This is not a completed persistent runtime or paper-trading release. No
positive independent release protocol exists; do not reinterpret supervisor
health or signed synthetic review evidence as that protocol. Durable positive
position transitions, external reconciliation, actual runtime isolation and
independent review remain separately required. The base loss journal is used
to verify that a denial leaves its checkpoint unchanged, not to claim
persistence of the denial itself. No trading or research authorization.
