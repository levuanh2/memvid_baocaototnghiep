"""Verdict for one run: each case pass/fail from client.json + verify.json + delete.json."""
import json, sys
R = sys.argv[1]
c = json.load(open(f"{R}/client.json")); v = json.load(open(f"{R}/verify.json")); d = json.load(open(f"{R}/delete.json"))
d1, d2 = c["d1"]["document_id"], c["d2"]["document_id"]; k = c["cases"]
ids = lambda case: {h["document_id"] for h in k[case]["hits"]}
checks = {
 "setup_two_users_distinct_tokens": c["register"] == [201, 201] and c["tokens_distinct"],
 "setup_both_uploads_ready": all(c[x]["status_final"] and c[x]["status_final"]["status"] in ("ready", "index_ready") for x in ("d1", "d2")),
 "setup_real_embeddings": v["embeddings_class"] != "FakeEmbeddings" and v["embedding_dim_live"] == 384,
 "index_d1_chunks_indexed": v["d1_index"]["chunks"] > 0 and v["d1_index"]["embedding_ids_in_index_json"] == v["d1_index"]["chunks"],
 "index_d2_chunks_indexed": v["d2_index"]["chunks"] > 0 and v["d2_index"]["embedding_ids_in_index_json"] == v["d2_index"]["chunks"],
 "index_faiss_ntotal_matches": v["faiss_ntotal"] is not None and v["faiss_ntotal"] >= v["d1_index"]["chunks"] + v["d2_index"]["chunks"],
 "c1_owner_doc_search_hit_bound_to_verified_chunk": k["c1_owner_doc_search"]["http"] == 200 and v["c1_hits_all_verified_d1"],
 "c2_owner_global_only_own": k["c2_owner_global_search"]["http"] == 200 and ids("c2_owner_global_search") == {d1},
 "c3_other_phrase_no_foreign_hit": k["c3_owner_searches_other_phrase"]["http"] == 200 and d2 not in ids("c3_owner_searches_other_phrase"),
 "c3b_other_owner_finds_own": k["c3b_other_owner_global_search"]["http"] == 200 and ids("c3b_other_owner_global_search") == {d2},
 "c4_other_users_doc_404": k["c4_other_users_doc"]["http"] == 404 and not k["c4_other_users_doc"]["hits"],
 "c5_anonymous_401": k["c5_anonymous"] == {"doc_search": 401, "global_search": 401},
 "c5b_invalid_token_401": k["c5b_invalid_token"] == {"doc_search": 401, "global_search": 401},
 "c7_vector_only_scope_d1_returns_d1": bool(v["vector_only_phrase_a_scope_d1"]) and set(v["vector_only_phrase_a_scope_d1"]) == {d1},
 "c7_vector_only_scope_d2_no_d1": d1 not in set(v["vector_only_phrase_a_scope_d2"]),
 "c8_delete_200": d["delete_http"] == 200,
 "c8_after_delete_no_d1": d1 not in d["global_after_delete"]["doc_ids"] and d["doc_after_delete"]["n"] == 0,
}
print(json.dumps({"run": R.rsplit("/", 1)[-1], "pass": all(checks.values()), "checks": checks}, indent=1))
