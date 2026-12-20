"""Local CPU models only. No provider discovery, network or generation."""
from pathlib import Path
import hashlib
import os
from types import SimpleNamespace
from unittest.mock import patch

from benchmark import require

ROOT = Path(os.environ.get('STUDYMAP_MODELS','models'))
PINS = {
    '1/config.json': '13dcd6c31d9fec9d1d8e158702072f62d7fa7d312a64b9fe057bec9a08cfe41a',
    '1/tokenizer.json': '69564b696052886ed0ac63fa393e928384e0f8caada38c1f4864a9bfbf379c15',
    '1/special_tokens_map.json': '8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835',
    '1/tokenizer_config.json': '7e4c1cc848840aeccdd763458c18dd525eb0f795c992e00ebe9c28554e7db2d4',
    '2/config.json': '4e4430c95100d613df80fa01276f231931e1b535557cf62fbb3cc50323e50cca',
    '2/tokenizer_config.json': 'df9fd3a4482cc4a866788244824573fab8e74dadd1609d4f0e5997f9e96921dc',
    '2/special_tokens_map.json': '9463f61e1b109a8eb4688b829260d7c6b1e6dff04c98ff7269bb89e2b92369b9',
    '2/tokenizer.json': '3aca3ce69a0a35aeb144a52c4f1d41c4246b8785f8f398315cc8fb6b24057810',

    '0/onnx/model.onnx': 'f84251230831afb359ab26d9fd37d5936d4d9bb5d1d5410e66442f630f24435b',
    '0/onnx/model.onnx_data': '1eebfb28493f67bba03ce0ef64bfdc7fc5a3bd9d7493f818bb1d78cd798416b4',
    '0/onnx/Constant_7_attr__value': 'cdf16f72c5d07b36484056e601ed9687f78477e5d85cee85a34f2406b7fb5906',
    '0/tokenizer.json': '21106b6d7dab2952c1d496fb21d5dc9db75c28ed361a05f5020bbba27810dd08',
    '1/model.safetensors': 'd9e3e081faff1eefb84019509b2f5558fd74c1a05a2c7db22f74174fcedb5286',
    '2/model.safetensors': '65af59b1ff4450b09ecbf13ca35c840dbf038b26ff8e10e5ea89ca724828ed1e',
}
REVISIONS = {
    '0': ('BAAI/bge-m3', '5617a9f61b028005a4858fdac845db406aefb181'),
    '1': ('BAAI/bge-reranker-v2-m3', '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'),
    '2': ('MoritzLaurer/mDeBERTa-v3-base-mnli-xnli', '8adb042d524ecd5c26d3e3ba0e3fbcf7e2d0864c')
}


def check(prefix):
    for name, expected in PINS.items():
        if name.startswith(prefix+'/'):
            with (ROOT/name).open('rb') as f:
                require(hashlib.file_digest(f,'sha256').hexdigest()==expected)


def dense(corpus):
    check('0')
    import onnxruntime as ort
    from tokenizers import Tokenizer
    import faiss
    import numpy as np
    faiss.omp_set_num_threads(1)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 6
    options.inter_op_num_threads = 1
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    model = ort.InferenceSession(str(ROOT/'0/onnx/model.onnx'), options,
                                 providers=['CPUExecutionProvider'])
    tokenizer = Tokenizer.from_file(str(ROOT/'0/tokenizer.json'))
    tokenizer.enable_padding(pad_id=1, pad_token='<pad>')
    tokenizer.enable_truncation(max_length=512)
    def embed(texts):
        batch = tokenizer.encode_batch(texts)
        mapping = {'input_ids':'ids','attention_mask':'attention_mask','token_type_ids':'type_ids'}
        feeds = {x.name:np.asarray([getattr(t,mapping[x.name]) for t in batch],dtype=np.int64)
                 for x in model.get_inputs()}
        out = model.run(None,feeds)
        vectors = next((x for x in out if x.shape == (len(batch),1024)), None)
        if vectors is None:
            vectors = next(x for x in out if x.ndim==3 and x.shape[-1]==1024)[:,0,:]
        vectors = np.ascontiguousarray(vectors,dtype='float32')
        require(np.isfinite(vectors).all() and (np.linalg.norm(vectors,axis=1)>0).all())
        faiss.normalize_L2(vectors)
        return vectors
    index = faiss.IndexFlatIP(1024)
    for start in range(0,len(corpus),4):
        index.add(embed(corpus[start:start+4]))
    def search(query):
        scores, ids = index.search(embed([query]),len(corpus))
        return [int(i)+1 for score,i in sorted(zip(scores[0],ids[0]), key=lambda t:(-t[0],t[1]))[:20]]
    return search


def classifier(prefix):
    check(prefix)
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    torch.set_num_threads(6)
    local = dict(local_files_only=True, trust_remote_code=False)
    tok = AutoTokenizer.from_pretrained(ROOT/prefix, **local)
    model = AutoModelForSequenceClassification.from_pretrained(
        ROOT/prefix, use_safetensors=True, **local).eval()
    if prefix == '2':
        require(model.config.id2label[2].lower() == 'contradiction')
    @torch.inference_mode()
    def infer(pairs):
        inputs = tok(pairs,padding=True,truncation=True,max_length=512,return_tensors='pt')
        logits = model(**inputs).logits
        require(torch.isfinite(logits).all().item() and len(logits)==len(pairs))
        if prefix == '1':
            return logits[:,0].tolist()
        return [dict(contradiction=p) for p in torch.softmax(logits,dim=1)[:,2].tolist()]
    return infer


def reranker(corpus):
    predict = classifier('1')
    def rerank(query, pool):
        scores = []
        for start in range(0,len(pool),5):
            scores.extend(predict([(query,corpus[i-1]) for i in pool[start:start+5]]))
        return [i for _,i in sorted(zip(scores,pool),key=lambda pair:(-pair[0],pair[1]))][:6]
    return rerank


def nli_filter(corpus):
    from evaluation.adapters import ProductionEvaluationAdapter
    from app.domains.retrieval import nli
    engine = SimpleNamespace(predict=classifier('2'))
    adapter = object.__new__(ProductionEvaluationAdapter)
    def filter_ids(ids):
        chunks = [SimpleNamespace(chunk_id=i,text=corpus[i-1]) for i in ids]
        trace = SimpleNamespace(nli={'pairs':[]},timing_ms={})
        # Bind the verified local predictor to the project policy in this isolated process.
        with patch.object(nli,'get_nli',return_value=engine):
            kept = adapter.nli_filter(chunks,threshold=.6,max_pairs=3,source_tags=False,trace=trace)
        return [c.chunk_id for c in kept]
    return filter_ids
