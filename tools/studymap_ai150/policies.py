"""Bind audited pure BE definitions without importing provider, account or index clients.

Only the exact source files pinned at 261cae80113f46e0c5419900fea1bb750e8bcf50
are accepted. No data, model file or user input is evaluated as Python.
"""
import ast
from pathlib import Path
import re
from types import SimpleNamespace
from benchmark import require, sha

# Paths under BE/app/domains. Pin after normalizing only trailing newlines.
SOURCES = {
    'retrieval/hybrid':('d7ef47f52abd37b9d5dd586c2d324a240aa9864b7fe9b42843620e427850984f',
                        '_tokenize'),
    'retrieval/grading':('963e4d1d5c9fd6d6895f173d9ac7fc41978bdfb503f6898766d34519d30a294f',
                         '_chunk_text _relevance grade_documents'),
    'retrieval/query_rewrite':('f5b4f406478c16834d81c829899c7da4e17215c247a7650448fc7011c8ea3d8d',
                               '_SYS'),
    'memory/tree':('30dfd7db98983afcb88c22a1dce85f2291ee86e4aab41e29370adfd8452a24b5',
                   '_simple_section_group _enumerate_chunks _llm_summarize_for_memory '
                   '_classify_query_type _UNCALIBRATED_MEMORY_TYPES _SUMMARY_VOCAB _DOC_NOUNS '
                   '_DEICTICS _is_document_scoped memory_route_decision find_memory_candidates _be_rong_tim'),
}


def bind(**local):
    from app.domains.retrieval.citation import bo_nhan_nguon
    root = Path(__file__).resolve().parents[2]/'BE/app/domains'
    env = dict(re=re, bo_nhan_nguon=bo_nhan_nguon, os=SimpleNamespace(getenv=lambda k:None),
               SLM_MODEL='qwen2.5:7b-instruct', **local)
    for path,(expected,names) in SOURCES.items():
        text = (root/(path+'.py')).read_text(encoding='utf8')
        require(sha(text.encode()) == expected or sha((text.rstrip()+'\n').encode()) == expected)
        wanted = names.split()
        body=[]
        for node in ast.parse(text).body:
            if isinstance(node,ast.FunctionDef) and node.name in wanted:
                body.append(node)
            if isinstance(node,ast.Assign) and getattr(node.targets[0],'id',None) in wanted:
                body.append(node)
        require(len(body)==len(wanted))
        src = 'from __future__ import annotations\n'+ast.unparse(ast.Module(body=body,type_ignores=[]))
        exec(compile(src,path,'exec'),env)
    return SimpleNamespace(**{k:v for k,v in env.items() if k!='__builtins__'})
