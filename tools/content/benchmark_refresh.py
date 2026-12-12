
"""Opt-in private ERA ZIP refresh audit. Emits aggregates, never game text or images.

Run: python -m tools.content.benchmark_refresh --source GAME.zip --output report.json
Requires disk space for an isolated active tree and generated catalog generations.
This is content/authoring verification, not VM, renderer, or cloud-model validation.
"""
import argparse
import hashlib, json, shutil, sqlite3, subprocess, sys, time, statistics, tempfile, platform
from contextlib import closing
from pathlib import Path
from tools.content.source import Bundle
from tools.content.catalog import Catalog, build, refresh
from tools.authoring.document import Edit
from tools.authoring.workspace import Workspace

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    if not source.is_file():
        parser.error("--source must be the original ZIP; directory cases are in the unit suite")
    if args.output.exists():
        parser.error("use a new report path; no reports are overwritten")
    work = Path(__file__).resolve().parents[2]
    temporary = tempfile.TemporaryDirectory(prefix="eratw-refresh-audit-")
    root = Path(temporary.name)
    game=root/"game"
    game.mkdir()
    with Bundle(source) as bundle:
        for path in bundle.names:
            target=game/path; target.parent.mkdir(parents=True,exist_ok=True)
            with bundle.open(path) as read, target.open("wb") as write:
                shutil.copyfileobj(read,write,1024*1024)
    print("extracted",flush=True)
    def semantic(database):
        h=hashlib.sha256()
        with closing(sqlite3.connect(database)) as db:
            for table in ("files","entries"):
                columns=[c[1] for c in db.execute("PRAGMA table_info("+table+")") if c[1]!="id"]
                sql="SELECT "+",".join(columns)+" FROM "+table+" ORDER BY "+",".join(columns)
                for row in db.execute(sql):
                    h.update(json.dumps(row,ensure_ascii=False,separators=(",",":")).encode())
                    h.update(b"\n")
        return h.hexdigest()
    def summary(r):
        return {k:r[k] for k in ("fingerprint","file_count","counts","read_errors","refresh","changed","elapsed_seconds")}
    zipdb=root/"zip.sqlite"; dirdb=root/"directory.sqlite"
    z=build(source,zipdb); print("zip indexed",flush=True)
    d=build(game,dirdb); print("directory indexed",flush=True)
    assert semantic(zipdb)==semantic(dirdb)
    with source.open("rb") as stream:
        input_hash = hashlib.file_digest(stream,"sha256").hexdigest()
    out={"source_sha256":input_hash,
         "source_bytes":source.stat().st_size,"zip":summary(z),"directory":summary(d),
         "zip_directory_equal":True,"stages":[]}
    current=Catalog(dirdb)
    def verify_stage(label):
        nonlocal current
        target=root/(label+".sqlite")
        r=refresh(current,target,generation=current.generation)
        candidate=Catalog(Path(r["database"]))
        full=root/(label+"-full.sqlite"); full_result=build(game,full)
        assert semantic(candidate.database)==semantic(full), label
        out["stages"].append({"label":label,**summary(r),"semantic_equal":True,
                              "full_elapsed_seconds":full_result["elapsed_seconds"]})
        current.close(); current=candidate
        print(label, r["refresh"],flush=True)
    verify_stage("noop")
    row=current.search(kind="kojo",event="300",limit=1)["items"][0]
    path=row["path"]; author=Workspace(game,writable=True); original=author.read(path)
    comment="; backend-content-refresh-neutral-audit\n"
    author.apply(path,original.revision,[Edit(len(original.data),len(original.data),"",comment)])
    verify_stage("edited-real-kojo")
    edited=author.read(path)
    author.apply(path,edited.revision,[Edit(len(original.data),len(edited.data),comment,"")])
    verify_stage("restored-real-kojo")
    assert author.read(path).data==original.data
    # Exercise physical source relocation without substituting an isolated fake interpreter.
    original_path=game/path; renamed=original_path.with_name("__backend_renamed.ERB")
    original_path.rename(renamed); verify_stage("renamed-real-kojo")
    renamed.rename(original_path); verify_stage("restored-name")
    resource=current.db.execute("SELECT path FROM files WHERE path LIKE 'resources/%.csv' LIMIT 1").fetchone()[0]
    resource_doc=author.read(resource)
    author.apply(resource,resource_doc.revision,[Edit(len(resource_doc.data),len(resource_doc.data),"",comment)])
    verify_stage("edited-resource-descriptor")
    updated=author.read(resource)
    author.apply(resource,updated.revision,[Edit(len(resource_doc.data),len(updated.data),comment,"")])
    verify_stage("restored-resource-descriptor")
    assert author.read(resource).data==resource_doc.data
    added=game/"ERB/__backend_neutral_added.ERB"
    added.write_text("@BACKEND_NEUTRAL\nPRINTL independent fixture\n",encoding="utf-8")
    verify_stage("added-file")
    added.unlink(); verify_stage("removed-file")
    assert current.meta["fingerprint"]==d["fingerprint"]
    # Real persistent MCP, not an in-process imitation.
    proc=subprocess.Popen([sys.executable,"-m","tools.content","mcp","--database",str(current.database),
                           "--refresh-directory",str(root/"mcp-cache")],cwd=work,stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding="utf-8")
    identity=0
    def rpc(method,params):
        nonlocal identity
        identity+=1
        proc.stdin.write(json.dumps({"jsonrpc":"2.0","id":identity,"method":method,"params":params})+"\n")
        proc.stdin.flush()
        result=json.loads(proc.stdout.readline())
        assert result["id"]==identity and "result" in result
        return result["result"]
    def call(name,args=None):
        return rpc("tools/call",{"name":name,"arguments":args or {}})
    try:
        rpc("initialize",{"protocolVersion":"2025-06-18","clientInfo":{"name":"real-refresh-audit"},"capabilities":{}})
        proc.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n'); proc.stdin.flush()
        generation=call("content_status")["structuredContent"]["generation"]
        found=call("search_content",{"kind":"kojo","event":"300","generation":generation,"limit":1})["structuredContent"]
        row=found["items"][0]
        read=call("read_source",{"id":row["id"],"revision":row["revision"],"generation":generation})
        assert not read["isError"]
        author.apply(path,original.revision,[Edit(len(original.data),len(original.data),"",comment)])
        fresh=call("refresh_content",{"generation":generation})
        assert not fresh["isError"]
        generation2=fresh["structuredContent"]["generation"]
        assert call("search_content",{"generation":generation,"after":found["next_after"]})["isError"]
        assert not call("search_content",{"kind":"kojo","event":"300","generation":generation2})["isError"]
        changed=author.read(path)
        author.apply(path,changed.revision,[Edit(len(original.data),len(changed.data),comment,"")])
        restore=call("refresh_content",{"generation":generation2})
        assert not restore["isError"]
        assert restore["structuredContent"]["fingerprint"]==d["fingerprint"]
        out["mcp"]={"responses":identity,"edit_refresh_restore":True,"stale_generation_rejected":True,
                    "game_reloaded":False,"cloud_calls":0}
        proc.stdin.close(); proc.stdin=None
        assert proc.wait(timeout=10)==0
        assert proc.stderr.read()==""
    finally:
        if proc.poll() is None: proc.kill()
        proc.communicate(timeout=10)
    print("MCP passed",flush=True)
    # Same validator/parser and data for both algorithms; include scanning/DB work, not UI/model.
    # One warm-up then three serial repetitions, no tracemalloc pollution.
    warm=build(game,root/"benchmark-warmup.sqlite")
    refresh(current,root/"benchmark-refresh-warmup.sqlite",generation=current.generation)
    times={"full_build_seconds":[],"unchanged_refresh_seconds":[],"single_file_refresh_seconds":[]}
    for i in range(3):
        r=build(game,root/f"benchmark-full-{i}.sqlite")
        times["full_build_seconds"].append(r["elapsed_seconds"])
        r=refresh(current,root/f"benchmark-noop-{i}.sqlite",generation=current.generation)
        assert not r["changed"]
        times["unchanged_refresh_seconds"].append(r["elapsed_seconds"])
        author.apply(path,original.revision,[Edit(len(original.data),len(original.data),"",comment)])
        r=refresh(current,root/f"benchmark-changed-{i}.sqlite",generation=current.generation)
        assert r["refresh"]["parsed"]==1
        times["single_file_refresh_seconds"].append(r["elapsed_seconds"])
        changed=author.read(path)
        author.apply(path,changed.revision,[Edit(len(original.data),len(changed.data),comment,"")])
        print("benchmark",i,flush=True)
    out["benchmark"]={"warmup":1,"iterations":3,"raw":times,
                      "medians":{k:statistics.median(v) for k,v in times.items()},
                      "scope":"full source hash scan + indexing/backup + publication; excludes UI/VM/model",
                       "python":sys.version,"sqlite":sqlite3.sqlite_version,"platform":platform.platform()}
    # Rehash the entire active directory after all tests, ignoring private author backups.
    final=build(game,root/"verified-restored.sqlite")
    assert final["fingerprint"]==d["fingerprint"]
    out["final_fingerprint_matches_original"]=True
    with source.open("rb") as stream:
        assert hashlib.file_digest(stream,"sha256").hexdigest()==out["source_sha256"]
    current.close()
    out["implementation_sha256"] = {
        str(p.relative_to(work)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in [work/"tools/content/catalog.py",work/"tools/content/agent.py",
                  work/"tools/content/source.py",work/"tools/content/readers.py",
                  work/"tools/content/benchmark_refresh.py"]}
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(out, stream, ensure_ascii=False, indent=2)
    temporary.cleanup()
    print("ALL REAL CONTENT CHECKS PASSED",flush=True)


if __name__ == "__main__":
    main()
