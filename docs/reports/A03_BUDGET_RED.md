# A03 shared-budget baseline counterexample

Task #99. Base #90 `a7eb24f0dd4d197a60965382d49b483d5d5e98cd`.
This checkpoint records a reproduced gap and the next acceptance case. It does not
implement a shared ledger and is not a completed A03 PR.

## Measured result

Two independent `tools.ai serve` processes use the existing creation (`bake`) and
runtime (`narrate`) paths, the same loopback model endpoint, and each has
`--max-calls 1 --max-output-budget 64`. Both requests are held at a barrier.
The observed HTTP count is **2**, statuses are `draft` / `generated`, and each
ledger records one attempt. This matches the current explicitly per-process
limits but cannot enforce a shared account's last one-call allowance.

Native transport here is the existing **protocol double, not a VM**. JSONL uses
real independent processes and HTTP is real loopback transport. No cloud calls,
private scripts, keys or account identifiers are used. This is not a cloud bill.

The replacement acceptance must configure one *shared* reservation scope and
prove at most one outbound request before settlement, not merely combine two
post-request counters. Unknown delivery, process death, restart, duplicate usage,
actual restore and classic/offline no-request behavior remain necessary cases.
Do not change A01 source/provenance or input guards to implement cost accounting.

## Repeat the existing baseline

From the exact repository root above, save this block to a temporary file and
run it with Python 3.13. The script deliberately asserts the current two-call
baseline; it is not a default CI success test for the proposed shared behavior.

```python
"""Read-only A03 baseline: real two-process JSONL/HTTP, native protocol double."""
import sys,json,tempfile,hashlib,threading
from dataclasses import asdict
from pathlib import Path
ROOT=Path.cwd()
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/"tests"))
from test_ai_hybrid import NativeStub,tcp_native,http_reply,ProviderTests,SOURCE
from tools.ci.hybrid_ai import Sidecar
from tools.content.catalog import build
from tools.ai.context import Slot,canonical
with tempfile.TemporaryDirectory() as d:
    folder=Path(d);game=folder/"game"
    (game/"ERB").mkdir(parents=True);(game/"CSV").mkdir()
    (game/"CSV/GameBase.csv").write_bytes("コード,1\n".encode())
    (game/"ERB/MAIN.ERB").write_bytes(SOURCE.encode())
    db=folder/"catalog.sqlite";build(game,db,{})
    slot=Slot("ERB/MAIN.ERB","SCENE",hashlib.sha256(SOURCE.encode()).hexdigest(),
              actor="npc",actor_key="npc",bake=True,reuse_keys=("npc","branch"))
    profile=folder/"profile.json"
    profile.write_text(canonical({"namespace":"original-budget-audit","slot":asdict(slot)}),encoding="utf-8")
    barrier=threading.Barrier(2)
    payload=ProviderTests.reply("chat",'{"text":"A quiet cup of tea.","cues":[]}')
    with tcp_native(NativeStub(),folder/"endpoint.json"), http_reply(payload,before=lambda:barrier.wait(timeout=8)) as (url,requests):
        provider=folder/"provider.json"
        provider.write_text(canonical({"endpoint":url,"model":"shared-original-fixture","max_output_tokens":64}),encoding="utf-8")
        opts=["--database",str(db),"--profile",str(profile),"--provider",str(provider),
              "--mode","manual","--network","--max-calls","1","--max-output-budget","64"]
        peers=[Sidecar(folder/"endpoint.json",options=opts) for _ in range(2)]
        replies=[None,None]
        def ask(i,operation):
            replies[i]=peers[i].ask(operation=operation,manual=True)
        threads=[threading.Thread(target=ask,args=(i,op)) for i,op in enumerate(("bake","narrate"))]
        try:
            for t in threads:t.start()
            for t in threads:t.join(12)
            assert not any(t.is_alive() for t in threads)
            ledgers=[p.ask(operation="status")["ledger"] for p in peers]
            report={"source":"a7eb24f0dd4d197a60965382d49b483d5d5e98cd",
                    "native":"protocol double, NOT actual VM","transport":"independent JSONL and loopback HTTP",
                    "perProcessCallLimit":1,"actualHttpRequests":len(requests),
                    "statuses":[r["status"] for r in replies],
                    "attempts":[l["attempts"] for l in ledgers],"cloudRequests":0,
                    "gap":"no shared account reservation exists; CLI limits are explicitly per-process"}
            print(json.dumps(report,indent=2))
            assert report["statuses"]==["draft","generated"] and len(requests)==2
        finally:
            for p in peers:p.close()

```

The short plan and shared-file boundaries are in #99. Native/visual code and other
developers' branches are not modified. Prefer a minimal durable reservation using
existing persistence primitives; storage selection must account for crash windows.
Do not guess token counts from byte counts or claim hard currency limits without
the required price/capability data. Real cache/billing validation is still separate.
