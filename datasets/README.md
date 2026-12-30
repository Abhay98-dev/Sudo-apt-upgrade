# Synthetic development data

Run `python3 datasets/generate.py` from the repository root to reproduce 84 synthetic histories. Descriptions, duration values and outcomes are illustrative. The generator contains no real reports. The independent evaluation file has 13 synthetic prompts including restricted and unknown cases. Labels need team review. Sensitive examples never enter the historical corpus.

`category_examples.json` holds 74 synthetic complaints in English, Hindi, Marathi and mixed text with the expected category: 50 ordinary, 20 protected and 4 too unclear to classify. From `backend`, `python -m app.ai.evaluate_semantic` compares them with the category labels at several cutoffs. It sends only these synthetic sentences to the embedding provider and does not use the database. The labels were written by the team and need independent review.

Import only synthetic data or material with recorded rights and approved anonymization. Do not treat external documents or user submissions as approved policy. Test fixtures in backend/tests separately construct locations, distinct assets, shared, restricted and overdue scenarios.

`local_checks.json` holds 14 synthetic complaints with the expected routing result. `tests/local/check_samples.py` runs them against a local Docker copy; see [TESTING.md](../docs/TESTING.md).
