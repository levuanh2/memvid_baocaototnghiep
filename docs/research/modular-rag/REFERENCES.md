# Tài liệu tham khảo — Modular RAG Literature Review (Round 1)

- **Branch kiểm toán**: `research/modular-rag-round1`
- **Commit SHA**: `dd3427e120c80552851236fbe23e99a039761371` (`= origin/main`)
- **Ngày lập**: `2026-12-11`
- **Tác giả kiểm toán**: `agy (Gemini)`

> **Quy ước trung thực trích dẫn**: Toàn bộ `[1]`–`[38]` dưới đây chỉ liệt kê các bài báo, tài liệu kỹ thuật và model card chính thức đã được tải và đọc trực tiếp toàn văn/mục tiêu chuẩn trong phiên nghiên cứu này. Nhãn trạng thái bình duyệt phản ánh đúng header xuất hiện trên bản tài liệu đã mở (`Peer-reviewed (...)` vs `arXiv preprint` vs `Official documentation/source`). Các tài liệu gốc kinh điển bị chặn tường phí hoặc PDF ảnh scan không đọc được không được đưa vào danh sách trích dẫn đánh số, và được kê khai minh bạch tại cuối tài liệu này.

---

## Danh mục tài liệu đã đọc trực tiếp (`[1]`–`[38]`)

### Nhóm 1 — Core Survey, Modular & Adaptive/Corrective/Reflective RAG (`[1]`–`[7]`)

- **[1]** Yunfan Gao, Yun Xiong, Xinyu Gao, Kangxiang Jia, Jinliu Pan, Yuxi Bi, Yi Dai, Jiawei Sun, Meng Wang, and Haofen Wang. *Retrieval-Augmented Generation for Large Language Models: A Survey*. `arXiv:2312.10997v5 [cs.CL]` (27 Mar 2024). **Trạng thái**: `arXiv preprint`. URL: https://arxiv.org/abs/2312.10997
- **[2]** Yunfan Gao, Yun Xiong, Meng Wang, and Haofen Wang. *Modular RAG: Transforming RAG Systems into LEGO-like Reconfigurable Frameworks*. `arXiv:2407.21059v1 [cs.CL]` (26 Jul 2024). **Trạng thái**: `arXiv preprint`. URL: https://arxiv.org/abs/2407.21059
- **[3]** Soyeong Jeong, Jinheon Baek, Sukmin Cho, Sung Ju Hwang, and Jong C. Park. *Adaptive-RAG: Learning to Adapt Retrieval-Augmented Large Language Models through Question Complexity*. In *Proceedings of the 2024 Conference of the North American Chapter of the Association for Computational Linguistics: Human Language Technologies (Volume 1: Long Papers)* (`NAACL-HLT 2024`), pp. 7036–7050. **Trạng thái**: `Peer-reviewed (NAACL-HLT, 2024)`. URL: https://aclanthology.org/2024.naacl-long.389/
- **[4]** Shi-Qi Yan, Jia-Chen Gu, Yun Zhu, and Zhen-Hua Ling. *Corrective Retrieval Augmented Generation*. `arXiv:2401.15884v3 [cs.CL]` (7 Oct 2024). **Trạng thái**: `arXiv preprint` *(bản PDF mở từ arXiv không ghi thông tin hội nghị trên tiêu đề)*. URL: https://arxiv.org/abs/2401.15884
- **[5]** Akari Asai, Zeqiu Wu, Yizhong Wang, Avirup Sil, and Hannaneh Hajishirzi. *Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection*. Published at *International Conference on Learning Representations* (`ICLR 2024`, Oral); `arXiv:2310.11511v1 [cs.CL]` (17 Oct 2023). **Trạng thái**: `Peer-reviewed (ICLR, 2024 Oral)` *(bản PDF đọc cục bộ là `arXiv:2310.11511v1`; venue ICLR 2024 Oral xác minh qua OpenReview `hSyW5go0v8`)*. URL: https://openreview.net/forum?id=hSyW5go0v8
- **[6]** Dongyu Ru, Lin Qiu, Xiangkun Hu, Tianhang Zhang, Peng Shi, Shuaichen Chang, Cheng Jiayang, Cunxiang Wang, Shichao Sun, Huanyu Li, Zizhao Zhang, Binjie Wang, Jiarong Jiang, Tong He, and Zhiguo Wang. *RAGCHECKER: A Fine-grained Framework for Diagnosing Retrieval-Augmented Generation*. `arXiv:2408.08067v2 [cs.CL]` (17 Aug 2024). **Trạng thái**: `arXiv preprint` *(bản PDF mở ghi "Preprint. Under review.")*. URL: https://arxiv.org/abs/2408.08067
- **[7]** Shahul Es, Jithin James, Luis Espinosa-Anke, and Steven Schockaert. *RAGAS: Automated Evaluation of Retrieval Augmented Generation*. In *Proceedings of the 18th Conference of the European Chapter of the Association for Computational Linguistics: System Demonstrations* (`EACL 2024`), pp. 150–158. **Trạng thái**: `Peer-reviewed (EACL System Demonstrations, 2024)`. URL: https://aclanthology.org/2024.eacl-demo.16/

### Nhóm 2 — Nền tảng Dense/Hybrid Retrieval, Query Rewriting & Multi-hop QA (`[8]`–`[15]`)

- **[8]** Patrick Lewis, Ethan Perez, Aleksandra Piktus, Fabio Petroni, Vladimir Karpukhin, Naman Goyal, Heinrich Küttler, Mike Lewis, Wen-tau Yih, Tim Rocktäschel, Sebastian Riedel, and Douwe Kiela. *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*. `arXiv:2005.11401v4 [cs.CL]` (12 Apr 2021). **Trạng thái**: `arXiv preprint` *(bản PDF mở lấy từ arXiv)*. URL: https://arxiv.org/abs/2005.11401
- **[9]** Gordon V. Cormack, Charles L. A. Clarke, and Stefan Büttcher. *Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods*. In *Proceedings of the 32nd International ACM SIGIR Conference on Research and Development in Information Retrieval* (`SIGIR '09`), pp. 758–759. **Trạng thái**: `Peer-reviewed (SIGIR, 2009)`. URL: https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf
- **[10]** Vladimir Karpukhin, Barlas Oğuz, Sewon Min, Patrick Lewis, Ledell Wu, Sergey Edunov, Danqi Chen, and Wen-tau Yih. *Dense Passage Retrieval for Open-Domain Question Answering*. In *Proceedings of the 2020 Conference on Empirical Methods in Natural Language Processing* (`EMNLP 2020`), pp. 6769–6781. **Trạng thái**: `Peer-reviewed (EMNLP, 2020)`. URL: https://aclanthology.org/2020.emnlp-main.550/
- **[11]** Xinbei Ma, Yeyun Gong, Pengcheng He, Hai Zhao, and Nan Duan. *Query Rewriting for Retrieval-Augmented Large Language Models*. In *Proceedings of the 2023 Conference on Empirical Methods in Natural Language Processing* (`EMNLP 2023`), pp. 5303–5315. **Trạng thái**: `Peer-reviewed (EMNLP, 2023)`. URL: https://aclanthology.org/2023.emnlp-main.322/
- **[12]** Harsh Trivedi, Niranjan Balasubramanian, Tushar Khot, and Ashish Sabharwal. *Interleaving Retrieval with Chain-of-Thought Reasoning for Knowledge-Intensive Multi-Step Questions* (IRCoT). In *Proceedings of the 61st Annual Meeting of the Association for Computational Linguistics (Volume 1: Long Papers)* (`ACL 2023`), pp. 10014–10037. **Trạng thái**: `Peer-reviewed (ACL, 2023)`. URL: https://aclanthology.org/2023.acl-long.557/
- **[13]** Zhilin Yang, Peng Qi, Saizheng Zhang, Yoshua Bengio, William W. Cohen, Ruslan Salakhutdinov, and Christopher D. Manning. *HotpotQA: A Dataset for Diverse, Explainable Multi-hop Question Answering*. In *Proceedings of the 2018 Conference on Empirical Methods in Natural Language Processing* (`EMNLP 2018`), pp. 2369–2380. **Trạng thái**: `Peer-reviewed (EMNLP, 2018)`. URL: https://aclanthology.org/D18-1259/
- **[14]** Harsh Trivedi, Niranjan Balasubramanian, Tushar Khot, and Ashish Sabharwal. *MuSiQue: Multihop Questions via Single-hop Question Composition*. *Transactions of the Association for Computational Linguistics* (`TACL 2022`), vol. 10, pp. 539–554. **Trạng thái**: `Peer-reviewed (TACL, 2022)`. URL: https://aclanthology.org/2022.tacl-1.31/
- **[15]** Xanh Ho, Anh-Khoa Duong Nguyen, Saku Sugawara, and Akiko Aizawa. *Constructing A Multi-hop QA Dataset for Comprehensive Evaluation of Reasoning Steps* (2WikiMultiHopQA). In *Proceedings of the 28th International Conference on Computational Linguistics* (`COLING 2020`), pp. 6609–6625. **Trạng thái**: `Peer-reviewed (COLING, 2020)`. URL: https://aclanthology.org/2020.coling-main.580/

### Nhóm 3 — Hierarchical Retrieval, Context Compression, Late Chunking & Granularities (`[16]`–`[20]`)

- **[16]** Parth Sarthi, Salman Abdullah, Aditi Tuli, Shubh Khanna, Anna Goldie, and Christopher D. Manning. *RAPTOR: Recursive Abstractive Processing for Tree-Organized Retrieval*. Published as a conference paper at *International Conference on Learning Representations* (`ICLR 2024`). **Trạng thái**: `Peer-reviewed (ICLR, 2024)`. URL: https://arxiv.org/abs/2401.18059
- **[17]** Fangyuan Xu, Weijia Shi, and Eunsol Choi. *RECOMP: Improving Retrieval-Augmented LMs with Compression and Selective Augmentation*. `arXiv:2310.04408v1 [cs.CL]` (6 Oct 2023). **Trạng thái**: `arXiv preprint` *(bản PDF mở từ arXiv không ghi thông tin hội nghị trên tiêu đề)*. URL: https://arxiv.org/abs/2310.04408
- **[18]** Huiqiang Jiang, Qianhui Wu, Xufang Luo, Dongsheng Li, Chin-Yew Lin, Yuqing Yang, and Lili Qiu. *LongLLMLingua: Accelerating and Enhancing LLMs in Long Context Scenarios via Prompt Compression*. In *Proceedings of the 62nd Annual Meeting of the Association for Computational Linguistics (Volume 1: Long Papers)* (`ACL 2024`), pp. 1658–1677. **Trạng thái**: `Peer-reviewed (ACL, 2024)`. URL: https://aclanthology.org/2024.acl-long.91/
- **[19]** Michael Günther, Isabelle Mohr, Daniel James Williams, Bo Wang, and Han Xiao. *Late Chunking: Contextual Chunk Embeddings Using Long-Context Embedding Models*. `arXiv:2409.04701v3 [cs.CL]` (7 Jul 2025). **Trạng thái**: `arXiv preprint`. URL: https://arxiv.org/abs/2409.04701
- **[20]** Tong Chen, Hongwei Wang, Sihao Chen, Wenhao Yu, Kaixin Ma, Xinran Zhao, Hongming Zhang, and Dong Yu. *Dense X Retrieval: What Retrieval Granularity Should We Use?*. In *Proceedings of the 2024 Conference on Empirical Methods in Natural Language Processing* (`EMNLP 2024`), pp. 15159–15177. **Trạng thái**: `Peer-reviewed (EMNLP, 2024)`. URL: https://aclanthology.org/2024.emnlp-main.845/

### Nhóm 4 — Citation Attribution, Evaluation Benchmarks & Metrics (`[21]`–`[24]`)

- **[21]** Tianyu Gao, Howard Yen, Jiatong Yu, and Danqi Chen. *Enabling Large Language Models to Generate Text with Citations* (ALCE). In *Proceedings of the 2023 Conference on Empirical Methods in Natural Language Processing* (`EMNLP 2023`), pp. 6465–6488. **Trạng thái**: `Peer-reviewed (EMNLP, 2023)`. URL: https://aclanthology.org/2023.emnlp-main.398/
- **[22]** Nandan Thakur, Nils Reimers, Andreas Rücklé, Abhishek Srivastava, and Iryna Gurevych. *BEIR: A Heterogeneous Benchmark for Zero-shot Evaluation of Information Retrieval Models*. `arXiv:2104.08663v4 [cs.IR]` (21 Oct 2021). **Trạng thái**: `arXiv preprint` *(bản PDF mở ghi "Preprint. Under review.")*. URL: https://arxiv.org/abs/2104.08663
- **[23]** Jon Saad-Falcon, Omar Khattab, Christopher Potts, and Matei Zaharia. *ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems*. In *Proceedings of the 2024 Conference of the North American Chapter of the Association for Computational Linguistics: Human Language Technologies (Volume 1: Long Papers)* (`NAACL-HLT 2024`), pp. 338–354. **Trạng thái**: `Peer-reviewed (NAACL-HLT, 2024)`. URL: https://aclanthology.org/2024.naacl-long.20/
- **[24]** Ellen M. Voorhees and Dawn M. Tice. *The TREC-8 Question Answering Track*. In *ACL Anthology L00-1018* (`LREC 2000`, ELRA / NIST). **Trạng thái**: `Peer-reviewed (LREC, 2000)`. URL: https://aclanthology.org/L00-1018/

### Nhóm 5 — GraphRAG & Agentic RAG (`[25]`–`[26]`)

- **[25]** Darren Edge, Ha Trinh, Newman Cheng, Joshua Bradley, Alex Chao, Apurva Mody, Steven Truitt, Dasha Metropolitansky, Robert Osazuwa Ness, and Jonathan Larson. *From Local to Global: A GraphRAG Approach to Query-Focused Summarization*. `arXiv:2404.16130v2 [cs.CL]` (19 Feb 2025). **Trạng thái**: `arXiv preprint` *(bản PDF mở ghi "Preprint. Under review.")*. URL: https://arxiv.org/abs/2404.16130
- **[26]** Shunyu Yao, Jeffrey Zhao, Dian Yu, Nan Du, Izhak Shafran, Karthik Narasimhan, and Yuan Cao. *ReAct: Synergizing Reasoning and Acting in Language Models*. Published as a conference paper at *International Conference on Learning Representations* (`ICLR 2023`); `arXiv:2210.03629v3 [cs.CL]`. **Trạng thái**: `Peer-reviewed (ICLR, 2023)`. URL: https://arxiv.org/abs/2210.03629

### Nhóm 6 — RAG Security, Adversarial Poisoning & Privacy Leakage (`[27]`–`[29]`)

- **[27]** Kai Greshake, Sahar Abdelnabi, Shailesh Mishra, Christoph Endres, Thorsten Holz, and Mario Fritz. *Not what you've signed up for: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection*. `arXiv:2302.12173v2 [cs.CR]` (5 May 2023). **Trạng thái**: `arXiv preprint`. URL: https://arxiv.org/abs/2302.12173
- **[28]** Wei Zou, Runpeng Geng, Binghui Wang, and Jinyuan Jia. *PoisonedRAG: Knowledge Corruption Attacks to Retrieval-Augmented Generation of Large Language Models*. `arXiv:2402.07867v3 [cs.CR]` (13 Aug 2024). **Trạng thái**: `arXiv preprint`. URL: https://arxiv.org/abs/2402.07867
- **[29]** Shenglai Zeng, Jiankun Zhang, Pengfei He, Yue Xing, Yiding Liu, Han Xu, Jie Ren, Shuaiqiang Wang, Dawei Yin, Yi Chang, and Jiliang Tang. *The Good and The Bad: Exploring Privacy Issues in Retrieval-Augmented Generation (RAG)*. `arXiv:2402.16893v1 [cs.CR]` (23 Feb 2024). **Trạng thái**: `arXiv preprint` *(bản PDF mở từ arXiv không ghi thông tin hội nghị trên tiêu đề)*. URL: https://arxiv.org/abs/2402.16893

### Nhóm 7 — Multilingual & Vietnamese Embeddings, Rerankers, Benchmarks (`[30]`–`[34]`)

- **[30]** Jianlv Chen, Shitao Xiao, Peitian Zhang, Kun Luo, Defu Lian, and Zheng Liu. *M3-Embedding: Multi-Linguality, Multi-Functionality, Multi-Granularity Text Embeddings Through Self-Knowledge Distillation*. In *Findings of the Association for Computational Linguistics: ACL 2024*, pp. 2318–2335. **Trạng thái**: `Peer-reviewed (Findings of ACL, 2024)`. URL: https://aclanthology.org/2024.findings-acl.137/
- **[31]** Nguyen Quang Duc, Le Hai Son, Nguyen Duc Nhan, Nguyen Dich Nhat Minh, Le Thanh Huong, and Dinh Viet Sang. *Towards Comprehensive Vietnamese Retrieval-Augmented Generation and Large Language Models*. `arXiv:2403.01616v2 [cs.CL]` (5 Mar 2024). **Trạng thái**: `arXiv preprint` *(bản PDF mở ghi "A PREPRINT")*. URL: https://arxiv.org/abs/2403.01616
- **[32]** Phu-Vinh Nguyen, Minh-Nam Tran, Long Nguyen, and Dien Dinh. *Advancing Vietnamese Information Retrieval with Learning Objective and Benchmark*. `arXiv:2503.07470v1 [cs.IR]` (10 Mar 2025). **Trạng thái**: `arXiv preprint`. URL: https://arxiv.org/abs/2503.07470
- **[33]** Loc Pham, Tung Luu, Thu Vo, Minh N. T. Nguyen, and Viet Hoang. *VN-MTEB: Vietnamese Massive Text Embedding Benchmark*. In *Findings of the Association for Computational Linguistics: EACL 2026*, pp. 1705–1725. **Trạng thái**: `Peer-reviewed (Findings of EACL, 2026)`. URL: https://aclanthology.org/2026.findings-eacl.86/
- **[34]** Kiet Van Nguyen, Duc-Vu Nguyen, Anh Gia-Tuan Nguyen, and Ngan Luu-Thuy Nguyen. *A Vietnamese Dataset for Evaluating Machine Reading Comprehension* (UIT-ViQuAD). In *Proceedings of the 28th International Conference on Computational Linguistics* (`COLING 2020`), pp. 2595–2605. **Trạng thái**: `Peer-reviewed (COLING, 2020)`. URL: https://aclanthology.org/2020.coling-main.233/

### Nhóm 8 — Tài liệu kỹ thuật chính thức & Mã nguồn Retriever / Model Cards (`[35]`–`[38]`)

- **[35]** LangChain Reference (`langchain_classic` v1.5.3). *`ParentDocumentRetriever` API Documentation*. **Trạng thái**: `Official technical documentation`. URL: https://reference.langchain.com/python/langchain_classic/retrievers/parent_document_retriever/
- **[36]** LlamaIndex Core Repository (`run-llama/llama_index`). *`AutoMergingRetriever` Source Implementation* (`llama-index-core/llama_index/core/retrievers/auto_merging_retriever.py`). **Trạng thái**: `Official open-source implementation`. URL: https://raw.githubusercontent.com/run-llama/llama_index/main/llama-index-core/llama_index/core/retrievers/auto_merging_retriever.py
- **[37]** BKAI Foundation Models (`bkai-foundation-models/vietnamese-bi-encoder`). *HuggingFace Model Card (`README.md`)*. **Trạng thái**: `Official model card`. URL: https://huggingface.co/bkai-foundation-models/vietnamese-bi-encoder/raw/main/README.md
- **[38]** BAAI FlagEmbedding (`BAAI/bge-reranker-v2-m3`). *HuggingFace Model Card (`README.md`)*. **Trạng thái**: `Official model card`. URL: https://huggingface.co/BAAI/bge-reranker-v2-m3/raw/main/README.md

---

## Nguồn sơ cấp không thể mở trực tiếp (không được trích dẫn đánh số)

1. **Robertson, S., & Zaragoza, H. (2009)** — *The Probabilistic Relevance Framework: BM25 and Beyond* (*Foundations and Trends in Information Retrieval*, Emerald): bị chặn HTTP `403 Forbidden` từ Emerald; tài liệu TREC-3 nguyên thủy định dạng `.ps.gz` không có bộ giải mã PostScript trong môi trường. Khái niệm và tham số BM25 sử dụng trong bài tổng quan được đối chiếu qua các tài liệu đã mở `[2]`, `[10]`, `[12]`, `[22]`.
2. **Järvelin, K., & Kekäläinen, J. (2000 / 2002)** — *IR evaluation methods for retrieving highly relevant documents* (`SIGIR 2000`) / *Cumulated gain-based evaluation of IR techniques* (`ACM TOIS 2002`): bị chặn paywall ACM / nhà xuất bản, không tìm được bản PDF mở trực tiếp. Cách dùng `nDCG@k` được đối chiếu qua `[19]`, `[22]`, `[30]` và so sánh trực tiếp với cài đặt `BE/evaluation/metrics.py` của StudyMap.
3. **Voorhees, E. M. (1999)** — *The TREC-8 Question Answering Track Report* (`NIST SP 500-246`): tệp PDF gốc là bản scan ảnh không chứa lớp text (`95 chars` ký tự phân trang). Được thay thế hợp lệ bằng bài báo đồng tác giả về cùng kỳ TREC-8 tại `LREC 2000` (`[24]`, Voorhees & Tice, đọc toàn văn 8 trang / 40.979 ký tự).
4. **LlamaIndex HTML Documentation (`docs.llamaindex.ai` `small_big_retrieval`)**: URL tài liệu HTML trả HTTP `404`. Đã thay thế bằng mã nguồn chính thức `AutoMergingRetriever` trên GitHub của LlamaIndex (`[36]`).

---

## Round 3 additions (`[39]`–`[54]`), 2026-12-12

> Added by Claude (Round 3 helper) for `round3/RESEARCH-UPDATE.md`, branch `docs/mr-r3-calibration-research`. Same convention as above, with one difference stated plainly: each entry was opened through the fetch tool on 2026-12-12, and several were served from the tool's stored copy (copy date given when reported). Entries marked *abstract* were read at abstract level only.

### Nhóm 9 — Scoped/filtered vector search & ACL-aware retrieval (`[39]`–`[46]`)

- **[39]** FAISS Wiki. *Setting search parameters for one query — Case studies* (IDSelector subsets). **Trạng thái**: `Official technical documentation` *(stored copy, date unknown)*. URL: https://github.com/facebookresearch/faiss/wiki/Setting-search-parameters-for-one-query/Case-studies
- **[40]** FAISS C++ API. *File IDSelector.h*. **Trạng thái**: `Official technical documentation`. URL: https://faiss.ai/cpp_api/file/IDSelector_8h.html
- **[41]** Mocheng Li, Xiao Yan, Baotong Lu, Yue Zhang, James Cheng, and Chenhao Ma. *Attribute Filtering in Approximate Nearest Neighbor Search: An In-depth Experimental Study*. `arXiv:2508.16263v2` (20 Sep 2025), to appear at SIGMOD 2026. **Trạng thái**: `Accepted (SIGMOD 2026), arXiv version read` *(abstract/conclusions; stored copy 2026-12-01)*. URL: https://arxiv.org/pdf/2508.16263
- **[42]** Liana Patel, Peter Kraft, Carlos Guestrin, and Matei Zaharia. *ACORN: Performant and Predicate-Agnostic Search Over Vector Embeddings and Structured Data*. `arXiv:2403.04871v1` (7 Mar 2024). **Trạng thái**: `arXiv preprint` *(abstract; a Crossref DOI 10.1145/3654923 appeared in search results, venue not verified)*. URL: https://arxiv.org/abs/2403.04871v1
- **[43]** Sabrina Aquino and David Myriel (Qdrant). *Filtering in Vector Search: When to Use What*. **Trạng thái**: `Vendor documentation` *(page date not shown)*. URL: https://qdrant.tech/articles/vector-search-filtering/
- **[44]** Pinecone. *Implement multitenancy*. **Trạng thái**: `Vendor documentation`. URL: https://docs.pinecone.io/guides/index-data/implement-multitenancy
- **[45]** Microsoft Azure Architecture Center. *Design a secure multitenant RAG inferencing solution*. **Trạng thái**: `Vendor documentation` *(page date 2026-08-21; stored copy 2026-12-05)*. URL: https://learn.microsoft.com/azure/architecture/ai-ml/guide/secure-multitenant-rag
- **[46]** Shashank Shreedhar Bhatt et al. *Enterprise AI Must Enforce Participant-Aware Access Control*. `arXiv:2509.14608v1` (18 Sep 2025). **Trạng thái**: `arXiv preprint` *(abstract; stored copy 2026-10-07)*. URL: https://arxiv.org/abs/2509.14608v1

### Nhóm 10 — Evidence anchoring & citation evaluation (`[47]`–`[48]`)

- **[47]** W3C. *Web Annotation Data Model* (TextQuoteSelector, TextPositionSelector). W3C Recommendation, 23 Feb 2017. **Trạng thái**: `Official standard` *(first 100 000 of 120 000 characters read; stored copy 2026-12-12)*. URL: https://www.w3.org/TR/annotation-model/
- **[48]** Tianyu Gao, Howard Yen, Jiatong Yu, and Danqi Chen. *Enabling Large Language Models to Generate Text with Citations* (ALCE). In *EMNLP 2023*, pp. 6465–6488. **Trạng thái**: `Peer-reviewed (EMNLP, 2023)` *(metric definitions read in the arXiv PDF, stored copy 2026-12-03)*. URL: https://aclanthology.org/2023.emnlp-main.398

### Nhóm 11 — Cache invalidation & semantic caching (`[49]`–`[51]`)

- **[49]** R. Fielding, M. Nottingham, and J. Reschke (Eds.). *RFC 9111: HTTP Caching* (STD 98), June 2022, §4.4. **Trạng thái**: `IETF Internet Standard`. URL: https://rfc-editor.org/rfc/rfc9111
- **[50]** M. Nottingham. *RFC 9875: HTTP Cache Groups*, October 2025. **Trạng thái**: `IETF Standards Track`. URL: https://www.rfc-editor.org/rfc/rfc9875.html
- **[51]** Luis Gaspar Schroeder et al. *vCache: Verified Semantic Prompt Caching*. `arXiv:2502.03771v4` (26 Sep 2025). **Trạng thái**: `arXiv preprint` *(abstract; stored copy 2026-10-10; an ICLR 2026 poster page appeared in search results, not opened)*. URL: https://arxiv.org/abs/2502.03771v4

### Nhóm 12 — Threshold calibration & small-sample statistics (`[52]`–`[54]`)

- **[52]** Lawrence D. Brown, T. Tony Cai, and Anirban DasGupta. *Interval Estimation for a Binomial Proportion*. *Statistical Science* 16(2):101–133, 2001. DOI 10.1214/ss/1009213286. **Trạng thái**: `Peer-reviewed (Statistical Science, 2001)` *(abstract; stored copy, date unknown)*. URL: https://projecteuclid.org/euclid.ss/1009213286
- **[53]** Anastasios N. Angelopoulos, Stephen Bates, Emmanuel J. Candès, Michael I. Jordan, and Lihua Lei. *Learn then Test: Calibrating Predictive Algorithms to Achieve Risk Control*. `arXiv:2110.01052v4` (27 Apr 2022). **Trạng thái**: `arXiv preprint` *(abstract; formal assumptions not verified; stored copy 2026-10-07)*. URL: https://arxiv.org/abs/2110.01052v4
- **[54]** Shuo Li, Sangdon Park, Insup Lee, and Osbert Bastani. *TRAQ: Trustworthy Retrieval Augmented Question Answering via Conformal Prediction*. In *NAACL-HLT 2024*, pp. 3799–3821. **Trạng thái**: `Peer-reviewed (NAACL-HLT, 2024)` *(abstract: stored copy 2026-12-05; full text §1, §3.2 Eq. 3–4, Theorem 3: PDF stored copy 2026-11-15)*. URL: https://aclanthology.org/2024.naacl-long.210 (PDF: https://aclanthology.org/2024.naacl-long.210.pdf)
