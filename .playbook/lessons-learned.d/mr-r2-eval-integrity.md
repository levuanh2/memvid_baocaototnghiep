# Evaluation errors need their own state

- Treat an adapter exception as a run integrity failure, never as a retrieval score of zero. Keep `n_relevant=0` questions separate because they are valid unanswerable examples.
- Check dependencies, local models, provider cost, frozen dataset hashes, and the full embedding identity before querying. Set evaluation YAML flags before production imports so a host `.env` cannot silently change the ablation arm.
- Name hashes by their exact input set and algorithm. A digest over `*.jsonl` and one over `*.json*` can both be correct while having different values.
- Compute macro F1 by taking each query's harmonic F1 before averaging. The harmonic mean of aggregate precision and recall is a different statistic.
