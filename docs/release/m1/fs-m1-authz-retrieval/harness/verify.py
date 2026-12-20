"""Independent index evidence + vector-leg probe. Runs after the client, same env/DATA_DIR,
separate process. Prints JSON only (no chunk text, no secrets)."""
import json, os, sys
sys.path.insert(0, os.getcwd())
from shared.env_loader import load_project_env
load_project_env()
import psycopg, faiss
from pathlib import Path
res = json.load(open(sys.argv[1]))
url = os.environ["DATABASE_URL"]
d1, d2 = res["d1"]["document_id"], res["d2"]["document_id"]
idx_dir = Path(os.environ["DATA_DIR"]) / "index"
out = {"index_dir_files": sorted(p.name for p in idx_dir.iterdir()) if idx_dir.exists() else []}
with psycopg.connect(url) as cx:
    rows = cx.execute("select c.id::text, c.document_id::text, c.chunk_index, c.embedding_id, c.embedding_model, c.embedding_dim, d.user_id::text, d.metadata_json->>'source_stem' "
                      "from document_chunks c join documents d on d.id=c.document_id order by d.id, c.chunk_index").fetchall()
chunks = [dict(zip(["chunk_id","document_id","chunk_index","embedding_id","embedding_model","embedding_dim","owner","stem"], r)) for r in rows]
meta = json.load(open(idx_dir / "index.json")) if (idx_dir / "index.json").exists() else {}
meta_chunks = meta.get("chunks", meta) if isinstance(meta, dict) else {}
meta_ids = set(map(str, meta_chunks.keys())) if isinstance(meta_chunks, dict) else set()
ntotal = None
if (idx_dir / "index.faiss").exists():
    ntotal = faiss.read_index(str(idx_dir / "index.faiss")).ntotal
def doc_summary(did):
    cs = [c for c in chunks if c["document_id"] == did]
    return {"chunks": len(cs), "with_embedding_id": sum(1 for c in cs if c["embedding_id"]),
            "embedding_ids_in_index_json": sum(1 for c in cs if c["embedding_id"] and str(c["embedding_id"]) in meta_ids),
            "embedding_models": sorted({c["embedding_model"] or "" for c in cs}),
            "embedding_dims": sorted({c["embedding_dim"] or 0 for c in cs}),
            "owners_distinct": len({c["owner"] for c in cs}), "stem": cs[0]["stem"] if cs else None}
out["d1_index"] = doc_summary(d1)
out["d2_index"] = doc_summary(d2)
out["index_json_entries"] = len(meta_ids)
out["faiss_ntotal"] = ntotal
out["owners_differ"] = len({c["owner"] for c in chunks}) == 2
by_emb = {str(c["embedding_id"]): c for c in chunks if c["embedding_id"]}
verified_d1 = {c["chunk_id"] for c in chunks if c["document_id"] == d1 and c["embedding_id"] and str(c["embedding_id"]) in meta_ids}
out["verified_indexed_d1_chunk_ids"] = sorted(verified_d1)
# bind route hits to independently verified chunks
c1 = [h["chunk_id"] for h in res["cases"]["c1_owner_doc_search"]["hits"]]
out["c1_hits_all_verified_d1"] = bool(c1) and all(h in verified_d1 for h in c1)
# vector leg alone
from app.domains.retrieval.hybrid import HybridRetriever
r = HybridRetriever(index_path=idx_dir / "index.faiss", meta_path=idx_dir / "index.json")
def vec(q, stems):
    got = r.retrieve_faiss_only(q, selected_sources=stems, top_k=5)
    return [ (by_emb.get(str(ch.chunk_id)) or {}).get("document_id") for ch in got ]
s1 = out["d1_index"]["stem"] or res["d1"]["document"]["source_stem"]; s2 = out["d2_index"]["stem"] or res["d2"]["document"]["source_stem"]; out["stems_used"] = [s1, s2]
out["vector_only_phrase_a_scope_d1"] = vec(res_q := json.load(open(sys.argv[2]))["phrase_a"], [s1])
out["vector_only_phrase_a_scope_d2"] = vec(res_q, [s2])
from app.clients.llm_factory import get_embeddings
e = get_embeddings()
out["embeddings_class"] = type(e).__name__
out["embedding_dim_live"] = len(e.embed_query("probe"))
json.dump(out, open(sys.argv[3], "w"), indent=1, default=str)
